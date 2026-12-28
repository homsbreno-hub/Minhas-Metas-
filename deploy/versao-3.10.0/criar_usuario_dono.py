"""Cria o usuário 1 (o dono) em data/access.sqlite3, com a 3.9.0 no ar, antes de instalar a 3.10.0 (issue #80). Só biblioteca
padrão (Python 3.9+).

Uso, no console Bash da hospedagem, na pasta onde o pacote foi extraído:
    cd ~/deploy-3.10.0 && python3.13 scripts/criar_usuario_dono.py [--raiz /home/Behoms/metas]

Nenhum argumento leva dado pessoal: a senha atual e o e-mail são digitados sem eco (getpass) e o "como quer ser chamado" por
``input``, com o nome de data/config.json como sugestão. ``--raiz`` existe só para cópias.

De onde vem o código do login: dentro do pacote (``scripts/``), o script confere o sha256 dele mesmo e o de
``payload/access_users.py`` contra o ``manifest.json`` e só então carrega o access_users.py por importlib, a partir dos bytes
conferidos, sem mexer no ``sys.path``. No repositório (``deploy/versao-3.10.0/``, só testes e cópias), carrega o
``access_users.py`` da raiz do repositório. Script e login usam as mesmas normalize_email, find_by_email e
password_matches.

Um único caminho de código: as respostas e a saída só podem ser injetadas por chamada Python
(``main(argv, entrada=..., saida=...)``), e a injeção é recusada quando a raiz resolvida é a da hospedagem (DEFAULT_ROOT).
Pela linha de comando valem sempre getpass e input, com stdin e stdout num terminal e GetPassWarning tratado como erro (sem
terminal, o getpass leria a senha COM eco).

Passos, com parada em qualquer falha:
 0. terminal (fora da injeção);
 1. trava (flock) na pasta da aplicação, a mesma do instalador e da reversão;
 2. pré-condições, só leitura: data/metas.sqlite3, data/owner-auth.json (válido como no CloudAuth) e data/access.sqlite3
    (integrity_check e as tabelas da 3.9.0); contagens das sessões e aparelhos vigentes;
 3. senha atual, conferida contra owner-auth.json; não é gravada, impressa nem contada como tentativa;
 4. e-mail duas vezes, sem eco, normalizado pela regra do login (só ASCII, gramática do type=email); aparece só a máscara;
 5. "como quer ser chamado" (1 a 60 caracteres); nome completo fica vazio (decisão do dono);
 6. numa única transação BEGIN IMMEDIATE: backup pela API do SQLite em data/backups/antes-usuarios-<UTC>.sqlite3 (600, pasta
    700, integrity_check, linhas e conteúdo de cada tabela iguais aos da origem, sha256 em data/backups/SHA256SUMS), as
    tabelas novas, o usuário 1 com o sal, as iterações e o hash de owner-auth.json, e os vínculos das sessões e aparelhos
    vigentes; tudo conferido antes do COMMIT. Se o backup falhar, nada é gravado;
 7. conferência estrutural, só leitura (integrity_check, usuário 1, credencial igual à de owner-auth.json, esquema das quatro
    tabelas antigas igual ao do backup, nenhuma sessão ou aparelho do backup sumido a não ser por vencimento, owner-auth.json
    com o mesmo sha256);
 8. conferência de ponta a ponta: e-mail e senha digitados de novo, pelo mesmo caminho do /entrar;
 9. recibo em data/backups/recibo-usuarios-<UTC>.json (600): só números, caminhos, a máscara do e-mail e a impressão dele
    (HMAC-SHA256 com o sal de owner-auth.json, que não revela o e-mail). O recibo nasce "pendente" ANTES do COMMIT do passo 6
    e só é trocado pelo final depois das conferências 7 e 8: um Ctrl+C ou uma queda entre o COMMIT e a conferência de ponta a
    ponta deixa o recibo mais recente pendente, e o instalador recusa a troca.

Idempotente: rodar de novo com os mesmos dados não muda users e só liga as sessões e aparelhos surgidos depois; dados
diferentes param sem gravar. Cada execução faz um backup novo, e nenhum código apaga backup (decisão do dono).

Este arquivo também serve de base para corrigir_email_dono.py e restaurar_acesso.py, da mesma pasta.
"""
import argparse
import errno
import fcntl
import getpass
import hashlib
import hmac
import importlib.util
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import time
import warnings
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

VERSION = '3.10.0'
PREVIOUS = '3.9.0'
DEFAULT_ROOT = '/home/Behoms/metas'
HERE = Path(__file__).resolve().parent
OWNER_ID = 1
# Tabelas da 3.9.0 em access.sqlite3: o esquema delas não muda (INSERT posicional na 3.9.0).
OLD_TABLES = ('sessions', 'attempts', 'checking', 'devices')
NEW_TABLES = ('users', 'session_users', 'device_users')
BACKUP_PREFIX = 'antes-usuarios-'
RECEIPT_PREFIX = 'recibo-usuarios-'
SUMS = 'SHA256SUMS'
END_TO_END_OK = 'ok'
# Recibo gravado ANTES do COMMIT: a gravação aconteceu (ou vai acontecer) e as conferências ainda não foram feitas. Só depois
# delas ele é substituído pelo recibo final. O instalador recusa um recibo pendente.
PENDING = 'pendente'


