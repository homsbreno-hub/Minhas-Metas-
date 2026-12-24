"""Instala a versão 3.4.0 no console da hospedagem. Só biblioteca padrão (Python 3.9+).

Uso (na pasta onde o pacote foi extraído, com o mesmo Python da aplicação web):
    python3.13 scripts/instalar.py minhas-metas-3.4.0-<commit>.zip [--raiz /home/Behoms/metas] [--backups /home/Behoms/backups]

Ordem, com parada em qualquer falha:
 1. confere o pacote (lista explícita, sha256 de cada arquivo, os próprios scripts) e a pasta da aplicação;
 2. confere se o código publicado é o registrado em 20/11/2026 (sem --aceitar-divergencia, para se não for);
 3. com as gravações no banco suspensas só durante a cópia: backup do SQLite pela API de backup e PRAGMA integrity_check;
 4. backup do código atual;
 5. ensaio: a aplicação nova sobe (wsgi.py) sobre uma cópia do backup, roda a migração e responde /health;
    as tabelas financeiras precisam ficar iguais;
 6. troca só os arquivos do manifesto (gravação atômica) e confere os sha256;
 7. a aplicação nova sobe uma vez sobre a base real (migração) e as tabelas financeiras são comparadas com as de antes.
Se a etapa 6 ou 7 falhar, o código anterior volta sozinho. O banco nunca é restaurado por este script.
"""
import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from arquivos import FILES, SCRIPTS, VERSION, auxiliary_counts, financial_summary, safe_path, sha256  # noqa: E402

DEFAULT_ROOT = '/home/Behoms/metas'
REQUIRED = ('wsgi.py', 'config.json', 'data/metas.sqlite3', 'data/config.json', 'data/deployment.json', 'data/owner-auth.json')
# Sobe a aplicação como a hospedagem faz no Reload (importa wsgi.py): o Store abre a base, cria o que falta (tabelas,
# índice) e reconcilia a agenda; depois a aplicação precisa responder /health. Pega erro em qualquer módulo do site.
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
    with temporary.open('wb') as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    temporary.chmod(0o644)
    os.replace(temporary, path)


def read_package(archive):
    """Lê e confere o pacote inteiro antes de qualquer mudança. Devolve (manifesto, arquivos)."""
    try:
        with zipfile.ZipFile(archive) as package:
            names = set(package.namelist())
            manifest = json.loads(package.read('manifest.json'))
            expected = {'manifest.json'} | {'payload/' + name for name in manifest['arquivos']} | {'scripts/' + name for name in manifest['scripts']}
            if names != expected:
                raise InstallError('O pacote tem arquivos inesperados ou faltando. Gere o pacote de novo.')
            if manifest['versao'] != VERSION or set(manifest['arquivos']) != set(FILES) or set(manifest['scripts']) != set(SCRIPTS):
                raise InstallError(f'Este instalador é da versão {VERSION} e o pacote não corresponde à lista dela.')
            payload = {name: package.read('payload/' + name) for name in FILES}
            scripts = {name: package.read('scripts/' + name) for name in SCRIPTS}
            digests = {name: manifest['arquivos'][name]['sha256'] for name in FILES}
            if not isinstance(manifest['base_publicada'], dict):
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
    return manifest, payload


def check_root(root):
    missing = [name for name in REQUIRED if not (root / name).is_file()]
    if missing:
        raise InstallError(f'{root} não parece a pasta da aplicação publicada (falta: {", ".join(missing)}). Nada foi alterado.')


def diverged(root, baseline):
    """Arquivos publicados que não batem com o registro da publicação anterior."""
    return sorted(name for name, digest in baseline.items() if not (root / name).is_file() or sha256((root / name).read_bytes()) != digest)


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
    """Backup pela API do SQLite, com as gravações suspensas só durante a cópia. Devolve o resumo financeiro do banco copiado.

    A cópia é conferida com PRAGMA integrity_check e com o resumo financeiro lido na mesma trava.
    """
    with closing(sqlite3.connect('file:' + str(database) + '?mode=rw', uri=True, timeout=30, isolation_level=None)) as writer:
        try:
            writer.execute('BEGIN IMMEDIATE')
        except sqlite3.OperationalError:
            raise InstallError('O banco está ocupado (painel em uso?). Feche o painel e rode de novo. Nada foi alterado.') from None
        try:
            before = financial_summary(database)
            with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True)) as reader, closing(sqlite3.connect(str(target))) as copy:
                reader.backup(copy)
                if copy.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise InstallError('O backup do banco não passou no PRAGMA integrity_check. Nada foi alterado.')
        finally:
            writer.execute('ROLLBACK')  # nada foi gravado por esta conexão: só libera as gravações
    target.chmod(0o600)
    if financial_summary(target) != before:
        raise InstallError('O backup não corresponde ao banco atual. Nada foi alterado.')
    return before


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


def trial(python, root, backup, payload, before):
    """Ensaio numa cópia: a aplicação nova sobe sobre o backup do banco e as tabelas financeiras não podem mudar."""
    place = backup / 'conferencia'
    code = place / 'codigo'
    try:
        for name, data in payload.items():
            atomic_write(code / name, data)
        (code / 'data').mkdir(mode=0o700)
        shutil.copy2(root / 'config.json', code / 'config.json')
        for name in ('config.json', 'deployment.json', 'owner-auth.json'):
            shutil.copy2(root / 'data' / name, code / 'data' / name)
        shutil.copy2(backup / 'metas.sqlite3', code / 'data' / 'metas.sqlite3')
        failure = run_startup(python, code)
        if failure:
            raise InstallError(f'A aplicação nova não subiu sobre a cópia da base ({failure}). Nada foi alterado na aplicação.')
        if financial_summary(code / 'data' / 'metas.sqlite3') != before:
            raise InstallError('No ensaio, a migração mudou tabelas financeiras. Nada foi alterado na aplicação; guarde a pasta do backup e avise o responsável.')
        return auxiliary_counts(code / 'data' / 'metas.sqlite3')
    finally:
        shutil.rmtree(place, ignore_errors=True)  # cópia com dados privados e senha: só o backup fica


