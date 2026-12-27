"""Pacote e scripts de publicação da versão 3.9.0 (deploy/versao-3.9.0): gerar, instalar sobre a 3.8.0 publicada, conferir
que nada muda no banco, que os três arquivos da consulta pública deixados na hospedagem não são carregados nem servidos, e
reverter o código para o exato da 3.8.0.

A hospedagem fictícia imita /home/Behoms/metas numa pasta temporária: código da 3.5.0 publicada (tests/versao_350.py), base
criada por esse código e as 3.6.0, 3.7.0 e 3.8.0 publicadas instaladas por cima, cada uma pelo instalador dela e com o pacote
gerado pelo gerador dela a partir do commit registrado em ``deploy/versao-x/publicacao.json`` (o pacote 3.8.0 gerado aqui
tem o mesmo sha256 do publicado, conferido). A 3.9.0 é o código desta árvore. Só dados fictícios, nada de rede e nenhum
acesso à hospedagem real.

O commit da 3.8.0: ``METAS_COMMIT_380`` ou o registrado em ``deploy/versao-3.8.0/publicacao.json``. O CI busca o histórico
inteiro do Git (fetch-depth 0).
"""
import ast
import io
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import test_deploy_370 as d370  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui
import test_deploy_380 as d380
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.9.0'
arquivos, gerar_pacote, instalar, reverter = d370._load(HERE)
a380, g380, i380 = d380.arquivos, d380.gerar_pacote, d380.instalar
i370, i360, g360 = d370.instalar, d370.i360, d370.g360

CONFIG = d370.CONFIG
RECORD_380 = 'deploy/versao-3.8.0/publicacao.json'
PUBLISHED_380 = json.loads((REPO / RECORD_380).read_text())
COMMIT_380 = os.environ.get('METAS_COMMIT_380') or PUBLISHED_380['commit']
tree, code_tree, git, commit_all = d370.tree, d370.code_tree, d370.git, d370.commit_all
LEFT = ('public_server.py', 'static/public.css', 'static/public.js')
RECORD_390 = REPO / 'deploy' / 'versao-3.9.0' / 'publicacao.json'

# Sobe a aplicação como no Reload (importa wsgi.py) e pede, como visitante e como dono (sessão simulada), os três arquivos que
# ficam na hospedagem, por todos os caminhos plausíveis. Devolve o status de cada pedido, se o corpo trouxe o conteúdo de um
# deles e os módulos carregados com "public" no nome.
PROBE = r'''
import io, json, os, sys
from pathlib import Path
code = Path(sys.argv[1]).resolve()
os.chdir(str(code))
sys.path.insert(0, str(code))
import wsgi
app = wsgi.application
host = json.loads((code / "data" / "deployment.json").read_text())["origin"].split("//", 1)[1]
left = {name: (code / name).read_bytes() for name in ("public_server.py", "static/public.js", "static/public.css")}
def get(path, owner):
    app.auth.valid = lambda token, now=None: owner
    app.auth.ensure_device = lambda *args, **kwargs: None
    answer = {}
    body = b"".join(app({"PATH_INFO": path, "REQUEST_METHOD": "GET", "HTTP_HOST": host, "wsgi.url_scheme": "https",
                         "wsgi.input": io.BytesIO(b""), "REMOTE_ADDR": "127.0.0.1", "HTTP_COOKIE": ""},
                        lambda status, headers: answer.update(status=int(status.split()[0]))))
    return answer["status"], any(content and content in body for content in left.values())
out = {}
for path in ("/public.js", "/public.css", "/static/public.js", "/static/public.css", "/public_server.py", "/public", "/consulta"):
    for owner in (False, True):
        out[path + ("|dono" if owner else "|visitante")] = get(path, owner)
out["/app.js|dono"] = get("/app.js", True)
out["modulos"] = sorted(m for m in sys.modules if "public" in m)
print(json.dumps(out))
'''


def changed_since_380():
    """Lista exata que o gerador deve calcular desta árvore: o que mudou desde a 3.8.0 publicada (e, depois da publicação da
    3.9.0, também o que vier depois dela, que também difere da 3.8.0)."""
    return sorted(n for n in arquivos.FILES
                  if subprocess.run(['git', '-C', str(REPO), 'show', f'{COMMIT_380}:{n}'], capture_output=True).stdout != d370.tree_bytes(n))