class Parada(Exception):
    """Motivo da parada, já no texto do console. Diz o que foi (ou não) alterado."""


# --- Código do login: pacote extraído ou repositório -------------------------------------------------------------------

def sha256(data):
    return hashlib.sha256(data).hexdigest()


def origem(aqui=HERE):
    """De onde o script roda: ('pacote', pasta do pacote extraído) ou ('repositorio', raiz do repositório)."""
    if aqui.name == 'scripts' and (aqui.parent / 'manifest.json').is_file() and (aqui.parent / 'payload').is_dir():
        return 'pacote', aqui.parent
    repo = aqui.parent.parent
    if aqui.name == 'versao-' + VERSION and aqui.parent.name == 'deploy' and (repo / 'access_users.py').is_file():
        return 'repositorio', repo
    raise Parada('Este script precisa rodar de dentro do pacote extraído (scripts/ ao lado de payload/ e manifest.json). '
                 'Nada foi alterado.')


def manifesto(pasta):
    try:
        manifest = json.loads((pasta / 'manifest.json').read_text())
        if manifest['versao'] != VERSION or not isinstance(manifest['scripts'], dict) or not isinstance(manifest['arquivos'], dict):
            raise ValueError
        return manifest
    except (OSError, ValueError, KeyError, TypeError):
        raise Parada(f'O manifest.json do pacote não é o da {VERSION}. Extraia o pacote de novo numa pasta vazia. '
                     'Nada foi alterado.') from None


def conferir_scripts(nomes, aqui=HERE):
    """No pacote, o sha256 de cada script de ``nomes`` (desta pasta) precisa ser o do manifesto. Devolve (modo, pasta)."""
    modo, pasta = origem(aqui)
    if modo == 'pacote':
        scripts = manifesto(pasta)['scripts']
        for nome in nomes:
            try:
                igual = sha256((aqui / nome).read_bytes()) == scripts.get(nome)
            except OSError:
                igual = False
            if not igual:
                raise Parada(f'O script {nome} não é o do pacote. Extraia o pacote de novo numa pasta vazia. Nada foi alterado.')
    return modo, pasta


def carregar_modulo(caminho, dados, nome):
    """Módulo a partir de bytes já conferidos (importlib, sem sys.path nem sys.modules): o que roda é o que foi conferido."""
    spec = importlib.util.spec_from_file_location(nome, str(caminho))
    modulo = importlib.util.module_from_spec(spec)
    exec(compile(dados, str(caminho), 'exec'), modulo.__dict__)
    return modulo


def carregar_access_users(aqui=HERE):
    """access_users.py do pacote (sha256 conferido contra o manifesto) ou, no repositório, o da raiz dele."""
    modo, pasta = origem(aqui)
    if modo == 'pacote':
        caminho = pasta / 'payload' / 'access_users.py'
        esperado = (manifesto(pasta)['arquivos'].get('access_users.py') or {}).get('sha256')
    else:
        caminho, esperado = pasta / 'access_users.py', None
    try:
        dados = caminho.read_bytes()
    except OSError:
        raise Parada('Não encontrei ' + str(caminho) + '. Extraia o pacote de novo numa pasta vazia. Nada foi alterado.') from None
    if modo == 'pacote' and sha256(dados) != esperado:
        raise Parada('payload/access_users.py não é o do pacote (sha256 diferente do manifest.json). Extraia o pacote de novo '
                     'numa pasta vazia. Nada foi alterado.')
    return carregar_modulo(caminho, dados, '_access_users_' + VERSION.replace('.', '_'))


def sha256_cloud_app_anterior(aqui=HERE):
    """sha256 do cloud_app.py da 3.9.0 publicada: do manifesto (``base_publicada``) no pacote; no repositório, do commit
    registrado em deploy/versao-3.9.0/publicacao.json."""
    modo, pasta = origem(aqui)
    if modo == 'pacote':
        digest = (manifesto(pasta).get('base_publicada') or {}).get('cloud_app.py')
        if not isinstance(digest, str) or len(digest) != 64:
            raise Parada('O manifest.json não traz o sha256 do cloud_app.py da ' + PREVIOUS + '. Nada foi alterado.')
        return digest
    try:
        commit = json.loads((pasta / 'deploy' / ('versao-' + PREVIOUS) / 'publicacao.json').read_text())['commit']
        feito = subprocess.run(['git', '-C', str(pasta), 'show', commit + ':cloud_app.py'], capture_output=True, timeout=60)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        feito = None
    if feito is None or feito.returncode:
        raise Parada('Não consegui ler o cloud_app.py da ' + PREVIOUS + ' no repositório. Nada foi alterado.')
    return sha256(feito.stdout)


# --- Console: terminal de verdade ou entrada injetada por chamada Python -----------------------------------------------

