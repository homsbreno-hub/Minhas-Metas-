"""Pacote e scripts de publicação da versão 3.13.1 (deploy/versao-3.13.1, #94 ajustes da landing pedidos pelo dono): gerar,
instalar sobre a 3.13.0 publicada, conferir que nada muda em metas.sqlite3, em access.sqlite3 nem em owner-auth.json e reverter
o código para o exato da 3.13.0. No molde de test_deploy_3130.py, sem arquivo novo (como test_deploy_3120.py): sem migração e
sem script de console.

A hospedagem fictícia é a de test_deploy_3100.py (3.5.0 e os instaladores da 3.6.0 à 3.9.0, com os pacotes publicados), mais
o usuário 1 criado pelo criar_usuario_dono.py da 3.10.0 e os pacotes publicados da 3.10.0, da 3.10.1, da 3.11.0, da 3.12.0 e
da 3.13.0 (gerados aqui dos commits registrados em ``deploy/versao-x/publicacao.json``, com o mesmo sha256), cada um instalado
pelo instalador dele. Só dados fictícios, nada de rede e nenhum acesso à hospedagem real. Os commits: ``METAS_COMMIT_3100``,
``METAS_COMMIT_3101``, ``METAS_COMMIT_3110``, ``METAS_COMMIT_3120`` e ``METAS_COMMIT_3130`` ou os dos registros.
"""
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import acesso_console
import acesso_ficticio
import test_deploy_370 as d370  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui
import test_deploy_3100 as d3100
import test_deploy_3101 as d3101
import test_deploy_3110 as d3110
import test_deploy_3120 as d3120
import test_deploy_3130 as d3130
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.13.1'
arquivos, gerar_pacote, instalar, reverter = d370._load(HERE)
a3100, i3100 = d3100.arquivos, d3100.instalar
a3101, i3101 = d3101.arquivos, d3101.instalar
a3110, i3110 = d3110.arquivos, d3110.instalar
a3120, i3120 = d3120.arquivos, d3120.instalar
a3130, g3130, i3130 = d3130.arquivos, d3130.gerar_pacote, d3130.instalar

PUBLISHED_3100, PUBLISHED_3101, PUBLISHED_3110 = d3120.PUBLISHED_3100, d3120.PUBLISHED_3101, d3120.PUBLISHED_3110
PUBLISHED_3120 = d3130.PUBLISHED_3120
package_3100, package_3101, package_3110, package_3120 = d3120.package_3100, d3120.package_3101, d3120.package_3110, d3130.package_3120
RECORD_3130 = 'deploy/versao-3.13.0/publicacao.json'
PUBLISHED_3130 = json.loads((REPO / RECORD_3130).read_text())
COMMIT_3130 = os.environ.get('METAS_COMMIT_3130') or PUBLISHED_3130['commit']
git, commit_all, code_tree = d370.git, d370.commit_all, d370.code_tree
show, visitor = d3130.show, d3130.visitor
EMAIL, SENHA = acesso_ficticio.EMAIL, acesso_ficticio.SENHA
# Os 3 arquivos da lista da 3.13.0 que a 3.13.1 muda (git diff ddd210e..HEAD, restrito à lista do pacote).
CHANGED = ['static/display-mode.css', 'static/landing.css', 'static/landing.html']


def package_3130():
    """O pacote 3.13.0 que o gerador da 3.13.0 produz do commit publicado: (nome, bytes, manifesto)."""
    return g3130.build(REPO, COMMIT_3130, PUBLISHED_3130['previous_commit'])


def make_repo_3130(folder):
    """Repositório temporário com um commit da 3.13.0 publicada (código e scripts lidos do commit dela)."""
    for name in list(a3130.FILES) + list(a3130.SCRIPT_SOURCES.values()):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(show(COMMIT_3130, name))
    git(folder, 'init', '-q')
    return folder, commit_all(folder, '3.13.0')


