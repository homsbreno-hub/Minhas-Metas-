"""Instala a versão 3.7.0 (Meus trabalhos e ganhos) sobre a 3.6.0 publicada, no console da hospedagem. Só biblioteca padrão.

Uso (na pasta onde o pacote foi extraído, com o mesmo Python da aplicação web):
    python3.13 scripts/instalar.py minhas-metas-3.7.0-<commit>.zip [--raiz /home/Behoms/metas] [--backups /home/Behoms/backups]

A 3.7.0 tem uma migração pequena: na primeira abertura, a aplicação cria as tabelas ``entry_details`` e
``client_agreements`` (vazias), grava a marca ``schema_trabalhos`` em ``meta`` e, antes, faz o backup
``data/backups/antes-trabalhos-*.sqlite3``. Ordem, com parada em qualquer falha:
 1. confere o pacote (lista explícita, sha256 de cada arquivo, os próprios scripts) e a pasta da aplicação;
 2. confere se o código no ar é o do pacote 3.6.0 (sha256 do manifesto, tirados do commit da 3.6.0); para se não for,
    a menos que se use --aceitar-divergencia;
 3. confere se a base está no esquema da 3.6.0 (clientes migrados) e, se já tiver as tabelas da 3.7.0 (instalação revertida
    antes só no código), se elas estão inteiras;
 4. com as gravações no banco suspensas só durante a cópia: backup do SQLite pela API de backup, PRAGMA integrity_check e
    a cópia comparada com o banco em TODAS as tabelas (linhas e conteúdo), além do esquema e do resumo financeiro;
 5. backup do código atual e uma cópia de reverter.py (com arquivos.py e instalar.py, que ele usa) em ``scripts/`` na pasta
    do backup: a volta não depende da pasta onde o pacote foi extraído;
 6. ensaio numa CÓPIA do banco: a aplicação nova sobe (wsgi.py), a migração roda nela e /health responde. A migração só pode
    criar as duas tabelas novas, vazias, e a marca: todo objeto que já existia no esquema e as tabelas financeiras ficam
    idênticos, e aparece exatamente um backup ``antes-trabalhos-*`` (nenhum numa base já migrada), conferido. O ensaio sobe
    com uma credencial fictícia: o hash da senha do dono (owner-auth.json) e o banco de sessões não vão para a cópia;
 7. grava o marcador ``instalacao-em-andamento.json`` na pasta do backup, troca só os arquivos do manifesto (gravação
    atômica) e confere os sha256;
 8. a aplicação nova sobe uma vez sobre a base real (a migração), as mesmas conferências são refeitas e só então o marcador sai.
Se a etapa 7 ou 8 falhar, o código anterior volta sozinho, arquivo por arquivo. A base real que já tiver sido migrada fica
assim: o código da 3.6.0 abre a base migrada e ignora as duas tabelas (conferido em tests/test_deploy_370.py). Se nem a volta
do código for possível (disco cheio, por exemplo), o instalador lista os arquivos que ficaram na versão nova e manda rodar
reverter.py com a pasta do backup. Se o instalador morrer na etapa 8 (console fechado), a próxima execução encontra o
marcador e refaz a conferência final em vez de responder "já está instalada". Arquivos da 3.7.0 misturados com os da 3.6.0
(instalação interrompida no meio da troca) param a instalação com a indicação do backup da tentativa anterior.
Uma instalação ou reversão por vez (trava na pasta da aplicação). Como no instalador da 3.6.0 (#61), a pasta do backup é
descartável até a troca: uma falha nas etapas 4 a 6 não mudou nada no ar, e a pasta desta tentativa (com a cópia do banco) é
apagada na hora; a de uma tentativa morta antes da troca (console fechado no backup, no ensaio ou logo depois dele) é apagada
na execução seguinte, antes de qualquer outra coisa, e se não sair a instalação para. Só a pasta de quem chegou à troca tem
``troca-iniciada.json`` (ou o marcador), e essa nunca é apagada: a execução seguinte para e diz como retomar ou voltar.
"""
import argparse
import fcntl
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from arquivos import (FILES, MIGRATION_BACKUP_PREFIX, NEW_FILES, NEW_TABLES, PREVIOUS, REVERT_SCRIPTS, SCHEMA_KEY,  # noqa: E402
                      SCRIPTS, VERSION, auxiliary_counts, content_summary, financial_summary, migrated, migration_problems,
                      safe_path, schema_360_problems, schema_summary, sha256)