class Console:
    def __init__(self, entrada=None, saida=None):
        self.injetada = entrada is not None
        self._respostas = iter(entrada) if entrada is not None else None
        self.saida = saida if saida is not None else sys.stdout

    def dizer(self, texto=''):
        self.saida.write(texto + '\n')
        self.saida.flush()

    def _injetada(self, pergunta):
        self.saida.write(pergunta + '\n')
        try:
            resposta = next(self._respostas)
        except StopIteration:
            raise Parada('As respostas acabaram antes da pergunta "' + pergunta.strip() + '". Nada foi alterado.') from None
        if not isinstance(resposta, str):
            raise Parada('Resposta injetada que não é texto. Nada foi alterado.')
        return resposta

    def secreto(self, pergunta):
        """Sem eco. Na linha de comando, getpass; GetPassWarning (eco ligado) vira erro em ``executar``."""
        return self._injetada(pergunta) if self.injetada else getpass.getpass(pergunta)

    def pergunta(self, pergunta):
        return self._injetada(pergunta) if self.injetada else input(pergunta)


def raiz_real(raiz):
    return Path(raiz).expanduser().resolve() == Path(DEFAULT_ROOT).resolve()


SEM_ESCONDER = ('Este console não consegue esconder o que é digitado, e parei antes de ler a resposta. Use o console Bash da '
                'hospedagem.')


def executar(passos, argv, entrada, saida, descricao, argumentos=(), aqui=HERE):
    """Roda ``passos(parser, argv, console, aqui)`` com as regras comuns aos três scripts e devolve o código de saída
    (0 = tudo certo).

    Terminal: fora da injeção, stdin e stdout precisam ser terminais (sem eles, para antes de pedir qualquer dado), e
    GetPassWarning é erro. Injeção: recusada quando a raiz resolvida é a da hospedagem. Repositório: nunca na hospedagem.
    ``argumentos``: (nome, opções do add_argument) além de --raiz."""
    console = Console(entrada, saida)
    parser = argparse.ArgumentParser(description=descricao)
    parser.add_argument('--raiz', default=DEFAULT_ROOT, help='pasta da aplicação (padrão: ' + DEFAULT_ROOT + ')')
    for nome, opcoes in argumentos:
        parser.add_argument(nome, **opcoes)
    try:
        with warnings.catch_warnings():
            if not console.injetada:
                # Sem conseguir desligar o eco, o getpass leria COM eco e só emitiria este aviso: aqui ele para o script.
                warnings.simplefilter('error', getpass.GetPassWarning)
            return passos(parser, argv, console, aqui)
    except getpass.GetPassWarning:
        console.dizer(SEM_ESCONDER + ' Nada foi alterado.')
        return 1
    except Parada as parada:
        console.dizer(str(parada))
        return 1


def preparar(parser, argv, console, aqui=HERE):
    """Lê os argumentos e aplica as regras de terminal e de raiz. Devolve (args, raiz)."""
    args = parser.parse_args(argv)
    real = raiz_real(args.raiz)
    if console.injetada and real:
        raise Parada('Entrada injetada não é aceita na pasta da aplicação publicada (' + DEFAULT_ROOT + '). Rode pela linha de '
                     'comando, no console. Nada foi alterado.')
    modo, _ = origem(aqui)
    if modo == 'repositorio' and real:
        raise Parada('Na hospedagem, rode o script de dentro do pacote extraído (scripts/). Nada foi alterado.')
    if not console.injetada and not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Parada('Rode este comando num console interativo (terminal): ele pede dados sem mostrar na tela e não aceita '
                     'entrada nem saída redirecionadas. Nenhum dado foi pedido e nada foi alterado.')
    raiz = Path(args.raiz).expanduser().resolve()
    if not raiz.is_dir():
        raise Parada(str(raiz) + ' não existe. Nada foi alterado.')
    return args, raiz


@contextmanager
def interrompido(efeito='Nada foi alterado.'):
    """Ctrl+C ou fim da entrada viram uma parada com o efeito real (a transação aberta já foi desfeita)."""
    try:
        yield
    except (KeyboardInterrupt, EOFError):
        raise Parada('Interrompido. ' + efeito) from None


@contextmanager
def trava(raiz):
    """A mesma trava do instalador e da reversão (flock exclusivo na própria pasta da aplicação): nunca roda junto com uma
    instalação, uma reversão ou outro destes scripts. O sistema solta a trava se o processo morrer."""
    handle = os.open(str(raiz), os.O_RDONLY)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Parada('Outra instalação, reversão ou script do acesso está rodando agora para esta aplicação (outro '
                         'console?). Espere terminar e confira a mensagem dele. Nada foi alterado.') from None
        except OSError as erro:
            raise Parada('Não consegui travar ' + str(raiz) + ' contra uma instalação ao mesmo tempo (' + str(erro.strerror or erro)
                         + '). Nada foi alterado.') from None
        yield
    finally:
        os.close(handle)


# --- Leitura e conferência do banco de acesso --------------------------------------------------------------------------

def somente_leitura(caminho):
    return sqlite3.connect('file:' + str(caminho) + '?mode=ro', uri=True, timeout=30)


