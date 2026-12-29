"""Pacote e scripts de publicação da versão 3.10.0 (deploy/versao-3.10.0, issue #80): gerar, criar o usuário do dono pelo
script do pacote extraído, instalar sobre a 3.9.0 publicada (com a TRAVA do acesso, o backup do access, os vínculos e a
conferência depois da troca), conferir que nada muda em metas.sqlite3 nem em owner-auth.json e reverter o código para o exato
da 3.9.0 (access_users.py removido), com a 3.9.0 entrando de novo só com a senha.

A hospedagem fictícia imita /home/Behoms/metas numa pasta temporária: código da 3.5.0 publicada, base criada por esse código e
as 3.6.0, 3.7.0, 3.8.0 e 3.9.0 publicadas instaladas por cima, cada uma pelo instalador dela e com o pacote gerado do commit
registrado em ``deploy/versao-x/publicacao.json`` (o pacote 3.9.0 gerado aqui tem o mesmo sha256 do publicado, conferido).
Depois, owner-auth.json passa a ter uma senha fictícia conhecida e o access.sqlite3 (criado pela 3.9.0) ganha sessões e
aparelhos fictícios. A 3.10.0 é o código desta árvore. Só dados fictícios (pessoa@exemplo.invalid), nada de rede e nenhum
acesso à hospedagem real.

Cobre os itens 4 (instalador e pacote), 5 (a ordem do ensaio: script, instalar, reverter, publicada entrando com a senha,
reinstalação) e 6 (a sequência 3.9.0, 3.10.0, 3.9.0 sobre o mesmo acesso, sem perda) da lista de testes do desenho da #80.
O commit da 3.9.0: ``METAS_COMMIT_390`` ou o registrado em ``deploy/versao-3.9.0/publicacao.json``.
"""
from pendentes_pacote import NOVOS_313
import hashlib
import io
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import acesso_console
import acesso_ficticio
import test_deploy_370 as d370  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui
import test_deploy_380 as d380
import test_deploy_390 as d390
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.10.0'
arquivos, gerar_pacote, instalar, reverter = d370._load(HERE)
a390, g390, i390 = d390.arquivos, d390.gerar_pacote, d390.instalar
i380, i370, i360, g360 = d380.instalar, d370.instalar, d370.i360, d370.g360

RECORD_390 = 'deploy/versao-3.9.0/publicacao.json'
PUBLISHED_390 = json.loads((REPO / RECORD_390).read_text())
COMMIT_390 = os.environ.get('METAS_COMMIT_390') or PUBLISHED_390['commit']
tree, code_tree, git, commit_all = d370.tree, d370.code_tree, d370.git, d370.commit_all
EMAIL, SENHA, APELIDO = acesso_ficticio.EMAIL, acesso_ficticio.SENHA, acesso_ficticio.APELIDO
FUTURE = 4.0e9
SAME_MASK = 'pesoa@exemplo.invalid'  # outro e-mail com a máscara de EMAIL (p***@exemplo.invalid)
SESSION_390, DEVICE_390 = 'sessao-ficticia-aberta-pela-390', 'aparelho-ficticio-gravado-pela-390'