DEFAULT_ROOT = '/home/Behoms/metas'
# Na pasta do backup, do início da troca dos arquivos até o fim da conferência na base real.
INSTALL_MARKER = 'instalacao-em-andamento.json'
# Na pasta do backup, para sempre, a partir do instante anterior à troca do primeiro arquivo: pasta sem ele (e sem o marcador
# e o recibo) é de tentativa que parou antes da troca, e a execução seguinte pode apagá-la com a cópia do banco.
SWAP_STARTED = 'troca-iniciada.json'
# Na pasta do backup, só durante o ensaio: código novo e cópias do banco. Sai no fim do ensaio.
TRIAL_FOLDER = 'conferencia'
REQUIRED = ('wsgi.py', 'config.json', 'data/metas.sqlite3', 'data/config.json', 'data/deployment.json', 'data/owner-auth.json')
# Sobe a aplicação como a hospedagem faz no Reload (importa wsgi.py): o Store abre a base, faz o backup antes-trabalhos, cria
# as tabelas da 3.7.0 e reconcilia a agenda; depois a aplicação precisa responder /health.
STARTUP = r'''
import io, json, os, sys
from pathlib import Path
from urllib.parse import urlsplit
code = Path(sys.argv[1])
os.chdir(str(code))
sys.path.insert(0, str(code))
import wsgi
host = urlsplit(json.loads((code / "data" / "deployment.json").read_text())["origin"]).netloc
answer = {}
environ = {"PATH_INFO": "/health", "REQUEST_METHOD": "GET", "HTTP_HOST": host, "wsgi.url_scheme": "https",
           "wsgi.input": io.BytesIO(b""), "REMOTE_ADDR": "127.0.0.1"}
body = b"".join(wsgi.application(environ, lambda status, headers: answer.update(status=status)))
if not answer.get("status", "").startswith("200") or json.loads(body).get("status") != "ok":
    raise SystemExit("a aplicação nova não respondeu /health: " + answer.get("status", "sem resposta"))
print("ok")
'''


class InstallError(RuntimeError):
    """Motivo da parada, para o console. Nada fica pela metade: o que foi trocado volta antes deste erro."""


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.instalar-tmp')
    try:
        with temporary.open('wb') as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        temporary.chmod(0o644)
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink()  # não deixa o temporário ocupando o disco que acabou
        except OSError:
            pass
        raise


def read_package(archive):
    """Lê e confere o pacote inteiro antes de qualquer mudança. Devolve (manifesto, arquivos, scripts)."""
    try:
        with zipfile.ZipFile(archive) as package:
            names = set(package.namelist())
            manifest = json.loads(package.read('manifest.json'))
            expected = {'manifest.json'} | {'payload/' + name for name in manifest['arquivos']} | {'scripts/' + name for name in manifest['scripts']}
            if names != expected:
                raise InstallError('O pacote tem arquivos inesperados ou faltando. Gere o pacote de novo.')
            if manifest['versao'] != VERSION or set(manifest['arquivos']) != set(FILES) or set(manifest['scripts']) != set(SCRIPTS):
                raise InstallError(f'Este instalador é da versão {VERSION} e o pacote não corresponde à lista dela. Nada foi alterado.')
            payload = {name: package.read('payload/' + name) for name in FILES}
            scripts = {name: package.read('scripts/' + name) for name in SCRIPTS}
            digests = {name: manifest['arquivos'][name]['sha256'] for name in FILES}
            previous = manifest['versao_anterior']
            if not isinstance(manifest['base_publicada'], dict) or not manifest['base_publicada'] or previous['versao'] != PREVIOUS \
                    or not isinstance(previous['commit'], str) or previous['arquivos'] != len(manifest['base_publicada']):
                raise TypeError('base_publicada')
    except (zipfile.BadZipFile, OSError, KeyError, ValueError, TypeError, AttributeError) as error:
        raise InstallError(f'Não consegui ler o pacote ({type(error).__name__}). Confira o sha256 e envie de novo. Nada foi alterado.') from None
    for name, data in payload.items():
        if not safe_path(name) or sha256(data) != digests[name]:
            raise InstallError('Conteúdo inválido no pacote: ' + name + '. Nada foi alterado.')
        if name.endswith('.py'):
            try:
                compile(data, name, 'exec')
            except SyntaxError:
                raise InstallError(f'{name} não compila no Python {sys.version.split()[0]} deste console. Nada foi alterado.') from None
    here = Path(__file__).resolve().parent
    for name, data in scripts.items():
        if sha256(data) != manifest['scripts'][name] or ((here / name).is_file() and sha256((here / name).read_bytes()) != manifest['scripts'][name]):
            raise InstallError(f'O script {name} não é o do pacote. Extraia o pacote de novo numa pasta vazia. Nada foi alterado.')
    return manifest, payload, scripts


class AppBusy(RuntimeError):
    """Outra instalação ou reversão desta versão está rodando agora para a mesma aplicação."""


@contextmanager
def app_lock(root, out=print):
    """Uma instalação ou reversão por vez para a mesma aplicação (como no instalador da 3.6.0, #61): trava exclusiva (flock)
    na própria pasta da aplicação, sem criar arquivo nela. O sistema solta a trava se o processo morrer. Sem ela, a limpeza
    das tentativas anteriores poderia apagar o backup de outra instalação em curso. Num disco que não aceite a trava, segue
    com um aviso: a trava protege contra dois consoles ao mesmo tempo e não pode impedir a publicação."""
    handle = os.open(root, os.O_RDONLY)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AppBusy() from None
        except OSError as error:
            out(f'Aviso: não consegui travar {root} contra outra instalação ao mesmo tempo ({error.strerror or error}). Não rode '
                'o instalador nem a reversão em outro console enquanto este não terminar.')
        yield
    finally:
        os.close(handle)


@contextmanager
def install_lock(root, out=print):
    try:
        with app_lock(root, out):
            yield
    except AppBusy:
        raise InstallError('Outra instalação ou reversão está rodando agora para esta aplicação (outro console?). Espere ela '
                           'terminar e confira a mensagem dela. Nada foi alterado.') from None


def discard_attempt(backup):
    """Apaga a pasta do backup de uma tentativa que parou antes da troca dos arquivos: nada mudou no ar, e a cópia do banco
    (dados privados) não pode ficar órfã ocupando o disco. Devolve True quando a pasta saiu inteira."""
    shutil.rmtree(backup, ignore_errors=True)
    return not os.path.lexists(backup)