def nomes_tabelas(db):
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def esquema(db, tabelas=None, banco='main'):
    """SQL de criação de cada objeto (tabelas, índices, gatilhos e visões); com ``tabelas``, só os delas. ``banco``: 'main'
    ou o nome de um banco anexado."""
    linhas = db.execute("SELECT type,name,tbl_name,COALESCE(sql,'') FROM " + banco + ".sqlite_master WHERE name NOT LIKE "
                        "'sqlite_%' ORDER BY type,name").fetchall()
    return [linha for linha in linhas if tabelas is None or linha[2] in tabelas]


def resumo(db):
    """Linhas e hash do conteúdo (todas as colunas) de cada tabela, e o esquema inteiro."""
    resultado = {}
    for tabela in sorted(nomes_tabelas(db)):
        colunas = ', '.join('"' + row[1] + '"' for row in db.execute('PRAGMA table_info("' + tabela + '")'))
        digest, linhas = hashlib.sha256(), 0
        for row in db.execute('SELECT ' + colunas + ' FROM "' + tabela + '" ORDER BY ' + colunas):
            digest.update(json.dumps(list(row), default=repr).encode())
            digest.update(b'\n')
            linhas += 1
        resultado[tabela] = (linhas, digest.hexdigest())
    return {'tabelas': resultado, 'esquema': esquema(db)}


def integro(caminho):
    try:
        with closing(somente_leitura(caminho)) as db:
            return db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    except sqlite3.Error:
        return False


def credencial_do_dono(data):
    """owner-auth.json com as validações do CloudAuth. Devolve (credencial, sha256 do arquivo)."""
    caminho = data / 'owner-auth.json'
    try:
        bruto = caminho.read_bytes()
        dados = json.loads(bruto)
        credencial = {'salt': dados['salt'], 'iterations': dados['iterations'], 'password_hash': dados['password_hash']}
        valida = (isinstance(credencial['iterations'], int) and credencial['iterations'] >= 600000
                  and len(bytes.fromhex(credencial['salt'])) >= 16 and len(bytes.fromhex(credencial['password_hash'])) == 32)
    except (OSError, ValueError, KeyError, TypeError):
        valida = False
    if not valida:
        raise Parada('data/owner-auth.json não é uma configuração de acesso válida. Nada foi alterado.')
    return credencial, sha256(bruto)


def sha256_arquivo(caminho):
    try:
        return sha256(caminho.read_bytes())
    except OSError:
        return None


def vigentes(db, agora):
    return {tabela: db.execute('SELECT COUNT(*) FROM ' + tabela + ' WHERE expires>?', (agora,)).fetchone()[0]
            for tabela in ('sessions', 'devices')}


def estado_inicial(data, agora):
    """Pré-condições, só leitura. Devolve (credencial, sha256 de owner-auth.json, vigentes, usuários já gravados)."""
    faltando = [nome for nome in ('metas.sqlite3', 'owner-auth.json', 'access.sqlite3') if not (data / nome).is_file()]
    if faltando:
        raise Parada('Falta em ' + str(data) + ': ' + ', '.join(faltando) + '. Esta não parece a pasta da aplicação publicada. '
                     'Nada foi alterado.')
    credencial, sha_auth = credencial_do_dono(data)
    if not integro(data / 'access.sqlite3'):
        raise Parada('data/access.sqlite3 não passou no PRAGMA integrity_check. Nada foi alterado.')
    with closing(somente_leitura(data / 'access.sqlite3')) as db:
        tabelas = nomes_tabelas(db)
        faltando = [tabela for tabela in OLD_TABLES if tabela not in tabelas]
        if faltando:
            raise Parada('data/access.sqlite3 não tem as tabelas da ' + PREVIOUS + ' (' + ', '.join(faltando) + '). Nada foi alterado.')
        abertos = vigentes(db, agora)
        usuarios = db.execute('SELECT id,email,preferred_name,salt,iterations,password_hash,status FROM users ORDER BY id').fetchall() \
            if 'users' in tabelas else []
    return credencial, sha_auth, abertos, usuarios


def senha_confere(au, credencial, senha):
    """A senha atual, pela mesma função do login (PBKDF2 e compare_digest), contra owner-auth.json."""
    return au.password_matches({'id': au.OWNER_ID, 'status': au.ACTIVE, **credencial}, senha, credencial)


def mascara(email):
    local, dominio = email.split('@', 1)
    return local[0] + '***@' + dominio


def pedir_senha_atual(console, au, credencial):
    senha = console.secreto('Senha atual do painel (não aparece na tela): ')
    if not senha_confere(au, credencial, senha):
        raise Parada('A senha não confere com a do painel. Nada foi alterado.')


def pedir_email(console, au, rotulo='E-mail'):
    primeiro = console.secreto(rotulo + ' (não aparece na tela): ')
    email = au.normalize_email(primeiro)
    if email is None:
        raise Parada('Esse e-mail não é válido para a entrada. Use letras sem acento, números e um só @, como no campo do '
                     'navegador. Nada foi alterado.')
    if au.normalize_email(console.secreto('Repita o ' + rotulo[0].lower() + rotulo[1:] + ': ')) != email:
        raise Parada('Os dois e-mails digitados não são iguais. Nada foi alterado.')
    console.dizer('E-mail para conferência: ' + mascara(email))
    return email