# Sobe a versão em ``code`` como no Reload e faz, como a tela da versão, a entrada (com access_users.py, {email, password};
# sem ele, só {password}) e /api/state com a sessão dada. Os dados fictícios chegam pela entrada padrão.
PROBE = r'''
import io, json, sys
from pathlib import Path
code = Path(sys.argv[1]).resolve()
given = json.loads(sys.stdin.read())
sys.path.insert(0, str(code))
import wsgi, cloud_app
app = wsgi.application
origin = json.loads((code / "data" / "deployment.json").read_text())["origin"]
def ask(method, path, body=None, cookie=None):
    raw = json.dumps(body).encode() if body is not None else b""
    environ = {"PATH_INFO": path, "REQUEST_METHOD": method, "HTTP_HOST": origin.split("//", 1)[1], "wsgi.url_scheme": "https",
               "QUERY_STRING": "", "wsgi.input": io.BytesIO(raw), "REMOTE_ADDR": "127.0.0.1"}
    if body is not None:
        environ.update(CONTENT_TYPE="application/json", CONTENT_LENGTH=str(len(raw)), HTTP_ORIGIN=origin, HTTP_X_META_REQUEST="1")
    if cookie:
        environ["HTTP_COOKIE"] = cloud_app.SESSION_COOKIE + "=" + cookie
    answer = {}
    out = b"".join(app(environ, lambda status, headers: answer.update(status=int(status.split()[0]), headers=headers)))
    return answer["status"], out, answer["headers"]
body = {"email": given["email"], "password": given["senha"]} if (code / "access_users.py").is_file() else {"password": given["senha"]}
status, out, headers = ask("POST", "/entrar", body)
token = next((value.split(";", 1)[0].split("=", 1)[1] for name, value in headers if name.lower() == "set-cookie"
              and value.startswith(cloud_app.SESSION_COOKIE + "=")), None)
result = {"entrar": status, "token": token or None}
result["so_senha"] = ask("POST", "/entrar", {"password": given["senha"]})[0]
result["estado"] = ask("GET", "/api/state", cookie=given.get("sessao"))[0] if given.get("sessao") else None
print(json.dumps(result))
'''


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def probe(root, session=None, email=EMAIL, password=SENHA):
    shutil.rmtree(root / '__pycache__', ignore_errors=True)
    done = subprocess.run([sys.executable, '-I', '-B', '-c', PROBE, str(root)], cwd=str(root), capture_output=True, text=True, timeout=300,
                          input=json.dumps({'email': email, 'senha': password, 'sessao': session}))
    if done.returncode:
        raise AssertionError(done.stderr.strip()[-1500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def package_390():
    """O pacote 3.9.0 que o gerador da 3.9.0 produz do commit publicado: (nome, bytes, manifesto)."""
    return g390.build(REPO, COMMIT_390, PUBLISHED_390['previous_commit'])


def extract_390(target, names):
    for name in names:
        path = Path(target) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.run(['git', '-C', str(REPO), 'show', f'{COMMIT_390}:{name}'], check=True, capture_output=True).stdout)


def make_repo_390(folder):
    """Repositório temporário com um commit da 3.9.0 publicada (código e scripts lidos do commit dela). Devolve (repo, commit)."""
    extract_390(folder, list(a390.FILES) + list(a390.SCRIPT_SOURCES.values()))
    git(folder, 'init', '-q')
    return folder, commit_all(folder, '3.9.0')


def add_3100(folder, sha390, record=True, change=None):
    """Commit da 3.10.0 por cima: código desta árvore (com access_users.py), scripts da 3.10.0 e o registro da 3.9.0."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes((REPO / name).read_bytes())
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.9.0', 'commit': sha390, 'package_sha256': 'f' * 64}
        (folder / RECORD_390).parent.mkdir(parents=True, exist_ok=True)
        (folder / RECORD_390).write_text(json.dumps(content))
    if change:
        change(folder)
    return commit_all(folder, '3.10.0 ficticia')


def build_3100(folder, change=None):
    repo, sha390 = make_repo_390(folder)
    return gerar_pacote.build(repo, add_3100(repo, sha390, change=change), sha390)


def changed_since_390():
    return sorted(n for n in arquivos.FILES
                  if subprocess.run(['git', '-C', str(REPO), 'show', f'{COMMIT_390}:{n}'], capture_output=True).stdout != (REPO / n).read_bytes())


def access_rows(path, table):
    return dict(acesso_console.linhas(path, f'SELECT digest,expires FROM {table}'))


class ListTest(unittest.TestCase):
    def test_list_is_the_390_list_plus_access_users(self):
        self.assertEqual((arquivos.VERSION, arquivos.PREVIOUS), ('3.10.0', '3.9.0'))
        self.assertEqual(arquivos.NEW_FILES, ('access_users.py',))
        self.assertEqual(arquivos.LEFT_BEHIND, ())
        self.assertEqual(set(arquivos.FILES), set(a390.FILES) | {'access_users.py'})
        self.assertEqual((len(arquivos.FILES), len(arquivos.PYTHON_FILES), len(arquivos.STATIC_FILES)), (45, 14, 31))
        self.assertEqual(arquivos.FINANCIAL_TABLES, a390.FINANCIAL_TABLES)
        self.assertEqual(arquivos.PREVIOUS_TABLES, a390.PREVIOUS_TABLES)
        self.assertEqual(arquivos.SCHEMA_MARKS, a390.SCHEMA_MARKS)
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py', 'criar_usuario_dono.py',
                                                 'corrigir_email_dono.py', 'restaurar_acesso.py'})
        self.assertEqual(set(arquivos.REVERT_SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertTrue((REPO / source).is_file(), source)
            self.assertEqual(Path(source).name, name)

    def test_left_behind_checked_against_the_published_390_package(self):
        # LEFT_BEHIND conferido contra o pacote 3.9.0 publicado: tudo o que ele levava continua na lista da 3.10.0.
        published = set(package_390()[2]['arquivos'])
        self.assertEqual(published - set(arquivos.FILES), set(arquivos.LEFT_BEHIND))
        self.assertEqual(set(arquivos.FILES) - published, set(arquivos.NEW_FILES))

    def test_list_covers_every_module_and_file_the_app_loads(self):
        needed = d370.version_modules('3.10.0')
        self.assertEqual({m + '.py' for m in needed}, set(arquivos.PYTHON_FILES))
        existing = {'static/' + str(p.relative_to(REPO / 'static')) for p in (REPO / 'static').rglob('*') if p.is_file()} - {'static/' + n for n in NOVOS_313}
        self.assertEqual(existing, set(arquivos.STATIC_FILES))

    def test_approved_changes_declare_the_access_and_inherit_every_entry_of_the_390(self):
        mine = json.loads((HERE / 'mudancas_aprovadas.json').read_text())
        published = json.loads((REPO / 'deploy' / 'versao-3.9.0' / 'mudancas_aprovadas.json').read_text())
        self.assertEqual(mine['versao'], '3.10.0')
        own = [m for m in mine['mudancas'] if not m.get('herdada')]
        self.assertEqual({(m['tipo'], m.get('objeto')) for m in own},
                         {('acesso.tabela_nova', 'users'), ('acesso.tabela_nova', 'session_users'), ('acesso.tabela_nova', 'device_users'),
                          ('acesso.indice_novo', 'session_users_user'), ('acesso.entrada_com_email', None)})
        self.assertEqual([m for m in mine['mudancas'] if m.get('herdada')], published['mudancas'])
        sys.path.insert(0, str(REPO / 'scripts'))
        try:
            import homologar
        finally:
            sys.path.remove(str(REPO / 'scripts'))
        self.assertEqual(len(homologar.load_changes([HERE / 'mudancas_aprovadas.json'], '3.10.0').entries), len(mine['mudancas']))

    def test_access_problems_accept_only_the_declared_additions(self):
        old = {name: ['table', name, 'CREATE TABLE ' + name + '(x)'] for name in arquivos.ACCESS_OLD_TABLES}
        new = dict(old, **{name: ['table', name, 'CREATE TABLE ' + name + '(y)'] for name in arquivos.ACCESS_NEW_TABLES},
                   session_users_user=['index', 'session_users', 'CREATE INDEX session_users_user ON session_users(user_id)'])
        self.assertEqual(arquivos.access_problems(new, new), [])
        self.assertEqual(arquivos.access_problems(old, new), [])
        self.assertIn('faltam no acesso: device_users, session_users, session_users_user, users', arquivos.access_problems(old, old))
        self.assertIn('objetos não declarados no acesso: extra', arquivos.access_problems(new, dict(new, extra=['table', 'extra', ''])))
        self.assertIn('objetos alterados no acesso: sessions',
                      arquivos.access_problems(new, dict(new, sessions=['table', 'sessions', 'CREATE TABLE sessions(x,user_id)'])))
        self.assertIn('objetos removidos do acesso: attempts', arquivos.access_problems(new, {k: v for k, v in new.items() if k != 'attempts'}))
        self.assertEqual(arquivos.mask('pessoa@exemplo.invalid'), 'p***@exemplo.invalid')


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha390 = make_repo_390(cls.shared / 'repo')
        cls.sha3100 = add_3100(cls.repo, cls.sha390)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha3100, cls.sha390)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_390(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha3100, self.sha390)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.10.0-{self.sha3100[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
            payload = {n[len('payload/'):]: package.read(n) for n in names if n.startswith('payload/')}
            scripts = {n[len('scripts/'):]: package.read(n) for n in names if n.startswith('scripts/')}
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        self.assertIn('access_users.py', payload)
        for name, content in payload.items():
            self.assertEqual(content, (REPO / name).read_bytes(), name)
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertEqual(scripts[name], (REPO / source).read_bytes())
        published = {n: item['sha256'] for n, item in package_390()[2]['arquivos'].items()}
        self.assertEqual(self.manifest['base_publicada'], published)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['arquivos']), ('3.9.0', 44))
        self.assertEqual(self.manifest['deixados_na_hospedagem'], {})
        self.assertEqual(self.manifest['alterados'], sorted(n for n in arquivos.FILES if arquivos.sha256((REPO / n).read_bytes()) != published.get(n)))
        self.assertEqual(self.manifest['alterados'], changed_since_390())
        self.assertIn('access_users.py', self.manifest['alterados'])

    def test_the_390_package_built_here_is_the_published_one(self):
        name, data, _ = package_390()
        self.assertEqual((name, arquivos.sha256(data)), (PUBLISHED_390['uploaded_name'], PUBLISHED_390['package_sha256']))

    def test_generator_refusals(self):
        cases = []
        repo, sha390 = make_repo_390(self.shared / 'sem-registro')
        cases.append(((repo, add_3100(repo, sha390, record=None), sha390), 'não tem deploy/versao-3.9.0/publicacao.json'))
        repo2, sha390b = make_repo_390(self.shared / 'outro-registro')
        cases.append(((repo2, add_3100(repo2, sha390b, record={'version': '3.9.0', 'commit': '0' * 40}), sha390b), 'registra o commit 000000000000'))
        cases.append(((self.repo, self.sha3100, self.sha3100), 'são o mesmo commit'))
        # Um "3.9.0" que já tem access_users.py não é a 3.9.0 publicada.
        repo3 = self.shared / 'com-access-users'
        extract_390(repo3, list(a390.FILES) + list(a390.SCRIPT_SOURCES.values()))
        shutil.copy2(REPO / 'access_users.py', repo3 / 'access_users.py')
        git(repo3, 'init', '-q')
        sha390c = commit_all(repo3, '3.9.0 com access_users')
        cases.append(((repo3, add_3100(repo3, sha390c), sha390c), 'já tem access_users.py'))
        # Sem access_users.py no commit da 3.10.0.
        repo4, sha390d = make_repo_390(self.shared / 'sem-access-users')
        cases.append(((repo4, add_3100(repo4, sha390d, change=lambda folder: (folder / 'access_users.py').unlink()), sha390d),
                      'não tem access_users.py'))
        for args, message in cases:
            with self.subTest(message=message):
                with self.assertRaises(SystemExit) as stopped:
                    gerar_pacote.build(*args)
                self.assertIn(message, str(stopped.exception))
        with patch.object(gerar_pacote, 'NEW_FILES', ()), self.assertRaises(SystemExit) as stopped:
            gerar_pacote.build(self.repo, self.sha3100, self.sha390)
        self.assertIn('não é a da 3.9.0 mais nada e menos nada', str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-390 é obrigatório


class InstallTest(unittest.TestCase):
    """Ensaio 3.9.0 publicada → script do dono → 3.10.0 → reversão → 3.9.0 → script de novo → 3.10.0. A hospedagem é montada
    uma vez (3.5.0 + instaladores da 3.6.0 à 3.9.0, com os pacotes publicados) e copiada para cada teste."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.archive_name, cls.archive_bytes, cls.manifest = build_3100(cls.shared / 'repo')
        golden = cls.shared / 'home' / 'Behoms' / 'metas'
        backups = cls.shared / 'home' / 'Behoms' / 'backups'
        d370.make_hosting_350(golden)
        for build, installer in ((lambda: g360.build(REPO, d370.commit_360(), versao_350.COMMIT_350), i360),
                                 (d380.package_370, i370), (d390.package_380, i380), (package_390, i390)):
            name, data, _ = build()
            path = cls.shared / name
            path.write_bytes(data)
            lines = []
            receipt = installer.install(path, golden, backups, out=lines.append)
            assert receipt['status'] == 'instalado_aguardando_reload', lines
            shutil.rmtree(golden / '__pycache__', ignore_errors=True)
        # Senha fictícia conhecida (o PBKDF2 real) e o acesso como a 3.9.0 o deixa, com uma sessão e um aparelho vigentes e
        # uma sessão vencida, gravados "pela 3.9.0".
        (golden / 'data' / 'owner-auth.json').write_text(json.dumps(acesso_ficticio.credenciais(SENHA)))
        with closing(sqlite3.connect(golden / 'data' / 'access.sqlite3')) as db, db:
            db.execute('INSERT INTO sessions(digest,expires) VALUES(?,?)', (digest(SESSION_390), FUTURE))
            db.execute('INSERT INTO sessions(digest,expires) VALUES(?,?)', (digest('sessao-vencida'), 1.0))
            db.execute('INSERT INTO devices(digest,expires,session) VALUES(?,?,?)', (digest(DEVICE_390), FUTURE, digest(SESSION_390)))
        cls.golden = golden
        cls.code_390 = code_tree(golden)
        cls.extracted = cls.shared / 'home' / 'Behoms' / 'deploy-3.10.0'
        (cls.shared / cls.archive_name).write_bytes(cls.archive_bytes)
        with zipfile.ZipFile(cls.shared / cls.archive_name) as package:
            package.extractall(cls.extracted)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'home' / 'Behoms' / 'metas'
        shutil.copytree(self.golden, self.root, symlinks=True)
        self.backups = self.tmp / 'home' / 'Behoms' / 'backups'
        self.database = self.root / 'data' / 'metas.sqlite3'
        self.access = self.root / 'data' / 'access.sqlite3'
        self.archive = self.tmp / self.archive_name
        self.archive.write_bytes(self.archive_bytes)
        self.lines = []

    def owner(self, **answers):
        """criar_usuario_dono.py do PACOTE EXTRAÍDO (scripts/), com as respostas injetadas, como o dono faria no console."""
        module = acesso_console.carregar('criar_usuario_dono.py', self.extracted / 'scripts')
        code, output = acesso_console.rodar(module, self.root, acesso_console.respostas(apelido=APELIDO, **answers))
        return code, output

    def ready(self):
        code, output = self.owner()
        self.assertEqual(code, 0, output)
        self.assertIn('Conferência de ponta a ponta: ok', output)

    def install(self, archive=None, **extra):
        return instalar.install(archive or self.archive, self.root, self.backups, out=self.lines.append, **extra)

    def cli(self, script, *args):
        return subprocess.run([sys.executable, '-I', str(self.extracted / 'scripts' / script), *map(str, args)],
                              capture_output=True, text=True, timeout=600)

    def startup(self):
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        return instalar.run_startup(sys.executable, self.root)

    def attempts(self):
        return sorted(p.resolve() for p in self.backups.glob('antes-3.10.0-*'))

    def add_session(self, token, linked=False):
        with closing(sqlite3.connect(self.access)) as db, db:
            db.execute('INSERT INTO sessions(digest,expires) VALUES(?,?)', (digest(token), time.time() + 3600))
            if linked:
                db.execute('INSERT INTO session_users(session_digest,user_id) VALUES(?,1)', (digest(token),))

    def links(self, table='session_users', column='session_digest'):
        return {row[0] for row in acesso_console.linhas(self.access, f'SELECT {column} FROM {table}')}

    def test_hosting_is_the_published_390(self):
        self.assertEqual(arquivos.schema_370_problems(arquivos.schema_summary(self.database)), [])
        for name, item in package_390()[2]['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertFalse((self.root / 'access_users.py').exists())
        self.assertEqual(acesso_console.tabelas(self.access), set(arquivos.ACCESS_OLD_TABLES))
        self.assertIsNone(self.startup())
        self.assertEqual(probe(self.root)['entrar'], 200)  # a 3.9.0 entra só com a senha

    def test_rehearsal_390_to_3100_and_back_and_again(self):
        totals_390 = versao_350.open_with(self.root, self.root / 'data', d370.CONFIG)
        money, schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        auth_sha = acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json')
        # (b) o dono roda o script do pacote extraído com a 3.9.0 no ar.
        self.ready()
        user_backups = acesso_console.backups(self.root / 'data', arquivos.USER_BACKUP_PREFIX)
        self.assertEqual(len(user_backups), 1)
        # Entre o script e o instalador, a 3.9.0 abre outra sessão (sem vínculo): o instalador a liga.
        self.add_session('sessao-entre-o-script-e-o-instalador')
        before_access = arquivos.content_summary(self.access)
        data_backups = instalar.data_backups(self.root / 'data')
        # (c) instalação pela linha de comando, a partir do pacote extraído.
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['integridade'], receipt['migracao']),
                         ('instalado_aguardando_reload', True, True, 'ok', None))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['arquivos_alterados']),
                         (45, ['access_users.py'], changed_since_390()))
        self.assertEqual(receipt['deixados_na_hospedagem'], [])
        self.assertEqual(receipt['acesso']['vinculos_ligados'], {'sessoes': 1, 'aparelhos': 0})
        self.assertEqual(receipt['acesso']['backup_usuarios'], user_backups[0].name)
        self.assertTrue(receipt['acesso']['recibo_do_script'].startswith('recibo-usuarios-'))
        self.assertIn('e-mail e senha fictícios entraram', receipt['ensaio_entrada'])
        self.assertNotIn(EMAIL, done.stdout + done.stderr)
        self.assertNotIn(SENHA, done.stdout + done.stderr)
        backup_dir = Path(receipt['backup'])
        self.assertIn(f'python3.13 "{backup_dir / "scripts" / "reverter.py"}" "{backup_dir}"', done.stdout)
        self.assertFalse((backup_dir / 'conferencia').exists())
        self.assertFalse((backup_dir / instalar.INSTALL_MARKER).exists())
        self.assertEqual({oct(p.stat().st_mode & 0o777) for p in backup_dir.rglob('*') if p.is_file()}, {'0o600'})
        self.assertEqual({oct(p.stat().st_mode & 0o777) for p in [backup_dir, *backup_dir.rglob('*')] if p.is_dir()}, {'0o700'})
        # O backup do acesso: o access de antes dos vínculos, íntegro e com 600.
        self.assertEqual(arquivos.content_summary(backup_dir / 'access.sqlite3'), before_access)
        # data/backups: os do script continuam (nenhum código apaga backup), com 700 e 600; nenhum arquivo novo da abertura.
        self.assertEqual(instalar.data_backups(self.root / 'data'), data_backups)
        folder = self.root / 'data' / 'backups'
        self.assertEqual(oct(folder.stat().st_mode & 0o777), '0o700')
        self.assertEqual({oct(p.stat().st_mode & 0o777) for p in folder.iterdir()}, {'0o600'})
        # Banco financeiro, esquema e owner-auth.json iguais; acesso só com os acréscimos e os vínculos.
        self.assertEqual(arquivos.financial_summary(self.database), money)
        self.assertEqual(arquivos.schema_summary(self.database), schema)
        self.assertEqual(acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json'), auth_sha)
        self.assertEqual(acesso_console.tabelas(self.access), set(arquivos.ACCESS_OLD_TABLES) | set(arquivos.ACCESS_NEW_TABLES))
        self.assertIn(digest('sessao-entre-o-script-e-o-instalador'), self.links())
        for name, item in self.manifest['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        # Entre o instalador e o Reload, a 3.9.0 ainda atende e abre outra sessão, sem vínculo: no código novo, vale como do
        # usuário 1 (fallback) e ganha o vínculo.
        self.add_session('sessao-entre-o-instalador-e-o-reload')
        self.assertIsNone(self.startup())
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', d370.CONFIG), totals_390)
        seen = probe(self.root, session='sessao-entre-o-instalador-e-o-reload')
        self.assertEqual((seen['entrar'], seen['so_senha'], seen['estado']), (200, 400, 200))
        self.assertIn(digest('sessao-entre-o-instalador-e-o-reload'), self.links())
        self.assertEqual(probe(self.root, session=SESSION_390)['estado'], 200)  # a sessão aberta pela 3.9.0 antes do script
        token_3100 = seen['token']
        # Reversão: só o código; access_users.py sai; os bancos não mudam; o código é o da 3.9.0 byte a byte.
        db_bytes, access_bytes = arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())
        done = self.cli('reverter.py', backup_dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['status'], result['esquema_igual_ao_de_antes'], result['removidos'], result['restaurados']),
                         ('codigo_anterior_restaurado', True, ['access_users.py'], 44))
        self.assertEqual((arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())), (db_bytes, access_bytes))
        self.assertEqual(code_tree(self.root), self.code_390)
        # A 3.9.0 de volta: sobe, entra só com a senha (ignora as tabelas novas) e a sessão aberta pela 3.10.0 continua.
        self.assertIsNone(self.startup())
        seen = probe(self.root, session=token_3100)
        self.assertEqual((seen['entrar'], seen['estado']), (200, 200))
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', d370.CONFIG), totals_390)
        token_390 = seen['token']
        # Reinstalação: o script de novo (idempotente: users não muda) e o instalador.
        code, output = self.owner()
        self.assertEqual(code, 0, output)
        self.assertIn('nada mudou em users', output)
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        self.assertEqual(len(self.attempts()), 2)
        self.assertEqual(probe(self.root, session=token_390)['estado'], 200)  # a sessão aberta pela 3.9.0 na volta

    def test_install_refuses_without_the_owner_user_ready(self):
        def no_script():
            pass

        def other_hash():
            self.ready()
            with closing(sqlite3.connect(self.access)) as db, db:
                db.execute("UPDATE users SET password_hash=? WHERE id=1", ('cd' * 32,))

        def two_users():
            self.ready()
            credentials = json.loads((self.root / 'data' / 'owner-auth.json').read_text())
            acesso_ficticio.criar_usuario(self.root / 'data', credentials, email='pessoa.dois@exemplo.invalid', user_id=2)

        def no_user_backup():
            self.ready()
            for path in acesso_console.backups(self.root / 'data', arquivos.USER_BACKUP_PREFIX):
                path.rename(path.with_name('guardado-' + path.name))

        def tampered_user_backup():
            self.ready()
            for path in acesso_console.backups(self.root / 'data', arquivos.USER_BACKUP_PREFIX):
                with path.open('ab') as copy:
                    copy.write(b'\0')

        def failed_end_to_end():
            self.ready()
            time.sleep(0.01)
            code, output = self.owner(final_email='pessoa.errada@exemplo.invalid')  # a execução mais nova reprova
            self.assertEqual(code, 1, output)

        def receipt_of_other_root():
            self.ready()
            for path in acesso_console.backups(self.root / 'data', 'recibo-usuarios-'):
                content = json.loads(path.read_text())
                path.chmod(0o600)
                path.write_text(json.dumps(dict(content, raiz='/home/Behoms/outra')))

        def interrupted_correction():
            # O dono corrige o e-mail para outro com a mesma máscara (p***@exemplo.invalid) e o console cai (Ctrl+C) depois
            # do COMMIT, antes da conferência de ponta a ponta: o recibo ok antigo (do e-mail de antes) não vale mais.
            self.ready()
            time.sleep(0.01)
            module = acesso_console.carregar('corrigir_email_dono.py', self.extracted / 'scripts')

            def answers():
                yield SENHA
                yield SAME_MASK
                yield SAME_MASK
                raise KeyboardInterrupt
            code, output = acesso_console.rodar(module, self.root, answers())
            self.assertEqual(code, 1, output)
            self.assertEqual(acesso_console.linhas(self.access, 'SELECT email FROM users'), [(SAME_MASK,)])

        def same_mask_other_email():
            self.ready()
            with closing(sqlite3.connect(self.access)) as db, db:
                db.execute('UPDATE users SET email=? WHERE id=1', (SAME_MASK,))

        def receipt_without_fingerprint():
            # Recibo gravado pelos scripts de antes da impressão do e-mail.
            self.ready()
            for path in acesso_console.backups(self.root / 'data', 'recibo-usuarios-'):
                content = json.loads(path.read_text())
                content.pop('email_impressao')
                path.write_text(json.dumps(content))

        self.assertEqual(arquivos.mask(SAME_MASK), arquivos.mask(EMAIL))
        for name, prepare, expected in (
                ('sem script', no_script, 'o acesso não tem as tabelas da 3.10.0'),
                ('correção interrompida antes da ponta a ponta', interrupted_correction, 'o recibo mais recente está pendente'),
                ('e-mail trocado com a mesma máscara', same_mask_other_email,
                 'a impressão do e-mail do recibo mais recente não é a do e-mail do usuário 1 gravado'),
                ('recibo sem a impressão do e-mail', receipt_without_fingerprint, 'não tem a impressão do e-mail'),
                ('hash diferente', other_hash, 'a senha do usuário 1 não é a de owner-auth.json'),
                ('dois usuários', two_users, 'users tem 2 linha(s)'),
                ('sem antes-usuarios', no_user_backup, 'falta o backup antes-usuarios-*.sqlite3 íntegro'),
                ('antes-usuarios adulterado', tampered_user_backup, 'falta o backup antes-usuarios-*.sqlite3 íntegro'),
                ('ponta a ponta reprovada', failed_end_to_end, 'não tem a conferência de ponta a ponta ok'),
                ('recibo de outra pasta', receipt_of_other_root, 'de outra pasta da aplicação')):
            with self.subTest(caso=name):
                shutil.rmtree(self.root)
                shutil.rmtree(self.backups, ignore_errors=True)  # um caso que instalou por engano não contamina os seguintes
                shutil.copytree(self.golden, self.root, symlinks=True)
                prepare()
                before = tree(self.root)
                with self.assertRaises(instalar.InstallError) as stopped:
                    self.install()
                message = str(stopped.exception)
                self.assertIn(expected, message)
                self.assertIn('scripts/criar_usuario_dono.py', message)
                self.assertIn('Nada foi alterado', message)
                self.assertEqual(tree(self.root), before)
                self.assertEqual(self.attempts(), [])

    def test_post_swap_check_tolerates_the_traffic_of_the_390(self):
        # Entre a troca dos arquivos e a conferência final, a 3.9.0 continua atendendo: login (sessão nova sem vínculo), saída
        # (sessão apagada), renovação de aparelho e tentativa errada. Nada disso reprova: só esquema, users e vínculos contam.
        self.ready()
        self.add_session('sessao-que-sai', linked=True)
        real = instalar.run_startup
        root = self.root.resolve()

        def with_traffic(python, code):
            if Path(code).resolve() == root:
                with closing(sqlite3.connect(self.access)) as db, db:
                    db.execute('INSERT INTO sessions(digest,expires) VALUES(?,?)', (digest('sessao-da-390-depois-da-troca'), time.time() + 3600))
                    db.execute('DELETE FROM sessions WHERE digest=?', (digest('sessao-que-sai'),))
                    db.execute('UPDATE devices SET expires=expires+1')
                    db.execute("INSERT OR REPLACE INTO attempts(bucket,count,expires) VALUES('endereco-ficticio',1,?)", (time.time() + 900,))
            return real(python, code)

        with patch.object(instalar, 'run_startup', with_traffic):
            receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')

    def test_post_swap_check_catches_a_real_access_problem_and_puts_back_the_390(self):
        self.ready()
        real = instalar.run_startup
        root = self.root.resolve()
        for name, statement, expected in (
                ('tabela não declarada', 'CREATE TABLE extra_acesso(x)', 'objetos não declarados no acesso: extra_acesso'),
                ('usuário mudou', "UPDATE users SET preferred_name='Outro nome' WHERE id=1", 'o usuário 1 mudou'),
                ('vínculo de outro usuário', "INSERT INTO session_users(session_digest,user_id) VALUES('x',2)",
                 'há vínculo de sessão ou aparelho com outro usuário')):
            with self.subTest(caso=name):
                def broken(python, code, statement=statement):
                    if Path(code).resolve() == root:
                        with closing(sqlite3.connect(self.access)) as db, db:
                            db.execute(statement)
                    return real(python, code)

                with patch.object(instalar, 'run_startup', broken), self.assertRaises(instalar.InstallError) as stopped:
                    self.install()
                self.assertIn('No acesso real, a conferência depois da troca não passou', str(stopped.exception))
                self.assertIn(expected, str(stopped.exception))
                self.assertIn('O código anterior foi restaurado e conferido arquivo a arquivo.', str(stopped.exception))
                self.assertEqual(code_tree(self.root), self.code_390)
                # A pasta da tentativa fica (passou da troca), com o backup do acesso: nenhum código apaga backup.
                self.assertTrue((self.attempts()[-1] / instalar.ACCESS_BACKUP).is_file())
                shutil.rmtree(self.root)
                shutil.rmtree(self.backups)
                shutil.copytree(self.golden, self.root, symlinks=True)
                self.ready()

    def test_trial_uses_only_a_fictitious_access_and_leaves_nothing_on_failure(self):
        self.ready()
        before, access_sha = tree(self.root), arquivos.sha256(self.access.read_bytes())
        seen = {}
        real_login = instalar.trial_login

        def failing(python, code, given):
            # O ensaio entra com o acesso fictício da cópia: nada do acesso real nem do owner-auth.json real chegou lá.
            data = Path(code) / 'data'
            seen['email'] = given['email']
            seen['same_auth'] = (data / 'owner-auth.json').read_bytes() == (self.root / 'data' / 'owner-auth.json').read_bytes()
            seen['real_sessions'] = digest(SESSION_390) in access_rows(data / 'access.sqlite3', 'sessions')
            seen['first'] = real_login(python, code, given)[0]
            return ['falha simulada'], {}

        with patch.object(instalar, 'trial_login', failing), self.assertRaises(instalar.InstallError) as stopped:
            self.install()
        self.assertIn('No ensaio, a abertura da base pela versão nova não passou nas conferências: falha simulada', str(stopped.exception))
        self.assertEqual(seen, {'email': 'pessoa@exemplo.invalid', 'same_auth': False, 'real_sessions': False, 'first': []})
        self.assertEqual(self.attempts(), [])  # a pasta da tentativa saiu, com as cópias
        self.assertEqual(tree(self.root), before)
        self.assertEqual(arquivos.sha256(self.access.read_bytes()), access_sha)
        self.assertFalse(any(p.name.endswith('.sqlite3') for p in self.backups.rglob('*')) if self.backups.exists() else False)

    def test_trial_refuses_a_version_whose_login_breaks(self):
        # A versão nova que aceita a senha errada (mutação em access_users.py) reprova no ensaio, antes da troca.
        self.ready()

        def change(folder):
            path = folder / 'access_users.py'
            path.write_text(path.read_text().replace('    return bool(target) and matches', '    return True'))

        name, data, _ = build_3100(self.tmp / 'repo-mutado', change)
        archive = self.tmp / ('mutado-' + name)
        archive.write_bytes(data)
        before = tree(self.root)
        with self.assertRaises(instalar.InstallError) as stopped:
            self.install(archive)
        self.assertIn('entrou com a senha errada ou com um e-mail inexistente', str(stopped.exception))
        self.assertEqual(tree(self.root), before)
        self.assertEqual(self.attempts(), [])

    def test_install_killed_before_the_final_check_is_resumed(self):
        # O console fecha depois da troca dos arquivos, antes da conferência final: a próxima execução refaz a do metas.sqlite3 e
        # a do acesso, pelo marcador.
        self.ready()
        script = d370.DIE_AT.replace('elif point == "depois-do-ensaio":', '''elif point == "conferencia-final":
    real_check = instalar.check_opening
    def check(data, known, before, schema, where):
        if where == "base real":
            die()
        return real_check(data, known, before, schema, where)
    instalar.check_opening = check
elif point == "depois-do-ensaio":''')
        done = subprocess.run([sys.executable, '-I', '-c', script, str(HERE), str(self.archive), str(self.root), str(self.backups),
                               'conferencia-final'], capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, -signal.SIGKILL, done.stderr)
        [swapped] = self.attempts()
        self.assertTrue((swapped / instalar.INSTALL_MARKER).is_file())
        self.assertNotIn(SENHA, (swapped / instalar.INSTALL_MARKER).read_text())
        self.assertNotIn(EMAIL, (swapped / instalar.INSTALL_MARKER).read_text())
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['conferencia_final_retomada']), ('instalado_aguardando_reload', True))
        self.assertFalse((swapped / instalar.INSTALL_MARKER).exists())

    def test_revert_does_not_need_the_package_folder_and_keeps_both_databases(self):
        self.ready()
        backup = Path(self.install()['backup'])
        with zipfile.ZipFile(self.archive) as package:
            for name in arquivos.REVERT_SCRIPTS:
                self.assertEqual((backup / 'scripts' / name).read_bytes(), package.read('scripts/' + name), name)
        hashes = arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup / 'scripts' / 'reverter.py'), str(backup)], capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout.splitlines()[0])['removidos'], ['access_users.py'])
        self.assertEqual(code_tree(self.root), self.code_390)
        self.assertEqual((arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())), hashes)

    def test_restore_accepts_the_installer_access_backup(self):
        # As mensagens do instalador e o ROTEIRO mandam usar <backup>/access.sqlite3 com restaurar_acesso.py: o sha256 dele
        # está no SHA256SUMS da pasta do backup, e a restauração o aceita com a 3.9.0 no ar (depois de reverter.py).
        self.ready()
        backup = Path(self.install()['backup'])
        saved = backup / instalar.ACCESS_BACKUP
        saved_sha = arquivos.sha256(saved.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup / 'scripts' / 'reverter.py'), str(backup)], capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(code_tree(self.root), self.code_390)  # a 3.9.0 no ar, como o desenho manda
        module = acesso_console.carregar('restaurar_acesso.py', self.extracted / 'scripts')
        code, output = acesso_console.rodar(module, self.root, iter(['RESTAURAR']), str(saved))
        self.assertEqual(code, 0, output)
        self.assertIn('Restaurado e conferido', output)
        self.assertEqual((backup / 'SHA256SUMS').read_text(), saved_sha + '  access.sqlite3\n')
        self.assertEqual(oct((backup / 'SHA256SUMS').stat().st_mode & 0o777), '0o600')
        self.assertEqual(acesso_console.esquema(self.access), acesso_console.esquema(saved))
        self.assertIsNone(self.startup())
        self.assertEqual(probe(self.root)['entrar'], 200)  # a 3.9.0 continua entrando com a senha

    def test_old_backup_folders_become_private(self):
        self.ready()
        old = self.backups / 'antes-3.9.0-ficticio'
        old.mkdir(parents=True)
        (old / 'recibo.json').write_text('{}')
        old.chmod(0o755)
        (old / 'recibo.json').chmod(0o644)
        (self.root / 'data' / 'backups').chmod(0o755)
        receipt = self.install()
        self.assertGreaterEqual(receipt['permissoes_de_backup_corrigidas'], 3)
        self.assertEqual((oct(old.stat().st_mode & 0o777), oct((old / 'recibo.json').stat().st_mode & 0o777)), ('0o700', '0o600'))
        self.assertEqual(oct((self.root / 'data' / 'backups').stat().st_mode & 0o777), '0o700')
        self.assertTrue((old / 'recibo.json').is_file())  # nada é apagado


if __name__ == '__main__':
    unittest.main()