def database_copies(folder):
    """Cópias do banco (``metas.sqlite3``, os backups ``antes-trabalhos-*`` do ensaio e auxiliares do SQLite) que existem
    agora em ``folder``, em qualquer subpasta."""
    try:
        return sorted(path for path in folder.rglob('*.sqlite3*') if path.is_file()) if folder.is_dir() else []
    except OSError:
        return []


def discard_stale_attempts(backups):
    """Pastas de tentativas mortas antes da troca dos arquivos (console fechado no backup, no ensaio ou logo depois dele): sem
    ``troca-iniciada.json``, sem o marcador e sem ``recibo.json``. Nada mudou no ar por elas, e a maioria guarda uma cópia do
    banco. Só roda com a trava da instalação: não há outra instalação em curso. Pasta de quem chegou à troca nunca sai.
    Devolve (pasta, tinha cópia do banco, saiu inteira, cópias que restaram) de cada pasta: a que não saiu inteira é dita com o
    que de fato ficou nela, nunca dada como apagada."""
    stale = [attempt for attempt in sorted(backups.glob(f'antes-{VERSION}-*')) if attempt.is_dir() and not attempt.is_symlink()
             and not any(os.path.lexists(attempt / name) for name in (SWAP_STARTED, INSTALL_MARKER, 'recibo.json'))] if backups.is_dir() else []
    found = [(attempt, bool(database_copies(attempt))) for attempt in stale]
    return [(attempt, copied, gone, [] if gone else database_copies(attempt)) for attempt, copied, gone in
            ((attempt, copied, discard_attempt(attempt)) for attempt, copied in found)]


def check_root(root):
    missing = [name for name in REQUIRED if not (root / name).is_file()]
    if missing:
        raise InstallError(f'{root} não parece a pasta da aplicação publicada (falta: {", ".join(missing)}). Nada foi alterado.')


def diverged(root, baseline, installed):
    """Arquivos no ar que não batem com o pacote 3.6.0, em dois grupos: (mudados à mão, já iguais aos da 3.7.0).

    O segundo grupo é sobra de uma instalação interrompida: o código está misturado e quem resolve é o reverter.py com o
    backup daquela tentativa, não o --aceitar-divergencia (que gravaria o código misturado como "anterior").
    """
    def current(name):
        return sha256((root / name).read_bytes()) if (root / name).is_file() else None

    different = [name for name, digest in baseline.items() if current(name) != digest]
    different += [name for name in NEW_FILES if name not in baseline and (root / name).exists()]
    partial = sorted(name for name in different if current(name) is not None and current(name) == installed.get(name))
    return sorted(set(different) - set(partial)), partial


def install_backups(backups):
    """Pastas de backup das instalações desta versão, da mais antiga para a mais recente."""
    return sorted(p for p in backups.glob(f'antes-{VERSION}-*') if (p / 'reversao.json').is_file()) if backups.is_dir() else []


def restore_previous(root, replaced, previous):
    """Devolve o código anterior arquivo por arquivo, sem parar no primeiro erro. Devolve os que ficaram na versão nova."""
    for name in reversed(replaced):
        try:
            if previous[name] is None:
                (root / name).unlink(missing_ok=True)
            else:
                atomic_write(root / name, previous[name])
        except OSError:
            pass  # conferido abaixo

    def back(name):
        try:
            return (root / name).read_bytes() == previous[name] if previous[name] is not None else not (root / name).exists()
        except OSError:
            return False

    return sorted(name for name in replaced if not back(name))


def run_startup(python, code):
    """Sobe a aplicação de ``code`` (com ``code/data``). Devolve a última linha de erro, ou None quando deu certo."""
    try:
        done = subprocess.run([python, '-I', '-c', STARTUP, str(code)], cwd=str(code), capture_output=True, text=True, timeout=900)
    except subprocess.TimeoutExpired:
        return 'a abertura da base passou de 15 minutos'
    if done.returncode == 0 and done.stdout.strip().endswith('ok'):
        return None
    lines = [line for line in done.stderr.strip().splitlines() if line.strip()]
    return lines[-1][:300] if lines else f'saída {done.returncode}'


def database_backup(database, target):
    """Backup pela API do SQLite, com as gravações suspensas só durante a cópia. Devolve (resumo financeiro, esquema, número
    de tabelas conferidas).

    A cópia é conferida com PRAGMA integrity_check, com o resumo financeiro e o esquema e com linhas e conteúdo de TODAS as
    tabelas (metas, agenda, histórico, chat, observações...), todos lidos na mesma trava.
    """
    with closing(sqlite3.connect('file:' + str(database) + '?mode=rw', uri=True, timeout=30, isolation_level=None)) as writer:
        try:
            writer.execute('BEGIN IMMEDIATE')
        except sqlite3.OperationalError:
            raise InstallError('O banco está ocupado (painel em uso?). Feche o painel e rode de novo. Nada foi alterado.') from None
        try:
            before = financial_summary(database)
            schema = schema_summary(database)
            content = content_summary(database)
            with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True)) as reader, closing(sqlite3.connect(str(target))) as copy:
                reader.backup(copy)
                if copy.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise InstallError('O backup do banco não passou no PRAGMA integrity_check. Nada foi alterado.')
        finally:
            writer.execute('ROLLBACK')  # nada foi gravado por esta conexão: só libera as gravações
    target.chmod(0o600)
    copied = content_summary(target)
    different = sorted(table for table in set(content) | set(copied) if content.get(table) != copied.get(table))
    if financial_summary(target) != before or schema_summary(target) != schema or different:
        raise InstallError('O backup não corresponde ao banco atual' + (' (tabelas: ' + ', '.join(different) + ')' if different else '')
                           + '. Nada foi alterado.')
    return before, schema, len(content)