def install(archive, root=DEFAULT_ROOT, backups=None, accept_divergence=False, python=None, out=print):
    archive, root = Path(archive).resolve(), Path(root).resolve()
    backups = Path(backups).resolve() if backups else root.parent / 'backups'
    python = python or sys.executable
    package_sha = sha256(archive.read_bytes())
    manifest, payload = read_package(archive)
    check_root(root)
    database = root / 'data' / 'metas.sqlite3'
    different = diverged(root, manifest['base_publicada'])
    if different and not accept_divergence:
        raise InstallError('O código publicado não é o registrado na última publicação (20/11/2026). Pode ser uma correção feita direto '
                           'na hospedagem, que esta instalação apagaria. Arquivos: ' + ', '.join(different) + '. Confira com o dono; '
                           'para seguir mesmo assim (o backup guarda todos), rode de novo com --aceitar-divergencia. Nada foi alterado.')
    backup = backups / ('antes-' + VERSION + '-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    backup.mkdir(parents=True, mode=0o700)
    backup.chmod(0o700)
    previous = {name: ((root / name).read_bytes() if (root / name).is_file() else None) for name in FILES}
    before = database_backup(database, backup / 'metas.sqlite3')
    aux_before = auxiliary_counts(database)
    saved = code_backup(root, backup / 'codigo-anterior.zip')
    (backup / 'reversao.json').write_text(json.dumps({
        'versao': VERSION, 'raiz': str(root), 'pacote_sha256': package_sha,
        'arquivos': {name: {'existia': data is not None, 'sha256_antes': sha256(data) if data is not None else None,
                            'sha256_instalado': manifest['arquivos'][name]['sha256']} for name, data in previous.items()},
    }, indent=2, ensure_ascii=False) + '\n')
    aux_trial = trial(python, root, backup, payload, before)
    replaced = []
    try:
        for name, data in payload.items():
            atomic_write(root / name, data)
            replaced.append(name)
        for name, data in payload.items():
            if (root / name).read_bytes() != data:
                raise InstallError('Arquivo gravado não corresponde ao pacote: ' + name + '. O código anterior foi restaurado.')
        failure = run_startup(python, root)
        if failure:
            raise InstallError(f'A aplicação nova não subiu sobre a base real ({failure}). O código anterior foi restaurado e o site '
                               'segue na versão anterior. Guarde a pasta do backup e avise o responsável.')
        after = financial_summary(database)
        with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True)) as check:
            integrity = check.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok':
            raise InstallError('A base real não passou no PRAGMA integrity_check depois da migração. O código anterior foi restaurado. '
                               'Não faça Reload; avise o responsável.')
    except BaseException:
        for name in reversed(replaced):
            if previous[name] is None:
                (root / name).unlink(missing_ok=True)
            else:
                atomic_write(root / name, previous[name])
        raise
    same = after == before
    receipt = {'status': 'instalado_aguardando_reload' if same else 'instalado_conferir_divergencia',
               'versao': VERSION, 'commit': manifest['commit'], 'pacote_sha256': package_sha, 'backup': str(backup),
               'python': sys.version.split()[0] if python == sys.executable else python,
               'arquivos_atualizados': len(payload), 'arquivos_no_backup_de_codigo': saved, 'divergencias_aceitas': different,
               'financeiro_igual': same, 'integridade': integrity, 'financeiro': after,
               'auxiliares_antes': aux_before, 'auxiliares_no_ensaio': aux_trial, 'auxiliares_depois': auxiliary_counts(database)}
    (backup / 'recibo.json').write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n')
    for path in [backup, *backup.rglob('*')]:
        path.chmod(0o700 if path.is_dir() else 0o600)
    out(json.dumps({k: v for k, v in receipt.items() if k != 'financeiro'}, ensure_ascii=False))
    if not same:
        out('ATENÇÃO: as tabelas financeiras mudaram entre o backup e a conferência final. O ensaio não mudou nada, então '
            'provavelmente houve uso do painel durante a instalação. Compare recibo.json com o painel antes de seguir.')
    out(f'''
Próximos passos:
 1. Aba Web do PythonAnywhere: botão Reload.
 2. Conferir: página pública 200, /api/state sem sessão 401, login, painel no computador e no celular, chat, metas e agenda.
 3. Para voltar só o código: python3 "{Path(__file__).resolve().parent / 'reverter.py'}" "{backup}" e Reload.
Backup desta instalação: {backup}''')
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=f'Instala a versão {VERSION} (rodar no console da hospedagem).')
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
        # Falha do sistema (disco cheio, permissão, banco ocupado). Arquivos já trocados voltaram antes deste ponto.
        raise SystemExit(f'Instalação interrompida por erro do sistema ({type(error).__name__}: {str(error)[:200]}). '
                         'Se algum arquivo já tinha sido trocado, o código anterior foi restaurado. O banco não foi restaurado nem apagado.')
    return 0 if receipt['financeiro_igual'] else 2


if __name__ == '__main__':
    sys.exit(main())