def sugestao_de_nome(data, usuarios):
    if usuarios and usuarios[0][0] == OWNER_ID:
        return usuarios[0][2]
    try:
        nome = json.loads((data / 'config.json').read_text()).get('owner')
    except (OSError, ValueError, AttributeError):
        return None
    return nome.strip() if isinstance(nome, str) and 1 <= len(nome.strip()) <= 60 else None


def pedir_nome(console, sugestao):
    for _ in range(3):
        texto = console.pergunta('Como quer ser chamado no painel?' + (' [Enter: ' + sugestao + ']' if sugestao else '') + ' ')
        nome = texto.strip() or (sugestao or '')
        if 1 <= len(nome) <= 60:
            return nome
        console.dizer('Use de 1 a 60 caracteres.')
    raise Parada('Nome não informado. Nada foi alterado.')


# --- Backup e gravação ------------------------------------------------------------------------------------------------

def carimbo():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')


def pasta_de_backups(data):
    pasta = data / 'backups'
    try:
        pasta.mkdir(mode=0o700, exist_ok=True)
        os.chmod(str(pasta), 0o700)
    except OSError as erro:
        raise Parada('Não consegui preparar ' + str(pasta) + ' (' + str(erro.strerror or erro) + '). Nada foi alterado.') from None
    return pasta


def arquivo_novo(caminho, conteudo):
    """Cria o arquivo com 600 desde o início (nunca sobrescreve)."""
    handle = os.open(str(caminho), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, 'wb') as saida:
        saida.write(conteudo)
        saida.flush()
        os.fsync(saida.fileno())
    os.chmod(str(caminho), 0o600)