def code_backup(root, target):
    """Código atual inteiro (arquivos .py da raiz e static/). Dados, configuração e segredos não entram."""
    names = {name for name in FILES if (root / name).is_file()}
    names.update(path.name for path in root.glob('*.py') if path.is_file())
    if (root / 'static').is_dir():
        names.update(str(path.relative_to(root)).replace(os.sep, '/') for path in (root / 'static').rglob('*') if path.is_file())
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as output:
        for name in sorted(names):
            output.write(root / name, name)
    target.chmod(0o600)
    return len(names)


def data_backups(data):
    """Arquivos em ``data/backups`` (backups automáticos da aplicação). A abertura só pode criar o da migração."""
    folder = data / 'backups'
    return {path.name for path in folder.iterdir() if path.is_file()} if folder.is_dir() else set()


def check_opening(data, known_backups, before, schema_before, where):
    """Confere a base de ``data`` depois da subida da aplicação nova (a migração). Devolve o relatório.

    Além de ``migration_problems``: numa base ainda não migrada, exatamente um backup ``antes-trabalhos-*`` novo, que passa no
    PRAGMA integrity_check e tem o financeiro e o esquema de antes; numa base já migrada, nenhum. Nenhum outro backup novo.
    """
    database = data / 'metas.sqlite3'
    after, schema_after = financial_summary(database), schema_summary(database)
    problems = migration_problems(before, after, schema_before, schema_after)
    created = sorted(data_backups(data) - known_backups)
    ours = [name for name in created if name.startswith(MIGRATION_BACKUP_PREFIX) and name.endswith('.sqlite3')]
    others = [name for name in created if name not in ours]
    if others:
        problems.append('a abertura da base fez backup inesperado: ' + ', '.join(others))
    backup = None
    if migrated(schema_before):
        if ours:
            problems.append(f'a migração fez backup numa base que já tinha as tabelas da {VERSION}: ' + ', '.join(ours))
    elif len(ours) != 1:
        problems.append(f'esperado 1 backup {MIGRATION_BACKUP_PREFIX}*, encontrados {len(ours)}' + (': ' + ', '.join(ours) if ours else ''))
    else:
        backup = data / 'backups' / ours[0]
        with closing(sqlite3.connect('file:' + str(backup) + '?mode=ro', uri=True)) as check:
            integrity = check.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok' or financial_summary(backup) != before or schema_summary(backup)['hash'] != schema_before['hash']:
            problems.append(f'o backup {ours[0]} não corresponde à base de antes da migração')
    with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True)) as check:
        if check.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            problems.append('a base não passou no PRAGMA integrity_check')
    return {'problemas': problems, 'financeiro': after, 'esquema': schema_after, 'backup_migracao': str(backup) if backup else None,
            'onde': where}


def base_after_restore(database, schema_before):
    """Depois da volta do código: o que ficou na base real. A 3.6.0 abre a base migrada, então nada é desfeito nela."""
    try:
        if migrated(schema_before) or not migrated(schema_summary(database)):
            return ''
    except Exception:  # leitura só informativa: a mensagem principal já diz o que aconteceu com o código
        return ' Não consegui ler o esquema da base real depois da volta do código.'
    return (f' A base real já tinha sido migrada e ficou com as tabelas {" e ".join(NEW_TABLES)} e a marca {SCHEMA_KEY}: o código '
            f'da {PREVIOUS} as ignora, e uma nova instalação da {VERSION} as reaproveita sem nova migração.')


def trial_credentials():
    """Credencial fictícia para o ensaio: a aplicação só sobe com um owner-auth.json válido, mas o ensaio não faz login. O
    hash é aleatório (não corresponde a senha nenhuma), então o hash da senha do dono nunca vai para a cópia de ensaio."""
    return {'salt': secrets.token_hex(16), 'iterations': 600000, 'password_hash': secrets.token_hex(32)}


def keep_revert_scripts(backup, scripts):
    """Cópia de reverter.py e dos scripts que ele importa, conferidos no pacote, em ``scripts/`` na pasta do backup."""
    for name in REVERT_SCRIPTS:
        atomic_write(backup / 'scripts' / name, scripts[name])
        (backup / 'scripts' / name).chmod(0o600)
    (backup / 'scripts').chmod(0o700)