def extract_380(target, names=None):
    """Grava em ``target`` os arquivos do commit da 3.8.0 publicada (por padrão, os do pacote 3.8.0)."""
    for name in list(names or a380.FILES):
        path = Path(target) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.run(['git', '-C', str(REPO), 'show', f'{COMMIT_380}:{name}'], check=True, capture_output=True).stdout)


def package_380():
    """O pacote 3.8.0 que o gerador da 3.8.0 produz do commit publicado: (nome, bytes, manifesto)."""
    return g380.build(REPO, COMMIT_380, PUBLISHED_380['previous_commit'])


def make_repo_380(folder):
    """Repositório temporário com um commit da 3.8.0 publicada (código e scripts lidos do commit dela). Devolve (repo, commit)."""
    extract_380(folder, list(a380.FILES) + list(a380.SCRIPT_SOURCES.values()))
    git(folder, 'init', '-q')
    return folder, commit_all(folder, '3.8.0')


def add_390(folder, sha380, record=True, change=None, keep_left=False):
    """Commit da 3.9.0 por cima: código da raiz, scripts da 3.9.0, o registro da 3.8.0 e os três da consulta pública apagados."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(d370.tree_bytes(name))
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if not keep_left:
        for name in LEFT:
            (folder / name).unlink(missing_ok=True)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.8.0', 'commit': sha380, 'package_sha256': 'f' * 64}
        (folder / RECORD_380).parent.mkdir(parents=True, exist_ok=True)
        (folder / RECORD_380).write_text(json.dumps(content))
    elif (folder / RECORD_380).exists():
        (folder / RECORD_380).unlink()
    if change:
        change(folder)
    return commit_all(folder, '3.9.0 ficticia')


def build_390(folder, change=None):
    """(nome, bytes, manifesto) do pacote 3.9.0 gerado de um repositório temporário 3.8.0 → 3.9.0."""
    repo, sha380 = make_repo_380(folder)
    sha390 = add_390(repo, sha380, change=change)
    return gerar_pacote.build(repo, sha390, sha380)


def probe(root):
    shutil.rmtree(root / '__pycache__', ignore_errors=True)
    done = subprocess.run([sys.executable, '-I', '-B', '-c', PROBE, str(root)], cwd=str(root), capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr.strip()[-1500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def app_modules():
    """Módulos desta árvore carregados a partir de wsgi.py (imports lidos do código, sem executar)."""
    local = {p.stem for p in REPO.glob('*.py')}
    needed, queue = set(), ['wsgi']
    while queue:
        module = queue.pop()
        if module in needed:
            continue
        needed.add(module)
        for node in ast.walk(ast.parse((REPO / (module + '.py')).read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
            queue.extend(n.split('.')[0] for n in names if n.split('.')[0] in local)
    return needed


class ListTest(unittest.TestCase):
    def test_list_is_the_380_list_without_the_public_consult(self):
        self.assertEqual(arquivos.LEFT_BEHIND, LEFT)
        self.assertEqual(set(arquivos.FILES), set(a380.FILES) - set(LEFT))
        self.assertEqual(set(arquivos.FILES) | set(arquivos.LEFT_BEHIND), set(a380.FILES))
        self.assertEqual(arquivos.NEW_FILES, ())
        self.assertEqual((len(arquivos.FILES), len(arquivos.PYTHON_FILES), len(arquivos.STATIC_FILES)), (44, 13, 31))
        self.assertEqual((arquivos.VERSION, arquivos.PREVIOUS), ('3.9.0', '3.8.0'))
        self.assertEqual(arquivos.FINANCIAL_TABLES, a380.FINANCIAL_TABLES)
        self.assertEqual(arquivos.PREVIOUS_TABLES, a380.PREVIOUS_TABLES)
        self.assertEqual(arquivos.SCHEMA_MARKS, a380.SCHEMA_MARKS)
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        self.assertEqual(set(arquivos.REVERT_SCRIPTS), set(arquivos.SCRIPTS))
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertTrue((REPO / source).is_file(), source)
            self.assertEqual(Path(source).name, name)
        for name in ('../wsgi.py', 'data/metas.sqlite3', 'config.json', 'tests/x.py', '.env', 'deploy/x.py', 'scripts/x.py', '/etc/x.py'):
            with self.subTest(name=name):
                self.assertFalse(arquivos.safe_path(name))

    def test_list_covers_every_module_and_file_the_app_loads(self):
        # Sem tolerância: a lista da 3.9.0 é exatamente o que o app carrega e serve nesta árvore.
        needed = app_modules()
        self.assertEqual({m + '.py' for m in needed}, set(arquivos.PYTHON_FILES))
        import cloud_app
        served = set(re.findall(r'"/[^"]+":\s*"([^"]+)"', re.search(r'allowed_files = \{[^}]+\}', (REPO / 'server.py').read_text())[0]))
        served |= {name for name, kind in cloud_app.PUBLIC_ASSETS.values()} | set(cloud_app.CLOUD_ASSETS.values())
        served |= {'landing.html', 'entrar.html', 'index.html'}
        existing = {str(p.relative_to(REPO / 'static')) for p in (REPO / 'static').rglob('*') if p.is_file()}
        self.assertEqual({'static/' + n for n in served}, set(arquivos.STATIC_FILES))  # nada listado sem arquivo
        self.assertEqual({'static/' + n for n in existing}, set(arquivos.STATIC_FILES))  # nada em static/ fora do pacote

    def test_left_behind_are_neither_imported_nor_served_nor_referenced(self):
        # Decisão 1 do ROTEIRO: deixados na hospedagem, os três ficam sem uso. Nenhum módulo da 3.9.0 os importa (nem por
        # importlib ou __import__), nenhuma lista de arquivos servidos os cita e nenhuma página ou script os referencia.
        for name in LEFT:
            self.assertFalse((REPO / name).exists(), name)
        self.assertNotIn('public_server', app_modules())
        for name in arquivos.FILES:
            if name.endswith(('.webp', '.png')):
                continue
            text = (REPO / name).read_text()
            with self.subTest(name=name):
                self.assertNotRegex(text, r'public_server|PublicHandler|ReadOnlyStore|public\.js|public\.css')
                if name.endswith('.py'):
                    self.assertNotRegex(text, r'importlib|__import__|exec\(')  # nenhum import dinâmico

    def test_approved_changes_inherit_every_entry_of_the_380(self):
        # A limpeza da #16 não traz mudança que o verificador compare: o arquivo da 3.9.0 repete todas as entradas da 3.8.0,
        # cada uma "herdada" com a versão que a trouxe (3.6.0 ou 3.7.0).
        mine = json.loads((HERE / 'mudancas_aprovadas.json').read_text())
        published = json.loads((REPO / 'deploy' / 'versao-3.8.0' / 'mudancas_aprovadas.json').read_text())
        self.assertEqual(mine['versao'], '3.9.0')
        self.assertEqual([m['id'] for m in mine['mudancas']], [m['id'] for m in published['mudancas']])
        for own, old in zip(mine['mudancas'], published['mudancas']):
            with self.subTest(id=own['id']):
                self.assertEqual(own, old)


class CheckTest(unittest.TestCase):
    """Conferências do instalador sobre uma base de verdade no esquema da 3.8.0 (criada pela 3.5.0, aberta pela 3.8.0)."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.code = cls.shared / 'codigo-380'
        extract_380(cls.code)
        versao_350.make_base(cls.code, cls.shared / 'data', CONFIG)
        versao_350.open_with(cls.code, cls.shared / 'data', CONFIG)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data = self.tmp / 'data'
        shutil.copytree(self.shared / 'data', self.data)
        self.database = self.data / 'metas.sqlite3'
        self.before = arquivos.financial_summary(self.database)
        self.schema = arquivos.schema_summary(self.database)
        self.known = instalar.data_backups(self.data)

    def check(self):
        return instalar.check_opening(self.data, self.known, self.before, self.schema, 'teste')['problemas']

    def test_base_of_the_380_is_accepted(self):
        self.assertEqual(arquivos.schema_370_problems(self.schema), [])
        self.assertEqual((self.schema['schema_clientes'], self.schema['schema_trabalhos']), ('1', '1'))
        self.assertEqual(self.check(), [])
        with sqlite3.connect(self.database) as db:
            db.execute('DROP TABLE client_agreements')
        self.assertIn('falta a tabela client_agreements (migração da 3.7.0)', arquivos.schema_370_problems(arquivos.schema_summary(self.database)))

    def test_any_change_in_the_schema_money_marks_or_a_backup_is_caught(self):
        cases = {
            'tabelas financeiras mudaram: ledger': "UPDATE ledger SET amount_cents=amount_cents+1 WHERE rowid=(SELECT MIN(rowid) FROM ledger)",
            'o esquema do banco mudou (objetos novos: extra)': 'CREATE TABLE extra(x)',
            'o esquema do banco mudou (objetos alterados: workplaces)': 'ALTER TABLE workplaces ADD COLUMN extra TEXT',
            'a marca schema_trabalhos mudou em meta': "UPDATE meta SET value='2' WHERE key='schema_trabalhos'",
        }
        for expected, statement in cases.items():
            with self.subTest(expected=expected):
                shutil.rmtree(self.data)
                shutil.copytree(self.shared / 'data', self.data)
                with sqlite3.connect(self.database) as db:
                    db.execute(statement)
                self.assertTrue(any(p.startswith(expected) for p in self.check()), self.check())

    def test_revert_uses_the_install_lock(self):
        root = self.tmp / 'metas'
        (root / 'data').mkdir(parents=True)
        (root / 'wsgi.py').write_text('# código fictício\n')
        shutil.copy2(self.database, root / 'data' / 'metas.sqlite3')
        backup = self.tmp / 'antes-3.9.0-teste'
        backup.mkdir()
        (backup / 'reversao.json').write_text(json.dumps({'versao': '3.9.0', 'raiz': str(root), 'arquivos': {}}))
        import fcntl
        handle = os.open(root, os.O_RDONLY)
        self.addCleanup(os.close, handle)
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before = tree(root)
        with self.assertRaisesRegex(reverter.RevertError, 'Uma instalação ou outra reversão está rodando'):
            reverter.revert(backup, out=lambda line: None)
        self.assertEqual(tree(root), before)


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha380 = make_repo_380(cls.shared / 'repo')
        cls.sha390 = add_390(cls.repo, cls.sha380)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha390, cls.sha380)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_380(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha390, self.sha380)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.9.0-{self.sha390[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
            payload = {n[len('payload/'):]: package.read(n) for n in names if n.startswith('payload/')}
            scripts = {n[len('scripts/'):]: package.read(n) for n in names if n.startswith('scripts/')}
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        self.assertFalse(set(LEFT) & set(payload))
        for name, content in payload.items():
            self.assertEqual(content, d370.tree_bytes(name), name)
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertEqual(scripts[name], (REPO / source).read_bytes())
        # A base publicada é exatamente o manifesto do pacote 3.8.0 que o gerador da 3.8.0 produz do commit publicado.
        published = {n: item['sha256'] for n, item in package_380()[2]['arquivos'].items()}
        self.assertEqual(self.manifest['base_publicada'], published)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['arquivos']), ('3.8.0', 47))
        self.assertEqual(self.manifest['deixados_na_hospedagem'], {n: published[n] for n in LEFT})
        changed = sorted(n for n in arquivos.FILES if arquivos.sha256(d370.tree_bytes(n)) != published.get(n))
        self.assertEqual(self.manifest['alterados'], changed)
        self.assertEqual(changed, changed_since_380())

    def test_the_380_package_built_here_is_the_published_one(self):
        name, data, _ = package_380()
        self.assertEqual((name, arquivos.sha256(data)), (PUBLISHED_380['uploaded_name'], PUBLISHED_380['package_sha256']))

    def test_generator_refusals(self):
        cases = []
        repo, sha380 = make_repo_380(self.shared / 'sem-registro')
        cases.append(((repo, add_390(repo, sha380, record=None), sha380), 'não tem deploy/versao-3.8.0/publicacao.json'))
        repo2, sha380b = make_repo_380(self.shared / 'outro-registro')
        cases.append(((repo2, add_390(repo2, sha380b, record={'version': '3.8.0', 'commit': '0' * 40}), sha380b), 'registra o commit 000000000000'))
        repo3, sha380c = make_repo_380(self.shared / 'outra-versao')
        cases.append(((repo3, add_390(repo3, sha380c, record={'version': '3.7.0', 'commit': sha380c}), sha380c), 'registra a versão 3.7.0'))
        cases.append(((self.repo, self.sha390, self.sha390), 'são o mesmo commit'))
        repo4, sha380d = make_repo_380(self.shared / 'sem-mudanca')
        cases.append(((repo4, add_390(repo4, sha380d, change=lambda folder: extract_380(folder, arquivos.FILES)), sha380d), 'Nenhum arquivo do pacote muda'))
        repo5, sha380e = make_repo_380(self.shared / 'ainda-com-a-consulta')
        cases.append(((repo5, add_390(repo5, sha380e, keep_left=True), sha380e), 'ainda tem public_server.py, static/public.css, static/public.js'))
        later_repo = self.shared / 'depois-da-390'
        shutil.copytree(self.repo, later_repo)
        with (later_repo / 'wsgi.py').open('a') as code:
            code.write('\n# depois da 3.9.0\n')
        later = commit_all(later_repo, 'depois da 3.9.0')
        cases.append(((later_repo, later, self.sha390), 'já tem deploy/versao-3.9.0/arquivos.py'))
        for args, message in cases:
            with self.subTest(message=message):
                with self.assertRaises(SystemExit) as stopped:
                    gerar_pacote.build(*args)
                self.assertIn(message, str(stopped.exception))
        # A lista da 3.9.0 tem de ser a da 3.8.0 menos exatamente os três da consulta pública.
        with patch.object(gerar_pacote, 'LEFT_BEHIND', ('public_server.py',)), self.assertRaises(SystemExit) as stopped:
            gerar_pacote.build(self.repo, self.sha390, self.sha380)
        self.assertIn('não é a da 3.8.0 menos public_server.py', str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-380 é obrigatório


class InstallTest(unittest.TestCase):
    """Ensaio 3.8.0 publicada → 3.9.0 → reversão → 3.9.0. A hospedagem é montada uma vez (3.5.0 + instaladores da 3.6.0, da
    3.7.0 e da 3.8.0, com os pacotes publicados) e copiada para cada teste."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.archive_name, cls.archive_bytes, cls.manifest = build_390(cls.shared / 'repo')
        golden = cls.shared / 'home' / 'Behoms' / 'metas'
        backups = cls.shared / 'home' / 'Behoms' / 'backups'
        d370.make_hosting_350(golden)
        for build, installer in ((lambda: g360.build(REPO, d370.commit_360(), versao_350.COMMIT_350), i360),
                                 (d380.package_370, i370), (package_380, i380)):
            name, data, _ = build()
            path = cls.shared / name
            path.write_bytes(data)
            lines = []
            receipt = installer.install(path, golden, backups, out=lines.append)
            assert receipt['status'] == 'instalado_aguardando_reload', lines
            shutil.rmtree(golden / '__pycache__', ignore_errors=True)
        cls.golden = golden
        cls.code_380 = code_tree(golden)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'home' / 'Behoms' / 'metas'
        shutil.copytree(self.golden, self.root)
        self.backups = self.tmp / 'home' / 'Behoms' / 'backups'
        self.database = self.root / 'data' / 'metas.sqlite3'
        self.archive = self.tmp / self.archive_name
        self.archive.write_bytes(self.archive_bytes)
        self.lines = []

    def install(self, archive=None, **extra):
        return instalar.install(archive or self.archive, self.root, self.backups, out=self.lines.append, **extra)

    def startup(self):
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        return instalar.run_startup(sys.executable, self.root)

    def staging(self):
        staging = self.tmp / 'home' / 'Behoms' / 'deploy-3.9.0'
        if not staging.exists():
            with zipfile.ZipFile(self.archive) as package:
                package.extractall(staging)
        return staging

    def cli(self, script, *args):
        return subprocess.run([sys.executable, '-I', str(self.staging() / 'scripts' / script), *map(str, args)],
                              capture_output=True, text=True, timeout=600)

    def die_at(self, point):
        return subprocess.run([sys.executable, '-I', '-c', d370.DIE_AT, str(self.staging() / 'scripts'), str(self.archive),
                               str(self.root), str(self.backups), point], capture_output=True, text=True, timeout=600)

    def attempts(self):
        return sorted(p.resolve() for p in self.backups.glob('antes-3.9.0-*'))

    def data_backups(self):
        return instalar.data_backups(self.root / 'data')

    def left_digests(self):
        return {name: arquivos.sha256((self.root / name).read_bytes()) if (self.root / name).is_file() else None for name in LEFT}

    def test_hosting_is_the_published_380(self):
        self.assertEqual(arquivos.schema_370_problems(arquivos.schema_summary(self.database)), [])
        for name, item in package_380()[2]['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertIsNone(self.startup())

    def test_rehearsal_380_to_390_and_back_and_again(self):
        totals_380 = versao_350.open_with(self.root, self.root / 'data', CONFIG)
        money, schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        content, backups_before = arquivos.content_summary(self.database), self.data_backups()
        left_380 = self.left_digests()
        self.assertEqual(left_380, self.manifest['deixados_na_hospedagem'])
        # Instalação pela linha de comando, a partir do pacote extraído, como no console.
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['integridade'], receipt['migracao']),
                         ('instalado_aguardando_reload', True, True, 'ok', None))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['arquivos_alterados']), (44, [], changed_since_380()))
        self.assertEqual(receipt['deixados_na_hospedagem'], sorted(LEFT))
        self.assertIn('deixados na pasta como estavam, sem uso pela 3.9.0', done.stdout)
        self.assertEqual((receipt['versao_anterior']['versao'], receipt['versao_anterior']['commit']), ('3.8.0', self.manifest['versao_anterior']['commit']))
        self.assertEqual(receipt['esquema']['antes'], receipt['esquema']['depois'])
        backup_dir = Path(receipt['backup'])
        self.assertFalse((backup_dir / 'conferencia').exists())
        self.assertFalse((backup_dir / instalar.INSTALL_MARKER).exists())
        self.assertTrue((backup_dir / instalar.SWAP_STARTED).is_file())
        self.assertEqual({oct(p.stat().st_mode & 0o777) for p in backup_dir.rglob('*') if p.is_file()}, {'0o600'})
        self.assertEqual(sorted(p.name for p in (backup_dir / 'scripts').iterdir()), sorted(arquivos.REVERT_SCRIPTS))
        self.assertIn(f'python3.13 "{backup_dir / "scripts" / "reverter.py"}" "{backup_dir}"', done.stdout)
        self.assertEqual(arquivos.content_summary(backup_dir / 'metas.sqlite3'), content)
        record = json.loads((backup_dir / 'reversao.json').read_text())
        self.assertEqual({n: item['sha256_antes'] for n, item in record['deixados_na_hospedagem'].items()}, left_380)
        with zipfile.ZipFile(backup_dir / 'codigo-anterior.zip') as kept:  # o backup do código tem os três, com o conteúdo da 3.8.0
            self.assertEqual({n: arquivos.sha256(kept.read(n)) for n in LEFT}, left_380)
        # Nada muda no banco; os três da consulta pública continuam na pasta, intactos; o resto é o pacote.
        self.assertEqual(arquivos.financial_summary(self.database), money)
        self.assertEqual(arquivos.schema_summary(self.database), schema)
        self.assertEqual(self.data_backups(), backups_before)
        self.assertEqual(self.left_digests(), left_380)
        for name, item in self.manifest['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertEqual(set(code_tree(self.root)) - set(self.code_380), set())  # nenhum arquivo novo na pasta
        self.assertIsNone(self.startup())  # /health da 3.9.0, como no Reload
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', CONFIG), totals_380)  # os mesmos totais
        # Decisão 1: com os três na pasta, a 3.9.0 não os importa nem os entrega, a visitante ou ao dono.
        seen = probe(self.root)
        self.assertEqual(seen.pop('modulos'), [])
        self.assertEqual(seen.pop('/app.js|dono'), [200, False])
        for request, (status, leaked) in seen.items():
            with self.subTest(request=request):
                self.assertFalse(leaked)
                self.assertEqual(status, 404 if request.endswith('|dono') else 303)
        # Prova da versão no ar (#16): "Salário a receber" e sem a barra #sticky-command.
        self.assertIn('Salário a receber', (self.root / 'static' / 'index.html').read_text())
        self.assertNotIn('sticky-command', (self.root / 'static' / 'index.html').read_text())
        # Reversão: só o código; o banco não muda nem um byte; o código volta a ser exatamente o da 3.8.0.
        db_bytes = arquivos.sha256(self.database.read_bytes())
        done = self.cli('reverter.py', backup_dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['status'], result['esquema_igual_ao_de_antes'], result['removidos'], result['restaurados'],
                          result['deixados_conferidos'], result['deixados_devolvidos']),
                         ('codigo_anterior_restaurado', True, [], 44, sorted(LEFT), []))
        self.assertIn('o esquema do banco continua igual ao de antes da instalação', done.stdout)
        self.assertEqual(arquivos.sha256(self.database.read_bytes()), db_bytes)
        self.assertEqual(code_tree(self.root), self.code_380)
        # A 3.8.0 de volta: sobe como no Reload, mostra os mesmos totais e grava.
        self.assertIsNone(self.startup())
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', CONFIG), totals_380)
        self.assertEqual(d370.run_code(d370.WORK_370, self.root, self.root / 'data'), {'servico_na_consulta': True})
        money_after_380 = arquivos.financial_summary(self.database)
        # De novo a 3.9.0, sobre o que a 3.8.0 gravou depois da reversão.
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual']), ('instalado_aguardando_reload', True, True))
        self.assertEqual(arquivos.financial_summary(self.database), money_after_380)
        self.assertEqual(arquivos.schema_summary(self.database), schema)
        self.assertEqual(len(self.attempts()), 2)

    def test_revert_puts_back_a_left_behind_file_deleted_after_the_install(self):
        backup = Path(self.install()['backup'])
        (self.root / 'static' / 'public.js').unlink()  # alguém "limpou" a pasta depois da instalação
        result = reverter.revert(backup, out=self.lines.append)
        self.assertEqual((result['deixados_devolvidos'], result['alterados_depois_da_instalacao']), (['static/public.js'], []))
        self.assertEqual(code_tree(self.root), self.code_380)

    def test_revert_stops_when_a_left_behind_file_changed_and_forcing_puts_it_back(self):
        backup = Path(self.install()['backup'])
        (self.root / 'public_server.py').write_text('# mudado à mão\n')
        changed = tree(self.root)
        with self.assertRaisesRegex(reverter.RevertError, 'mudaram depois da instalação.*public_server.py'):
            reverter.revert(backup, out=self.lines.append)
        self.assertEqual(tree(self.root), changed)
        result = reverter.revert(backup, force=True, out=self.lines.append)
        self.assertEqual(result['deixados_devolvidos'], ['public_server.py'])
        self.assertEqual(code_tree(self.root), self.code_380)

    def test_install_stops_when_a_left_behind_file_is_not_the_380(self):
        (self.root / 'static' / 'public.css').write_text('/* mudado à mão */\n')
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não é o do pacote 3.8.0.*static/public.css'):
            self.install()
        self.assertEqual(tree(self.root), before)
        (self.root / 'static' / 'public.css').unlink()
        with self.assertRaisesRegex(instalar.InstallError, 'não é o do pacote 3.8.0.*static/public.css'):
            self.install()
        self.assertEqual(self.attempts(), [])

    def test_revert_does_not_need_the_package_folder(self):
        receipt = self.install()
        backup = Path(receipt['backup'])
        with zipfile.ZipFile(self.archive) as package:
            for name in arquivos.REVERT_SCRIPTS:
                self.assertEqual((backup / 'scripts' / name).read_bytes(), package.read('scripts/' + name), name)
        self.assertFalse((self.tmp / 'home' / 'Behoms' / 'deploy-3.9.0').exists())
        db_bytes = arquivos.sha256(self.database.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup / 'scripts' / 'reverter.py'), str(backup)], capture_output=True,
                              text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(json.loads(done.stdout.splitlines()[0])['esquema_igual_ao_de_antes'])
        self.assertEqual(code_tree(self.root), self.code_380)
        self.assertEqual(arquivos.sha256(self.database.read_bytes()), db_bytes)

    def test_opening_that_touches_the_base_is_refused_in_the_rehearsal(self):
        touch = ('\nimport sqlite3 as _s, pathlib as _p\n_d = _p.Path(__file__).resolve().parent / "data"\n'
                 '_c = _s.connect(str(_d / "metas.sqlite3"))\n_c.executescript({!r})\n_c.commit()\n_c.close()\n{}\n')
        cases = {
            'o esquema do banco mudou (objetos novos: extra_390)': touch.format('CREATE TABLE IF NOT EXISTS extra_390(x);', ''),
            'tabelas financeiras mudaram: ledger': touch.format('UPDATE ledger SET amount_cents=amount_cents+1 WHERE rowid=(SELECT MIN(rowid) FROM ledger);', ''),
            'a abertura da base fez backup': touch.format('SELECT 1;', '(_d / "backups").mkdir(exist_ok=True); (_d / "backups" / "antes-390-x.sqlite3").write_bytes(b"")'),
        }
        before = tree(self.root)
        for index, (expected, code) in enumerate(cases.items()):
            with self.subTest(expected=expected):
                def change(folder, code=code):
                    with (folder / 'wsgi.py').open('a') as source:
                        source.write(code)
                name, data, _ = build_390(self.tmp / f'repo-{index}', change)
                archive = self.tmp / f'{index}-{name}'
                archive.write_bytes(data)
                with self.assertRaises(instalar.InstallError) as stopped:
                    self.install(archive)
                self.assertIn('No ensaio, a abertura da base pela versão nova não passou nas conferências', str(stopped.exception))
                self.assertIn(expected, str(stopped.exception))
                self.assertEqual(tree(self.root), before)
                self.assertEqual(self.attempts(), [])

    def test_install_killed_before_the_swap_is_discarded_and_after_is_kept(self):
        before = tree(self.root)
        done = self.die_at('ensaio')
        self.assertEqual(done.returncode, -signal.SIGKILL, done.stderr)
        [dead] = self.attempts()
        self.assertTrue((dead / 'metas.sqlite3').is_file())
        self.assertEqual(tree(self.root), before)
        done = self.die_at('troca')
        self.assertEqual(done.returncode, -signal.SIGKILL, done.stderr)
        [swapped] = self.attempts()
        self.assertNotEqual(swapped, dead)
        self.assertTrue((swapped / instalar.SWAP_STARTED).is_file() and (swapped / instalar.INSTALL_MARKER).is_file())
        with self.assertRaises(instalar.InstallError) as stopped:
            self.install()
        self.assertIn(f'python3.13 "{swapped / "scripts" / "reverter.py"}" "{swapped}"', str(stopped.exception))
        done = subprocess.run([sys.executable, '-I', str(swapped / 'scripts' / 'reverter.py'), str(swapped)], capture_output=True,
                              text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(code_tree(self.root), self.code_380)
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        self.assertEqual(self.attempts(), sorted([swapped, Path(receipt['backup'])]))

    def test_failure_on_the_real_base_puts_back_the_380(self):
        real = instalar.run_startup

        def fails_on_the_real_base(python, code):
            result = real(python, code)
            return 'falha simulada na base real' if Path(code).resolve() == self.root.resolve() else result

        db_before = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        with patch.object(instalar, 'run_startup', fails_on_the_real_base):
            with self.assertRaises(instalar.InstallError) as stopped:
                self.install()
        self.assertIn('O código anterior foi restaurado e conferido arquivo a arquivo.', str(stopped.exception))
        self.assertEqual(code_tree(self.root), self.code_380)
        self.assertEqual((arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)), db_before)
        self.assertIsNone(self.startup())
        self.assertEqual(self.install()['status'], 'instalado_aguardando_reload')

    def test_stops_without_changes(self):
        import fcntl
        before = tree(self.root)
        handle = os.open(self.root, os.O_RDONLY)
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with self.assertRaisesRegex(instalar.InstallError, 'Outra instalação ou reversão está rodando'):
                self.install()
        finally:
            os.close(handle)
        damaged = self.tmp / 'danificado.zip'
        damaged.write_bytes(self.archive_bytes[:-200])
        with zipfile.ZipFile(self.archive) as package:
            entries = {name: package.read(name) for name in package.namelist()}
        extra = self.tmp / 'extra.zip'
        with zipfile.ZipFile(extra, 'w') as output:
            for name, data in {**entries, 'scripts/outro.py': b'print(1)\n'}.items():
                output.writestr(name, data)
        # Manifesto que deixaria na hospedagem outra lista que não a da consulta pública.
        manifest = json.loads(entries['manifest.json'])
        manifest['deixados_na_hospedagem'] = {'public_server.py': manifest['deixados_na_hospedagem']['public_server.py']}
        other = self.tmp / 'outra-lista.zip'
        with zipfile.ZipFile(other, 'w') as output:
            for name, data in {**entries, 'manifest.json': json.dumps(manifest).encode()}.items():
                output.writestr(name, data)
        for archive, message in ((damaged, 'Não consegui ler o pacote'), (extra, 'arquivos inesperados ou faltando'),
                                 (other, 'Não consegui ler o pacote')):
            with self.subTest(archive=archive.name):
                with self.assertRaisesRegex(instalar.InstallError, message):
                    self.install(archive)
        self.assertEqual(tree(self.root), before)
        original = (self.root / 'static' / 'display-mode.js').read_bytes()
        (self.root / 'static' / 'display-mode.js').write_text('// mudado à mão\n')
        changed = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não é o do pacote 3.8.0.*static/display-mode.js'):
            self.install()
        self.assertEqual(tree(self.root), changed)
        (self.root / 'static' / 'display-mode.js').write_bytes(original)
        with sqlite3.connect(self.database) as db:
            db.execute("DELETE FROM meta WHERE key='schema_trabalhos'")
        changed = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não está no esquema da 3.8.0.*schema_trabalhos'):
            self.install()
        self.assertEqual(tree(self.root), changed)
        self.assertEqual(list(self.backups.glob('antes-3.9.0-*')), [])

    def test_installing_twice_changes_nothing(self):
        self.install()
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'já está instalada'):
            self.install()
        self.assertEqual(tree(self.root), before)


if __name__ == '__main__':
    unittest.main()