def registrar_sha256(pasta, caminho):
    """Acrescenta ``<sha256>  <nome>`` em SHA256SUMS (600) e devolve o sha256."""
    digest = sha256(caminho.read_bytes())
    somas = pasta / SUMS
    handle = os.open(str(somas), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(handle, 'a') as saida:
        saida.write(digest + '  ' + caminho.name + '\n')
        saida.flush()
        os.fsync(saida.fileno())
    os.chmod(str(somas), 0o600)
    return digest


def sha256_registrado(caminho):
    """sha256 de ``caminho`` registrado no SHA256SUMS da mesma pasta, ou None."""
    try:
        linhas = (caminho.parent / SUMS).read_text().splitlines()
    except OSError:
        return None
    achados = [linha.split('  ', 1)[0] for linha in linhas if linha.endswith('  ' + caminho.name)]
    return achados[-1] if achados else None


def backup_conferido(origem_db, destino):
    """Backup pela API do SQLite de ``origem_db`` (arquivo), chamado com a origem em BEGIN IMMEDIATE por outra conexão: nada
    muda durante a cópia. A cópia sai com 600, passa no integrity_check e tem linhas, conteúdo e esquema iguais aos da origem;
    só então ganha o nome final e o sha256 entra em SHA256SUMS. Falha: Parada, e a cópia parcial (nunca registrada) sai; numa
    interrupção (Ctrl+C), a cópia parcial também sai e a interrupção segue."""
    parcial = destino.with_name('.' + destino.name + '.parcial')
    try:
        arquivo_novo(parcial, b'')
        with closing(somente_leitura(origem_db)) as leitor:
            antes = resumo(leitor)
            with closing(sqlite3.connect(str(parcial))) as copia:
                leitor.backup(copia)
        if not integro(parcial):
            raise Parada('O backup do acesso não passou no PRAGMA integrity_check. Nada foi alterado.')
        with closing(somente_leitura(parcial)) as copia:
            if resumo(copia) != antes:
                raise Parada('O backup do acesso não corresponde ao banco atual. Nada foi alterado.')
        os.replace(str(parcial), str(destino))
    except Parada:
        _apagar_parcial(parcial)
        raise
    except (OSError, sqlite3.Error) as erro:
        _apagar_parcial(parcial)
        raise Parada('O backup do acesso falhou (' + type(erro).__name__ + ': ' + str(getattr(erro, 'strerror', None) or erro)
                     + '). Nada foi alterado.') from None
    except BaseException:
        # Ctrl+C (KeyboardInterrupt) ou outra saída no meio da cópia: a cópia oculta já pode ter e-mail e hash, e a saída vai
        # dizer "Nada foi alterado". Ela sai antes de a interrupção seguir.
        _apagar_parcial(parcial)
        raise
    try:
        digest = registrar_sha256(destino.parent, destino)
    except OSError as erro:
        raise Parada('O backup ficou em ' + str(destino) + ', mas não consegui registrar o sha256 dele (' + str(erro.strerror or erro)
                     + '). Nada foi alterado no acesso.') from None
    return digest, sum(linhas for linhas, _ in antes['tabelas'].values())


def _apagar_parcial(parcial):
    for caminho in (parcial, parcial.with_name(parcial.name + '-journal')):
        try:
            caminho.unlink()
        except OSError:
            pass


@contextmanager
def transacao(caminho, anexo=None):
    """Conexão com BEGIN IMMEDIATE: COMMIT explícito por quem usa; qualquer exceção desfaz tudo. ``anexo``: banco anexado
    como ``b``, só leitura (o ATTACH vem antes da transação)."""
    db = sqlite3.connect('file:' + str(caminho) + '?mode=rw', uri=True, timeout=30, isolation_level=None)
    try:
        if anexo is not None:
            db.execute('ATTACH DATABASE ? AS b', ('file:' + str(anexo) + '?mode=ro',))
        try:
            db.execute('BEGIN IMMEDIATE')
        except sqlite3.OperationalError:
            raise Parada('O banco de acesso está ocupado. Espere alguns segundos e rode de novo. Nada foi alterado.') from None
        try:
            yield db
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise
        if db.in_transaction:
            db.execute('ROLLBACK')
            raise Parada('A gravação não foi concluída. Nada foi alterado.')
    finally:
        db.close()


def mesma_credencial(linha, credencial):
    salt, iterations, password_hash = linha
    return (hmac.compare_digest(str(salt), credencial['salt']) and iterations == credencial['iterations']
            and hmac.compare_digest(str(password_hash), credencial['password_hash']))


def gravar_usuario(db, au, email, nome, credencial, agora):
    """Tabelas novas, usuário 1 e vínculos dos vigentes, dentro da transação. Devolve (criado, sessões ligadas, aparelhos ligados)."""
    au.ensure_schema(db)
    usuarios = db.execute('SELECT id,email,preferred_name,salt,iterations,password_hash,status,full_name FROM users ORDER BY id').fetchall()
    if not usuarios:
        au.create_user(db, email, nome, credencial['salt'], credencial['iterations'], credencial['password_hash'],
                       full_name='', user_id=OWNER_ID, now=agora)
        criado = True
    elif (len(usuarios) == 1 and usuarios[0][0] == OWNER_ID and usuarios[0][1] == email and usuarios[0][2] == nome
          and usuarios[0][6] == au.ACTIVE and mesma_credencial(usuarios[0][3:6], credencial)):
        criado = False
    else:
        raise Parada('O acesso já tem um usuário com outros dados (e-mail, nome, senha ou situação diferentes dos de agora) ou '
                     'mais de um usuário. Nada foi alterado. Para corrigir só o e-mail do dono, use scripts/corrigir_email_dono.py.')
    sessoes = db.execute('INSERT OR IGNORE INTO session_users(session_digest,user_id) SELECT digest,? FROM sessions WHERE expires>?',
                         (OWNER_ID, agora)).rowcount
    aparelhos = db.execute('INSERT OR IGNORE INTO device_users(device_digest,user_id) SELECT digest,? FROM devices WHERE expires>?',
                           (OWNER_ID, agora)).rowcount
    return criado, sessoes, aparelhos


def problemas_do_usuario(db, au, credencial):
    """users com exatamente o usuário 1, ativo e com a credencial de owner-auth.json. Lista vazia quando está certo."""
    usuarios = db.execute('SELECT id,status,salt,iterations,password_hash FROM users').fetchall()
    if len(usuarios) != 1 or usuarios[0][0] != OWNER_ID or usuarios[0][1] != au.ACTIVE or not mesma_credencial(usuarios[0][2:], credencial):
        return ['o usuário 1 não ficou como esperado']
    return []


def problemas_na_transacao(db, au, credencial, agora):
    """Conferência antes do COMMIT, na mesma transação: usuário 1 único, ativo e com a credencial de owner-auth.json, e toda
    sessão e todo aparelho vigentes com vínculo."""
    problemas = problemas_do_usuario(db, au, credencial)
    for tabela, vinculos, coluna in (('sessions', 'session_users', 'session_digest'), ('devices', 'device_users', 'device_digest')):
        soltos = db.execute('SELECT COUNT(*) FROM ' + tabela + ' t LEFT JOIN ' + vinculos + ' v ON v.' + coluna + '=t.digest '
                            'WHERE t.expires>? AND v.' + coluna + ' IS NULL', (agora,)).fetchone()[0]
        if soltos:
            problemas.append(str(soltos) + (' sessão(ões)' if tabela == 'sessions' else ' aparelho(s)') + ' sem vínculo')
    return problemas


def conferencia_estrutural(data, backup, au, credencial, sha_auth):
    """Só leitura, depois do COMMIT. Lista vazia quando está tudo certo."""
    acesso = data / 'access.sqlite3'
    problemas = []
    if not integro(acesso):
        return ['data/access.sqlite3 não passou no PRAGMA integrity_check']
    agora = time.time()
    with closing(somente_leitura(acesso)) as db, closing(somente_leitura(backup)) as antes:
        usuarios = db.execute('SELECT id,status,salt,iterations,password_hash FROM users').fetchall()
        if len(usuarios) != 1 or usuarios[0][0] != OWNER_ID or usuarios[0][1] != au.ACTIVE:
            problemas.append('users não tem exatamente o usuário 1 ativo')
        elif not mesma_credencial(usuarios[0][2:], credencial):
            problemas.append('a senha do usuário 1 não é a de owner-auth.json')
        if esquema(db, OLD_TABLES) != esquema(antes, OLD_TABLES):
            problemas.append('o esquema das tabelas da ' + PREVIOUS + ' mudou')
        for tabela in ('sessions', 'devices'):
            atuais = {row[0] for row in db.execute('SELECT digest FROM ' + tabela)}
            sumidos = [digest for digest, expires in antes.execute('SELECT digest,expires FROM ' + tabela)
                       if digest not in atuais and expires > agora]
            if sumidos:
                problemas.append(str(len(sumidos)) + (' sessão(ões)' if tabela == 'sessions' else ' aparelho(s)')
                                 + ' do backup sumiram sem vencer (alguém saiu do painel agora?)')
    if sha256_arquivo(data / 'owner-auth.json') != sha_auth:
        problemas.append('data/owner-auth.json mudou')
    return problemas


def ponta_a_ponta(console, au, acesso, credencial):
    """O caminho do /entrar: normalize_email, find_by_email e password_matches (PBKDF2 sempre, também sem usuário)."""
    console.dizer('Conferência de ponta a ponta: digite de novo o e-mail e a senha, como no /entrar.')
    email = console.secreto('E-mail (não aparece na tela): ')
    senha = console.secreto('Senha (não aparece na tela): ')
    with closing(somente_leitura(acesso)) as db:
        usuario = au.find_by_email(db, email)
    falsa = au.dummy_credentials(credencial['iterations'], secrets.token_hex(16), secrets.token_hex(32))
    return au.password_matches(usuario, senha, falsa)


def gravar_atomico(caminho, conteudo, novo=False):
    """Grava ``conteudo`` em ``caminho`` de uma vez: primeiro no temporário oculto ``.<nome>.novo`` (arquivo_novo, 600, com
    fsync) e só então os.replace para o nome final. Em qualquer falha, inclusive Ctrl+C ou disco cheio no meio da escrita,
    o temporário sai e o nome final fica como estava (nunca um recibo cortado, que a trava do instalador recusaria para
    sempre). ``novo``: o nome final não pode existir antes."""
    temporario = caminho.with_name('.' + caminho.name + '.novo')
    try:
        if novo and caminho.exists():
            raise FileExistsError(errno.EEXIST, 'já existe', str(caminho))
        try:
            temporario.unlink()
        except FileNotFoundError:
            pass
        arquivo_novo(temporario, conteudo)
        os.replace(str(temporario), str(caminho))
    except BaseException:
        try:
            temporario.unlink()
        except OSError:
            pass
        raise


def gravar_recibo(pasta, prefixo, recibo):
    """Recibo novo em ``pasta``, gravado de uma vez (gravar_atomico)."""
    caminho = pasta / (prefixo + recibo['data_utc'] + '.json')
    gravar_atomico(caminho, (json.dumps(recibo, indent=2, ensure_ascii=False) + '\n').encode(), novo=True)
    return caminho


def impressao_email(credencial, email):
    """Impressão do e-mail para o recibo: HMAC-SHA256 do e-mail normalizado com o sal de owner-auth.json como chave (hex).
    O instalador refaz a conta com o users.email gravado e o mesmo sal; o recibo não revela o e-mail (a máscara sozinha não
    distingue pessoa@ de pesoa@)."""
    return hmac.new(bytes.fromhex(credencial['salt']), email.encode('ascii'), hashlib.sha256).hexdigest()


def gravar_recibo_pendente(pasta, prefixo, recibo, backup):
    """Recibo com as conferências 'pendente', gravado dentro da transação, antes do COMMIT. Se não der para gravar, nada é
    gravado no acesso (a transação é desfeita)."""
    try:
        return gravar_recibo(pasta, prefixo, dict(recibo, conferencia_estrutural=PENDING, conferencia_ponta_a_ponta=PENDING,
                                                  owner_auth_inalterado=None, data_ponta_a_ponta_utc=None))
    except OSError as erro:
        raise Parada('Não consegui gravar o recibo em ' + str(pasta) + ' (' + str(erro.strerror or erro) + '). Nada foi alterado; '
                     'o backup ficou em ' + str(backup) + '.') from None


def concluir_recibo(caminho, recibo):
    """Troca o recibo pendente pelo final, de uma vez (arquivo novo com 600 e os.replace)."""
    try:
        gravar_atomico(caminho, (json.dumps(recibo, indent=2, ensure_ascii=False) + '\n').encode())
    except OSError as erro:
        raise Parada('Não consegui gravar o recibo final em ' + str(caminho) + ' (' + str(erro.strerror or erro) + '). Ele '
                     'ficou pendente e o instalador recusa a troca: rode este script de novo.') from None


# --- Fluxo --------------------------------------------------------------------------------------------------------------

def _passos(parser, argv, console, aqui=HERE):
    args, raiz = preparar(parser, argv, console, aqui)
    conferir_scripts(['criar_usuario_dono.py'], aqui)
    au = carregar_access_users(aqui)
    data = raiz / 'data'
    console.dizer('Minhas Metas ' + VERSION + ': usuário do dono para a entrada com e-mail e senha (issue #80).')
    console.dizer('Aplicação: ' + str(raiz))
    with trava(raiz):
        with interrompido():
            agora = time.time()
            credencial, sha_auth, abertos, usuarios = estado_inicial(data, agora)
            console.dizer('Sessões abertas agora: %d; aparelhos lembrados: %d.' % (abertos['sessions'], abertos['devices']))
            if usuarios:
                console.dizer('O acesso já tem %d usuário(s): os dados digitados precisam ser os mesmos, senão nada muda.' % len(usuarios))
            pedir_senha_atual(console, au, credencial)
            email = pedir_email(console, au)
            nome = pedir_nome(console, sugestao_de_nome(data, usuarios))
            pasta = pasta_de_backups(data)
            data_utc = carimbo()
            backup = pasta / (BACKUP_PREFIX + data_utc + '.sqlite3')
            acesso = data / 'access.sqlite3'
            with transacao(acesso) as db:
                sha_backup, linhas_backup = backup_conferido(acesso, backup)
                console.dizer('Backup do acesso: ' + str(backup) + ' (%d linhas; sha256 em %s).' % (linhas_backup, SUMS))
                agora = time.time()
                criado, sessoes, aparelhos = gravar_usuario(db, au, email, nome, credencial, agora)
                problemas = problemas_na_transacao(db, au, credencial, agora)
                if problemas:
                    raise Parada('A gravação não passou na conferência (' + '; '.join(problemas) + '). Nada foi alterado; o '
                                 'backup ficou em ' + str(backup) + '.')
                recibo = {'versao': VERSION, 'script': 'criar_usuario_dono.py', 'data_utc': data_utc, 'raiz': str(raiz),
                          'backup': str(backup), 'backup_sha256': sha_backup, 'usuario_criado': criado, 'usuarios': 1,
                          'email_mascara': mascara(email), 'email_impressao': impressao_email(credencial, email),
                          'sessoes_vigentes': abertos['sessions'], 'aparelhos_vigentes': abertos['devices'],
                          'vinculos_novos_sessoes': sessoes, 'vinculos_novos_aparelhos': aparelhos}
                # Antes do COMMIT: daqui em diante, o recibo mais recente é este, pendente, até as conferências terminarem.
                caminho = gravar_recibo_pendente(pasta, RECEIPT_PREFIX, recibo, backup)
                db.execute('COMMIT')
        console.dizer(('Usuário 1 criado.' if criado else 'Usuário 1 já estava gravado com estes dados: nada mudou em users.')
                      + ' Vínculos novos: %d sessão(ões), %d aparelho(s).' % (sessoes, aparelhos))
        estrutural = conferencia_estrutural(data, backup, au, credencial, sha_auth)
        console.dizer('Conferência estrutural: ' + ('ok' if not estrutural else 'REPROVADA (' + '; '.join(estrutural) + ')'))
        with interrompido('O usuário ficou gravado; a conferência de ponta a ponta não foi feita, o recibo ficou pendente e o '
                          'instalador recusa a troca sem ela. Rode este script de novo para conferir.'):
            try:
                ok = not estrutural and ponta_a_ponta(console, au, acesso, credencial)
            except getpass.GetPassWarning:
                raise Parada(SEM_ESCONDER + ' O usuário ficou gravado; a conferência de ponta a ponta não foi feita e o recibo '
                             'ficou pendente.') from None
            recibo.update(owner_auth_inalterado=sha256_arquivo(data / 'owner-auth.json') == sha_auth,
                          conferencia_estrutural='ok' if not estrutural else 'reprovada',
                          conferencia_ponta_a_ponta=END_TO_END_OK if ok else ('nao_feita' if estrutural else 'reprovada'),
                          data_ponta_a_ponta_utc=None if estrutural else carimbo())
            concluir_recibo(caminho, recibo)
        if ok:
            console.dizer('Conferência de ponta a ponta: ok')
            console.dizer('Recibo: ' + str(caminho))
            return 0
        if estrutural:
            console.dizer('O usuário ficou gravado, mas a conferência estrutural reprovou. Não instale a ' + VERSION + '. Recibo: '
                          + str(caminho))
            return 1
        console.dizer('Conferência de ponta a ponta: REPROVADA. O e-mail e a senha digitados agora não entram com o usuário '
                      'gravado. O usuário ficou gravado e nada mais foi alterado; o instalador da ' + VERSION + ' recusa a troca. '
                      'A correção é decisão do dono: scripts/corrigir_email_dono.py (e-mail gravado errado) ou rodar este '
                      'script de novo para conferir outra vez. Recibo: ' + str(caminho))
        return 1


def main(argv=None, entrada=None, saida=None):
    """Linha de comando: ``main()``. Testes e cópias: ``main([...,'--raiz', pasta], entrada=[respostas], saida=io.StringIO())``.

    Ordem das respostas injetadas: senha atual, e-mail, e-mail de novo, como quer ser chamado, e-mail e senha da conferência de
    ponta a ponta."""
    return executar(_passos, argv, entrada, saida, 'Cria o usuário do dono (issue #80).')


if __name__ == '__main__':
    sys.exit(main())