def trial(python, root, backup, payload, before, schema_before):
    """Ensaio numa cópia: a aplicação nova sobe sobre o backup do banco e a migração tem de passar nas conferências."""
    place = backup / TRIAL_FOLDER
    code = place / 'codigo'
    try:
        for name, data in payload.items():
            atomic_write(code / name, data)
        (code / 'data').mkdir(mode=0o700)
        shutil.copy2(root / 'config.json', code / 'config.json')
        for name in ('config.json', 'deployment.json'):
            shutil.copy2(root / 'data' / name, code / 'data' / name)
        (code / 'data' / 'owner-auth.json').write_text(json.dumps(trial_credentials()))
        (code / 'data' / 'owner-auth.json').chmod(0o600)
        shutil.copy2(backup / 'metas.sqlite3', code / 'data' / 'metas.sqlite3')
        failure = run_startup(python, code)
        if failure:
            raise InstallError(f'A aplicação nova não subiu sobre a cópia da base ({failure}). Nada foi alterado na aplicação.')
        report = check_opening(code / 'data', set(), before, schema_before, 'ensaio')
        if report['problemas']:
            raise InstallError('No ensaio, a migração não passou nas conferências: ' + '; '.join(report['problemas'])
                               + '. Nada foi alterado na aplicação; avise o responsável com esta mensagem.')
        return {'esquema': report['esquema'], 'backup_migracao': bool(report['backup_migracao']),
                'auxiliares': auxiliary_counts(code / 'data' / 'metas.sqlite3')}
    finally:
        shutil.rmtree(place, ignore_errors=True)  # cópia com dados privados: só o backup fica


def revert_command(backup):
    """Comando da volta: de preferência a cópia de reverter.py guardada na pasta do backup, que não depende da pasta onde o
    pacote foi extraído."""
    kept = Path(backup) / 'scripts' / 'reverter.py'
    script = kept if kept.is_file() else Path(__file__).resolve().parent / 'reverter.py'
    return f'python3.13 "{script}" "{backup}"'


class StepFailure(InstallError):
    """Falha nas etapas 7 e 8, antes da volta do código: a causa fica separada do que vem depois, porque a mensagem final
    depende de a volta ter dado certo ou não."""

    def __init__(self, cause, advice='', base_note=''):
        super().__init__(cause)
        self.cause, self.advice, self.base_note = cause, advice, base_note


def after_swap(backup, step):
    """Roda ``step`` (conferência final, recibo) com o código no ar já na 3.7.0. Erro do sistema vira um aviso que não afirma
    restauração: o marcador continua na pasta do backup e a próxima execução refaz a conferência."""
    try:
        return step()
    except InstallError:
        raise
    except (OSError, sqlite3.Error) as error:
        raise InstallError(f'Erro do sistema depois da troca dos arquivos ({type(error).__name__}: {error}). O código no ar é o da '
                           f'{VERSION}, sem a conferência final concluída: NÃO faça Reload. Resolva a causa e rode o mesmo comando de novo '
                           f'(ele refaz a conferência final) ou volte com {revert_command(backup)}.') from error


def finish(backup, root, manifest, payload, package_sha, python, real, state, out, resumed=False):
    """Recibo, permissões, fim do marcador e o resumo no console, depois da conferência na base real."""
    database = root / 'data' / 'metas.sqlite3'
    schema_before, schema_after = state['esquema_antes'], real['esquema']
    already = migrated(schema_before)
    previous_commit = manifest['versao_anterior']['commit']
    different = state['divergencias_aceitas']
    same = not real['problemas']
    receipt = {'status': 'instalado_aguardando_reload' if same else 'instalado_conferir_divergencia',
               'versao': VERSION, 'commit': manifest['commit'], 'pacote_sha256': package_sha, 'backup': str(backup),
               'versao_anterior': manifest['versao_anterior'], 'divergencias_aceitas': different,
               'python': sys.version.split()[0] if python == sys.executable else python,
               'arquivos_atualizados': len(payload), 'arquivos_alterados': manifest.get('alterados', []),
               'arquivos_novos': state['arquivos_novos'], 'conferencia_final_retomada': resumed,
               'arquivos_no_backup_de_codigo': state['arquivos_no_backup_de_codigo'],
               'backup_tabelas_conferidas': state.get('backup_tabelas_conferidas'), 'financeiro_igual': same,
               'esquema_anterior_igual': True, 'integridade': 'ok',
               'migracao': {'tabelas_criadas': [] if already else list(NEW_TABLES), 'base_ja_migrada': already,
                            SCHEMA_KEY: schema_after[SCHEMA_KEY], 'backup_antes_trabalhos': real['backup_migracao'],
                            'linhas_nas_tabelas_novas': {t: real['financeiro'][t]['linhas'] for t in NEW_TABLES}},
               'esquema': {'antes': {k: schema_before[k] for k in ('hash', 'indices', 'schema_clientes')} | {'tabelas': len(schema_before['tabelas'])},
                           'depois': {k: schema_after[k] for k in ('hash', 'indices', 'schema_clientes', SCHEMA_KEY)} | {'tabelas': len(schema_after['tabelas'])}},
               'financeiro': real['financeiro'],
               'auxiliares_antes': state['auxiliares_antes'], 'auxiliares_no_ensaio': state['auxiliares_no_ensaio'],
               'auxiliares_depois': auxiliary_counts(database)}
    (backup / 'recibo.json').write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n')
    for path in [backup, *backup.rglob('*')]:
        path.chmod(0o700 if path.is_dir() else 0o600)
    # Por último: até aqui, qualquer falha deixa o marcador e a próxima execução refaz a conferência final.
    (backup / INSTALL_MARKER).unlink(missing_ok=True)
    out(json.dumps({k: v for k, v in receipt.items() if k != 'financeiro'}, ensure_ascii=False))
    ledger = real['financeiro'].get('ledger', {})
    resumed_line = ('\n - instalação interrompida retomada: os arquivos já estavam trocados; conferência final refeita sobre a base real'
                    if resumed else '')
    out(f'''
Conferências:{resumed_line}
 - código no ar antes: {PREVIOUS} (commit {previous_commit[:7]}){' com divergências aceitas: ' + ', '.join(different) if different else ', sem divergência'}
 - pacote {package_sha[:12]}…: {len(payload)} arquivos gravados, sha256 conferidos; novos: {', '.join(receipt['arquivos_novos']) or 'nenhum'}; mudam em relação à {PREVIOUS}: {', '.join(receipt['arquivos_alterados']) or 'nenhum'}
 - ensaio na cópia da base: aplicação nova subiu, migração conferida, financeiro igual, {'nenhum backup (base já migrada)' if already else '1 backup antes-trabalhos conferido'}
 - base real: {('já tinha as tabelas da ' + VERSION + '; esquema igual ao de antes') if already else ('tabelas ' + ' e '.join(NEW_TABLES) + ' criadas vazias e marca ' + SCHEMA_KEY + '=' + str(schema_after[SCHEMA_KEY]) + '; o resto do esquema igual ao da ' + PREVIOUS)} ({len(schema_after['tabelas'])} tabelas)
 - backup da migração: {real['backup_migracao'] or '(nenhum: a base já estava migrada)'}
 - lançamentos: {ledger.get('linhas', 0)} linha(s), financeiro {'igual ao de antes' if same else 'DIFERENTE do de antes'}; integridade ok''')
    if not same:
        out('ATENÇÃO: as tabelas financeiras mudaram entre o backup e a conferência final. O ensaio não mudou nada, então '
            'provavelmente houve uso do painel durante a instalação. Compare recibo.json com o painel antes de seguir.')
    out(f'''
Próximos passos:
 1. Aba Web do PythonAnywhere: botão Reload.
 2. Conferir (ROTEIRO.md, seção 4): página pública 200, /api/state sem sessão 401, login, números de antes e "Meus trabalhos e ganhos".
 3. Para voltar: {revert_command(backup)} e Reload. O banco não precisa de nada: as tabelas novas ficam e a {PREVIOUS} as ignora.
Backup desta instalação: {backup} (com o reverter.py em scripts/). Guarde esta pasta, a pasta do pacote e os backups até a próxima versão.''')
    return receipt