def add_3131(folder, sha3130, record=True, change=None):
    """Commit da 3.13.1 por cima: código da 3.13.1 (desta árvore enquanto não publicada; do commit publicado depois), scripts
    da 3.13.1 e o registro da 3.13.0."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(d370.version_bytes('3.13.1', name))
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.13.0', 'commit': sha3130, 'package_sha256': 'f' * 64}
        (folder / RECORD_3130).parent.mkdir(parents=True, exist_ok=True)
        (folder / RECORD_3130).write_text(json.dumps(content))
    if change:
        change(folder)
    return commit_all(folder, '3.13.1 ficticia')


def changed_since_3130():
    """Arquivos da lista da 3.13.1 diferentes do commit da 3.13.0 publicada."""
    return sorted(n for n in arquivos.FILES if show(COMMIT_3130, n) != d370.version_bytes('3.13.1', n))


class ListTest(unittest.TestCase):
    def test_list_is_exactly_the_3130_list(self):
        self.assertEqual((arquivos.VERSION, arquivos.PREVIOUS), ('3.13.1', '3.13.0'))
        self.assertEqual((arquivos.NEW_FILES, arquivos.LEFT_BEHIND), ((), ()))
        self.assertEqual(arquivos.PYTHON_FILES, a3130.PYTHON_FILES)
        self.assertEqual(arquivos.STATIC_FILES, a3130.STATIC_FILES)
        self.assertEqual(arquivos.FILES, a3130.FILES)
        self.assertEqual((len(arquivos.FILES), len(set(arquivos.FILES))), (46, 46))
        self.assertEqual(set(package_3130()[2]['arquivos']), set(a3130.FILES))
        self.assertEqual((arquivos.FINANCIAL_TABLES, arquivos.SCHEMA_MARKS), (a3130.FINANCIAL_TABLES, a3130.SCHEMA_MARKS))
        self.assertEqual(arquivos.PREVIOUS_TABLES, a3100.PREVIOUS_TABLES)
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        self.assertEqual(set(arquivos.REVERT_SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertTrue((REPO / source).is_file(), source)
            self.assertEqual(Path(source).name, name)

    def test_list_covers_every_module_and_file_the_app_loads(self):
        self.assertEqual({m + '.py' for m in d370.version_modules('3.13.1')}, set(arquivos.PYTHON_FILES))
        existing, served = d370.assert_static_of_version(self, '3.13.1', arquivos.STATIC_FILES)
        self.assertEqual(served, existing)  # nada entregue sem arquivo

    def test_code_changes_are_exactly_the_declared_ones(self):
        # A lista registrada no ROTEIRO e no CHANGELOG: só os 3 de tela, nenhum .py.
        self.assertEqual(changed_since_3130(), CHANGED)

    def test_the_3130_publication_record_is_the_real_one(self):
        self.assertEqual((PUBLISHED_3130['version'], PUBLISHED_3130['commit'][:7], PUBLISHED_3130['previous_commit'][:7]),
                         ('3.13.0', 'ddd210e', 'dca2de7'))
        self.assertEqual(PUBLISHED_3130['package_sha256'], '20943d8b0345d31679c6d895a9c1c73dbc01289671c0753d13b9bbb54c4a659c')
        self.assertEqual((PUBLISHED_3130['uploaded_name'], PUBLISHED_3130['files_new']), ('minhas-metas-3.13.0-ddd210e.zip', ['static/rei.webp']))

    def test_approved_changes_only_inherit_every_entry_of_the_3130(self):
        mine = json.loads((HERE / 'mudancas_aprovadas.json').read_text())
        published = json.loads(show(COMMIT_3130, 'deploy/versao-3.13.0/mudancas_aprovadas.json'))
        self.assertEqual(mine['versao'], '3.13.1')
        # Os ajustes da landing e o leão sem anel não mudam nada que o verificador compara: só herdadas. A 3.13.0 não trouxe
        # entrada própria, então nenhuma fica marcada 3.13.0; cada uma mantém a versão que a trouxe.
        self.assertEqual([m['id'] for m in mine['mudancas'] if not m.get('herdada')], [])
        self.assertEqual(mine['mudancas'], [dict(m, herdada=m.get('herdada') or '3.13.0') for m in published['mudancas']])
        self.assertEqual([m['herdada'] for m in mine['mudancas'] if m['tipo'] == 'meta.mensal_projetos_desde'], ['3.11.0'])
        self.assertNotIn('≈', mine['explicacao'])
        self.assertNotIn('~', mine['explicacao'])
        sys.path.insert(0, str(REPO / 'scripts'))
        try:
            import homologar
        finally:
            sys.path.remove(str(REPO / 'scripts'))
        self.assertEqual(len(homologar.load_changes([HERE / 'mudancas_aprovadas.json'], '3.13.1').entries), len(mine['mudancas']))


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha3130 = make_repo_3130(cls.shared / 'repo')
        cls.sha3131 = add_3131(cls.repo, cls.sha3130)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha3131, cls.sha3130)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_3130(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha3131, self.sha3130)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.13.1-{self.sha3131[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        published = {n: item['sha256'] for n, item in package_3130()[2]['arquivos'].items()}
        self.assertEqual(self.manifest['base_publicada'], published)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['arquivos']), ('3.13.0', 46))
        self.assertEqual((len(self.manifest['arquivos']), self.manifest['deixados_na_hospedagem']), (46, {}))
        # Só tela: nenhum cálculo, regra do chat nem servidor muda.
        self.assertEqual(self.manifest['alterados'], CHANGED)

    def test_the_published_packages_built_here_are_the_published_ones(self):
        for (name, data, _), record in ((package_3100(), PUBLISHED_3100), (package_3101(), PUBLISHED_3101),
                                        (package_3110(), PUBLISHED_3110), (package_3120(), PUBLISHED_3120),
                                        (package_3130(), PUBLISHED_3130)):
            self.assertEqual((name, arquivos.sha256(data)), (record['uploaded_name'], record['package_sha256']))

    def test_generator_refusals(self):
        repo, sha = make_repo_3130(self.shared / 'sem-registro')
        repo2, sha2 = make_repo_3130(self.shared / 'outro-registro')
        repo3, sha3 = make_repo_3130(self.shared / 'sem-mudanca')
        cases = [((repo, add_3131(repo, sha, record=None), sha), 'não tem deploy/versao-3.13.0/publicacao.json'),
                 ((repo2, add_3131(repo2, sha2, record={'version': '3.13.0', 'commit': '0' * 40}), sha2), 'registra o commit 000000000000'),
                 ((repo3, add_3131(repo3, sha3, change=lambda folder: [(folder / n).write_bytes(show(COMMIT_3130, n)) for n in CHANGED]), sha3),
                  'Nenhum arquivo do pacote muda'),
                 ((self.repo, self.sha3131, self.sha3131), 'são o mesmo commit')]
        for args, message in cases:
            with self.subTest(message=message), self.assertRaises(SystemExit) as stopped:
                gerar_pacote.build(*args)
            self.assertIn(message, str(stopped.exception))
        with patch.object(gerar_pacote, 'NEW_FILES', ('static/rei.webp',)), self.assertRaises(SystemExit) as stopped:
            gerar_pacote.build(self.repo, self.sha3131, self.sha3130)
        self.assertIn('já tem static/rei.webp', str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-3130 é obrigatório


class InstallTest(unittest.TestCase):
    """3.13.0 publicada → 3.13.1 → reversão → 3.13.0 → 3.13.1 de novo, na hospedagem fictícia copiada para cada teste."""

    @classmethod
    def setUpClass(cls):
        d3100.InstallTest.setUpClass.__func__(cls)  # hospedagem 3.9.0 publicada com acesso fictício (pasta cls.shared)
        cls.archive_name, cls.archive_bytes, cls.manifest = _build_3131(cls.shared / 'repo-3131')
        module = acesso_console.carregar('criar_usuario_dono.py', REPO / 'deploy' / 'versao-3.10.0')
        code, output = acesso_console.rodar(module, cls.golden, acesso_console.respostas(apelido=acesso_ficticio.APELIDO))
        assert code == 0, output
        lines = []
        for (name, data, _), installer in ((package_3100(), i3100), (package_3101(), i3101), (package_3110(), i3110),
                                           (package_3120(), i3120), (package_3130(), i3130)):
            (cls.shared / name).write_bytes(data)
            receipt = installer.install(cls.shared / name, cls.golden, cls.shared / 'home' / 'Behoms' / 'backups', out=lines.append)
            assert receipt['status'] == 'instalado_aguardando_reload', lines
        shutil.rmtree(cls.golden / '__pycache__', ignore_errors=True)
        cls.code_3130 = code_tree(cls.golden)
        cls.extracted = cls.shared / 'home' / 'Behoms' / 'deploy-3.13.1'
        with zipfile.ZipFile(io.BytesIO(cls.archive_bytes)) as package:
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
        self.database, self.access = self.root / 'data' / 'metas.sqlite3', self.root / 'data' / 'access.sqlite3'
        self.archive = self.tmp / self.archive_name
        self.archive.write_bytes(self.archive_bytes)
        self.lines = []

    def cli(self, script, *args):
        return subprocess.run([sys.executable, '-I', str(self.extracted / 'scripts' / script), *map(str, args)],
                              capture_output=True, text=True, timeout=900)

    def test_hosting_is_the_published_3130(self):
        for name, item in package_3130()[2]['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)

    def test_rehearsal_3130_to_3131_and_back_and_again(self):
        totals = versao_350.open_with(self.root, self.root / 'data', d370.CONFIG)
        money, schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        access = acesso_console.esquema(self.access), acesso_console.conteudo(self.access, 'users'), acesso_console.conteudo(self.access, 'session_users')
        auth_sha = acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json')
        data_backups = instalar.data_backups(self.root / 'data')
        before = visitor(self.root)
        self.assertEqual((before['/'][0], before['/rei.webp'][0]), (200, 200))
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['migracao']),
                         ('instalado_aguardando_reload', True, True, None))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['arquivos_alterados']),
                         (46, [], CHANGED))
        self.assertEqual(receipt['deixados_na_hospedagem'], [])
        self.assertIn('e-mail e senha fictícios entraram', receipt['ensaio_entrada'])
        self.assertNotIn(EMAIL, done.stdout + done.stderr)
        self.assertNotIn(SENHA, done.stdout + done.stderr)
        backup_dir = Path(receipt['backup'])
        self.assertTrue((backup_dir / 'access.sqlite3').is_file())
        for name in CHANGED:
            self.assertEqual((self.root / name).read_bytes(), d370.version_bytes('3.13.1', name), name)
        # Nada muda em nenhum banco nem em owner-auth.json; nenhum backup novo da abertura.
        self.assertEqual((arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)), (money, schema))
        self.assertEqual((acesso_console.esquema(self.access), acesso_console.conteudo(self.access, 'users'),
                          acesso_console.conteudo(self.access, 'session_users')), access)
        self.assertEqual(acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json'), auth_sha)
        self.assertEqual(instalar.data_backups(self.root / 'data'), data_backups)
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        self.assertIsNone(instalar.run_startup(sys.executable, self.root))
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', d370.CONFIG), totals)
        # O visitante recebe a página nova (o notebook com o entalhe) e o retrato; o leão grande continua fechado.
        seen = visitor(self.root)
        self.assertEqual((seen['/'][0], seen['/rei.webp'][:2]), (200, [200, 'image/webp']))
        self.assertNotEqual(seen['/lion-real.png'][0], 200)
        self.assertIn(b'laptop-notch', (self.root / 'static' / 'landing.html').read_bytes())
        # Reversão: só o código, para o da 3.13.0 byte a byte; nada é removido; os bancos não mudam.
        hashes = arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup_dir / 'scripts' / 'reverter.py'), str(backup_dir)],
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['status'], result['esquema_igual_ao_de_antes'], result['removidos'], result['restaurados']),
                         ('codigo_anterior_restaurado', True, [], 46))
        self.assertNotIn('continua na pasta', done.stdout)
        self.assertEqual((arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())), hashes)
        self.assertEqual(code_tree(self.root), self.code_3130)
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        self.assertEqual(visitor(self.root), before)
        # Reinstalação.
        receipt = instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertEqual((receipt['status'], receipt['arquivos_novos']), ('instalado_aguardando_reload', []))
        self.assertIn(b'laptop-notch', (self.root / 'static' / 'landing.html').read_bytes())

    def test_install_refuses_when_the_access_is_not_the_3130_one(self):
        with closing(sqlite3.connect(self.access)) as db, db:
            db.execute("UPDATE users SET password_hash=? WHERE id=1", ('cd' * 32,))
        code = code_tree(self.root)
        with self.assertRaises(instalar.InstallError) as stopped:
            instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertIn('O acesso não está como a 3.13.0 deixou', str(stopped.exception))
        self.assertEqual(code_tree(self.root), code)
        self.assertEqual(list(self.backups.glob('antes-3.13.1-*')) if self.backups.is_dir() else [], [])


def _build_3131(folder):
    repo, sha3130 = make_repo_3130(folder)
    return gerar_pacote.build(repo, add_3131(repo, sha3130), sha3130)


if __name__ == '__main__':
    unittest.main()