def resume(backup, root, manifest, payload, package_sha, python, out):
    """Os arquivos já são os da 3.7.0, mas a instalação morreu antes de conferir a base real: refaz a conferência final.

    A tentativa que morreu pode já ter migrado a base real. A conferência é contra o banco do backup e os backups conhecidos
    antes dela, então o ``antes-trabalhos-*`` daquela tentativa conta como o backup da migração, e nenhum outro pode aparecer."""
    try:
        state = json.loads((backup / INSTALL_MARKER).read_text())
    except (OSError, ValueError):
        raise InstallError(f'O marcador de instalação em {backup} está ilegível. Não faça Reload; rode {revert_command(backup)} '
                           'e avise o responsável.') from None
    if state.get('pacote_sha256') != package_sha:
        raise InstallError(f'A instalação interrompida em {backup} foi feita com outro pacote. Não faça Reload; rode '
                           f'{revert_command(backup)} e instale de novo.')
    out(f'Instalação anterior interrompida antes da conferência final ({backup}). Refazendo a conferência sobre a base real.')
    before, schema_before = financial_summary(backup / 'metas.sqlite3'), schema_summary(backup / 'metas.sqlite3')
    if schema_before != state['esquema_antes']:
        raise InstallError(f'O banco do backup {backup} não corresponde ao registrado. Não faça Reload; avise o responsável.')
    failure = run_startup(python, root)
    if failure:
        raise InstallError(f'A aplicação nova não subiu sobre a base real ({failure}). O código no ar é o da {VERSION}, sem conferência: '
                           f'NÃO faça Reload. Rode {revert_command(backup)} e avise o responsável.')
    real = check_opening(root / 'data', set(state['backups_conhecidos']), before, schema_before, 'base real')
    structural = [p for p in real['problemas'] if not p.startswith('tabelas financeiras mudaram')]
    if structural:
        raise InstallError('Na base real, a migração não passou nas conferências: ' + '; '.join(structural)
                           + f'. O código no ar é o da {VERSION}: NÃO faça Reload. Rode {revert_command(backup)} e avise o responsável; '
                           f'o banco de antes está em {backup / "metas.sqlite3"}.')
    return finish(backup, root, manifest, payload, package_sha, python, real, state, out, resumed=True)


def install(archive, root=DEFAULT_ROOT, backups=None, accept_divergence=False, python=None, out=print):
    archive, root = Path(archive).resolve(), Path(root).resolve()
    backups = Path(backups).resolve() if backups else root.parent / 'backups'
    python = python or sys.executable
    package_sha = sha256(archive.read_bytes())
    manifest, payload, scripts = read_package(archive)
    check_root(root)
    with install_lock(root, out):
        return install_locked(root, backups, accept_divergence, python, out, manifest, payload, scripts, package_sha)


def install_locked(root, backups, accept_divergence, python, out, manifest, payload, scripts, package_sha):
    stuck = []
    for attempt, copied, gone, left in discard_stale_attempts(backups):
        if gone:
            out('Tentativa interrompida antes da troca dos arquivos apagada' + (', com a cópia do banco dela' if copied else '')
                + f': {attempt}')
        else:
            stuck.append(f'{attempt}' + (' (ainda com cópia do banco, dados privados)' if left else ''))
    if stuck:
        raise InstallError('Não consegui apagar a pasta de uma tentativa interrompida antes da troca dos arquivos: ' + '; '.join(stuck)
                           + '. Nada mudou no ar por ela: apague-a à mão e rode de novo. Nada foi alterado.')
    data = root / 'data'
    database = data / 'metas.sqlite3'
    attempts = install_backups(backups)
    if all((root / name).is_file() and (root / name).read_bytes() == content for name, content in payload.items()):
        if attempts and (attempts[-1] / INSTALL_MARKER).is_file():
            return after_swap(attempts[-1], lambda: resume(attempts[-1], root, manifest, payload, package_sha, python, out))
        raise InstallError(f'A versão {VERSION} deste pacote já está instalada. Nada foi alterado.')
    previous_commit = manifest['versao_anterior']['commit']
    installed = {name: item['sha256'] for name, item in manifest['arquivos'].items()}
    different, partial = diverged(root, manifest['base_publicada'], installed)
    if attempts and (attempts[-1] / INSTALL_MARKER).is_file():
        # A última tentativa não terminou (morta, ou com a volta do código falhando): o código no ar não é o de antes dela.
        # Instalar por cima gravaria esse código como "anterior"; quem resolve é o reverter.py daquele backup.
        found = '; '.join(part for part in ((f'já iguais aos deste pacote: {", ".join(partial)}' if partial else ''),
                                            (f'diferentes da {PREVIOUS} e deste pacote: {", ".join(different)}' if different else '')) if part)
        raise InstallError(f'Há uma instalação da {VERSION} interrompida em {attempts[-1]} (marcador {INSTALL_MARKER}), e o código no ar '
                           f'não é o deste pacote' + (f' ({found})' if found else '') + '. Não faça Reload e não force a instalação: '
                           f'rode {revert_command(attempts[-1])}, que devolve o código de antes daquela tentativa, e depois instale de novo. '
                           'Nada foi alterado.')
    if partial:
        where = (f'rode {revert_command(attempts[-1])} (backup da tentativa anterior)' if attempts else
                 f'nenhum backup antes-{VERSION}-* foi encontrado em {backups}: avise o responsável')
        raise InstallError(f'O código no ar está misturado: estes arquivos já são os da {VERSION}, sobra de uma instalação interrompida: '
                           + ', '.join(partial) + f'. Não faça Reload; {where} e depois instale de novo. '
                           + (('Há também arquivos mudados à mão: ' + ', '.join(different) + '. ') if different else '')
                           + 'Nada foi alterado.')
    if different and not accept_divergence:
        raise InstallError(f'O código no ar não é o do pacote {PREVIOUS} (commit {previous_commit[:7]}). Pode ser uma correção feita direto '
                           f'na hospedagem, que esta instalação apagaria, ou a {PREVIOUS} ainda não publicada. Arquivos: ' + ', '.join(different)
                           + '. Confira com o dono; para seguir mesmo assim (o backup guarda todos), rode de novo com --aceitar-divergencia. '
                           'Nada foi alterado.')
    missing_schema = schema_360_problems(schema_summary(database))
    if missing_schema:
        raise InstallError(f'A base não está no esquema da {PREVIOUS} ({"; ".join(missing_schema)}). A migração da {VERSION} só cria '
                           f'as tabelas novas dela: confira a {PREVIOUS} no ar e avise o responsável. Nada foi alterado.')
    backup = backups / ('antes-' + VERSION + '-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    backup.mkdir(parents=True, mode=0o700)
    try:
        backup.chmod(0o700)
        previous = {name: ((root / name).read_bytes() if (root / name).is_file() else None) for name in FILES}
        before, schema_before, tables_checked = database_backup(database, backup / 'metas.sqlite3')
        aux_before = auxiliary_counts(database)
        saved = code_backup(root, backup / 'codigo-anterior.zip')
        atomic_write(backup / 'reversao.json', (json.dumps({
            'versao': VERSION, 'versao_anterior': manifest['versao_anterior'], 'raiz': str(root), 'pacote_sha256': package_sha,
            'esquema_antes': schema_before, 'divergencias_aceitas': different,
            'arquivos': {name: {'existia': content is not None, 'sha256_antes': sha256(content) if content is not None else None,
                                'sha256_instalado': manifest['arquivos'][name]['sha256']} for name, content in previous.items()},
        }, indent=2, ensure_ascii=False) + '\n').encode())
        keep_revert_scripts(backup, scripts)
        rehearsal = trial(python, root, backup, payload, before, schema_before)
        if (backup / TRIAL_FOLDER).exists():
            # Garantia, como na 3.6.0: pasta com cópia de ensaio é sempre de tentativa que parou antes da troca.
            raise InstallError(f'Não consegui apagar a cópia do banco usada no ensaio ({backup / TRIAL_FOLDER}). Nada foi alterado '
                               'na aplicação.')
        state = {'etapa': 'troca dos arquivos e conferência na base real', 'pacote_sha256': package_sha, 'raiz': str(root),
                 'esquema_antes': schema_before, 'backups_conhecidos': sorted(data_backups(data)), 'divergencias_aceitas': different,
                 'arquivos_novos': [n for n in NEW_FILES if previous[n] is None], 'arquivos_no_backup_de_codigo': saved,
                 'backup_tabelas_conferidas': tables_checked, 'auxiliares_antes': aux_before,
                 'auxiliares_no_ensaio': rehearsal['auxiliares']}
        # Sai só depois da conferência na base real (ou da volta completa do código): se o processo morrer no meio, a próxima
        # execução sabe que a conferência final não foi feita.
        atomic_write(backup / INSTALL_MARKER, (json.dumps(state, indent=2, ensure_ascii=False) + '\n').encode())
        # Por último antes da troca, gravada de forma atômica e nunca apagada: desta linha em diante a pasta é backup de retorno.
        atomic_write(backup / SWAP_STARTED, (json.dumps({'troca_iniciada': True, 'pacote_sha256': package_sha}) + '\n').encode())
    except BaseException as error:
        # Antes da troca nada mudou no ar: a cópia do banco desta tentativa não fica órfã. A mensagem diz o que aconteceu com ela.
        copied = bool(database_copies(backup))
        gone = discard_attempt(backup)
        left = [] if gone else database_copies(backup)  # o que de fato ficou, depois da tentativa de apagar
        note = ('' if gone and not copied else 'A cópia do banco feita para esta tentativa foi apagada.' if gone else
                f'Não consegui apagar a pasta {backup} desta tentativa' + (' (ainda com cópia do banco, dados privados)' if left else
                                                                          ' (a cópia do banco já saiu)' if copied else '') + ': apague-a à mão.')
        if note and isinstance(error, InstallError):
            raise InstallError(f'{error} {note}') from error
        if note:
            out(note)
        raise
    replaced = []
    try:
        for name, content in payload.items():
            atomic_write(root / name, content)
            replaced.append(name)
        for name, content in payload.items():
            if (root / name).read_bytes() != content:
                raise StepFailure('Arquivo gravado não corresponde ao pacote: ' + name, 'Extraia e envie o pacote de novo.')
        failure = run_startup(python, root)
        if failure:
            raise StepFailure(f'A aplicação nova não subiu sobre a base real ({failure})',
                              'O site segue na versão anterior. Guarde a pasta do backup e avise o responsável.')
        real = check_opening(data, set(state['backups_conhecidos']), before, schema_before, 'base real')
        structural = [p for p in real['problemas'] if not p.startswith('tabelas financeiras mudaram')]
        if structural:
            raise StepFailure('Na base real, a migração não passou nas conferências: ' + '; '.join(structural),
                              'NÃO faça Reload antes de falar com o responsável.',
                              f'A base real pode ter mudado; o banco de antes está em {backup / "metas.sqlite3"}.')
    except BaseException as error:
        cause = error.cause if isinstance(error, StepFailure) else (str(error) if isinstance(error, InstallError) else
                                                                    f'{type(error).__name__}: {error}')
        note = (' ' + error.base_note) if isinstance(error, StepFailure) and error.base_note else ''
        mixed = restore_previous(root, replaced, previous)
        note += base_after_restore(database, schema_before)
        if mixed:
            raise InstallError(f'A instalação parou ({cause}) e o código anterior NÃO pôde ser restaurado: o código no ar está misturado. '
                               f'Ainda na versão {VERSION}: ' + ', '.join(mixed) + '. NÃO faça Reload. Resolva a causa (por exemplo, '
                               f'libere espaço em disco) e rode {revert_command(backup)}.' + note) from error
        try:
            (backup / INSTALL_MARKER).unlink(missing_ok=True)
        except OSError:
            pass
        restored = ('O código anterior foi restaurado e conferido arquivo a arquivo.' if replaced else
                    'Nenhum arquivo do código tinha sido trocado.')
        advice = error.advice if isinstance(error, StepFailure) else 'O site segue na versão anterior. Resolva a causa e rode o instalador de novo.'
        raise InstallError(f'{cause}. {restored}{note} {advice}') from error
    return after_swap(backup, lambda: finish(backup, root, manifest, payload, package_sha, python, real, state, out))


def main(argv=None):
    parser = argparse.ArgumentParser(description=f'Instala a versão {VERSION} sobre a {PREVIOUS} publicada (rodar no console da hospedagem).')
    parser.add_argument('pacote', type=Path)
    parser.add_argument('--raiz', default=os.environ.get('METAS_DEPLOY_ROOT', DEFAULT_ROOT))
    parser.add_argument('--backups', default=None, help='pasta dos backups (padrão: pasta backups ao lado da raiz)')
    parser.add_argument('--aceitar-divergencia', action='store_true')
    args = parser.parse_args(argv)
    try:
        receipt = install(args.pacote, args.raiz, args.backups, args.aceitar_divergencia)
    except InstallError as error:
        raise SystemExit('Instalação interrompida: ' + str(error))
    except (OSError, sqlite3.Error) as error:
        # Falha do sistema (disco cheio, permissão, banco ocupado) antes da troca dos arquivos: da troca em diante, os erros já
        # chegam como InstallError, com o estado real do código no ar.
        raise SystemExit(f'Instalação interrompida por erro do sistema ({type(error).__name__}: {error}). Resolva a causa e rode o '
                         'mesmo comando de novo: antes de qualquer mudança, ele confere o código no ar e diz o que fazer.')
    return 0 if receipt['financeiro_igual'] else 2


if __name__ == '__main__':
    sys.exit(main())
