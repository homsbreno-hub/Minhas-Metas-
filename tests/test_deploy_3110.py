"""Pacote e scripts de publicação da versão 3.11.0 (deploy/versao-3.11.0, #91 fatia A): gerar, instalar sobre a 3.10.1
publicada, conferir que nada muda em metas.sqlite3, em access.sqlite3 nem em owner-auth.json e reverter o código para o exato
da 3.10.1. No molde de test_deploy_3100.py, mais enxuto: a 3.11.0 não tem migração, arquivo novo nem script de console.

A hospedagem fictícia é a de test_deploy_3100.py (3.5.0 e os instaladores da 3.6.0 à 3.9.0, com os pacotes publicados), mais
o usuário 1 criado pelo criar_usuario_dono.py da 3.10.0 e o pacote 3.10.0 publicado (gerado aqui, com o mesmo sha256 do
registro) instalado pelo instalador dela e, por cima, o pacote 3.10.1 publicado (gerado aqui do commit registrado em
``deploy/versao-3.10.1/publicacao.json``, com o mesmo sha256) instalado pelo instalador da 3.10.1. Só dados fictícios, nada de
rede e nenhum acesso à hospedagem real. Os commits: ``METAS_COMMIT_3100`` e ``METAS_COMMIT_3101`` ou os dos registros.
"""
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
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.11.0'
arquivos, gerar_pacote, instalar, reverter = d370._load(HERE)
a3100, g3100, i3100 = d3100.arquivos, d3100.gerar_pacote, d3100.instalar
a3101, g3101, i3101 = d3101.arquivos, d3101.gerar_pacote, d3101.instalar

RECORD_3100 = 'deploy/versao-3.10.0/publicacao.json'
PUBLISHED_3100 = json.loads((REPO / RECORD_3100).read_text())
COMMIT_3100 = os.environ.get('METAS_COMMIT_3100') or PUBLISHED_3100['commit']
RECORD_3101, PUBLISHED_3101, COMMIT_3101 = d3101.RECORD_3101, d3101.PUBLISHED_3101, d3101.COMMIT_3101
package_3101 = d3101.package_3101
git, commit_all, code_tree = d370.git, d370.commit_all, d370.code_tree
EMAIL, SENHA, APELIDO = acesso_ficticio.EMAIL, acesso_ficticio.SENHA, acesso_ficticio.APELIDO


def package_3100():
    """O pacote 3.10.0 que o gerador da 3.10.0 produz do commit publicado: (nome, bytes, manifesto)."""
    return g3100.build(REPO, COMMIT_3100, PUBLISHED_3100['previous_commit'])


def show(commit, name):
    return subprocess.run(['git', '-C', str(REPO), 'show', f'{commit}:{name}'], check=True, capture_output=True).stdout


def make_repo_3101(folder):
    """Repositório temporário com um commit da 3.10.1 publicada (código e scripts lidos do commit dela)."""
    for name in list(a3101.FILES) + list(a3101.SCRIPT_SOURCES.values()):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(show(COMMIT_3101, name))
    git(folder, 'init', '-q')
    return folder, commit_all(folder, '3.10.1')


def add_3110(folder, sha3101, record=True):
    """Commit da 3.11.0 por cima: código da 3.11.0 (do commit publicado dela; da árvore antes da publicação), scripts da 3.11.0
    e o registro da 3.10.1."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(d370.version_bytes('3.11.0', name))
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.10.1', 'commit': sha3101, 'package_sha256': 'f' * 64}
        (folder / RECORD_3101).parent.mkdir(parents=True, exist_ok=True)
        (folder / RECORD_3101).write_text(json.dumps(content))
    return commit_all(folder, '3.11.0 ficticia')


def changed_since_3101():
    return sorted(n for n in arquivos.FILES if show(COMMIT_3101, n) != d370.version_bytes('3.11.0', n))


class ListTest(unittest.TestCase):
    def test_list_is_the_3101_list(self):
        self.assertEqual((arquivos.VERSION, arquivos.PREVIOUS), ('3.11.0', '3.10.1'))
        self.assertEqual((arquivos.NEW_FILES, arquivos.LEFT_BEHIND), ((), ()))
        self.assertEqual(arquivos.FILES, a3101.FILES)
        self.assertEqual((arquivos.FINANCIAL_TABLES, arquivos.SCHEMA_MARKS), (a3101.FINANCIAL_TABLES, a3101.SCHEMA_MARKS))
        self.assertEqual(arquivos.PREVIOUS_TABLES, a3100.PREVIOUS_TABLES)
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        self.assertEqual(set(arquivos.REVERT_SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertTrue((REPO / source).is_file(), source)

    def test_list_covers_every_module_and_file_the_app_loads(self):
        self.assertEqual({m + '.py' for m in d370.version_modules('3.11.0')}, set(arquivos.PYTHON_FILES))
        existing, served = d370.assert_static_of_version(self, '3.11.0', arquivos.STATIC_FILES)
        self.assertEqual(served, existing)  # nada entregue sem arquivo

    def test_approved_changes_declare_the_monthly_cut_and_inherit_every_entry_of_the_3101(self):
        mine = json.loads((HERE / 'mudancas_aprovadas.json').read_text())
        published = json.loads(show(COMMIT_3101, 'deploy/versao-3.10.1/mudancas_aprovadas.json'))
        self.assertEqual(mine['versao'], '3.11.0')
        self.assertEqual([(m['tipo'], m.get('objeto')) for m in mine['mudancas'] if not m.get('herdada')],
                         [('meta.mensal_projetos_desde', None)])
        self.assertEqual([m for m in mine['mudancas'] if m.get('herdada')],
                         [dict(m, herdada=m.get('herdada') or '3.10.1') for m in published['mudancas']])
        sys.path.insert(0, str(REPO / 'scripts'))
        try:
            import homologar
        finally:
            sys.path.remove(str(REPO / 'scripts'))
        self.assertEqual(len(homologar.load_changes([HERE / 'mudancas_aprovadas.json'], '3.11.0').entries), len(mine['mudancas']))


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha3101 = make_repo_3101(cls.shared / 'repo')
        cls.sha3110 = add_3110(cls.repo, cls.sha3101)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha3110, cls.sha3101)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_3101(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha3110, self.sha3101)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.11.0-{self.sha3110[:7]}.zip')
        with zipfile.ZipFile(__import__('io').BytesIO(self.data)) as package:
            names = set(package.namelist())
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        published = {n: item['sha256'] for n, item in package_3101()[2]['arquivos'].items()}
        self.assertEqual(self.manifest['base_publicada'], published)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['arquivos']), ('3.10.1', 45))
        self.assertEqual(self.manifest['alterados'], changed_since_3101())
        self.assertIn('calculations.py', self.manifest['alterados'])
        self.assertIn('static/presentation.js', self.manifest['alterados'])

    def test_the_published_packages_built_here_are_the_published_ones(self):
        for (name, data, _), record in ((package_3100(), PUBLISHED_3100), (package_3101(), PUBLISHED_3101)):
            self.assertEqual((name, arquivos.sha256(data)), (record['uploaded_name'], record['package_sha256']))

    def test_generator_refusals(self):
        repo, sha = make_repo_3101(self.shared / 'sem-registro')
        repo2, sha2 = make_repo_3101(self.shared / 'outro-registro')
        cases = [((repo, add_3110(repo, sha, record=None), sha), 'não tem deploy/versao-3.10.1/publicacao.json'),
                 ((repo2, add_3110(repo2, sha2, record={'version': '3.10.1', 'commit': '0' * 40}), sha2), 'registra o commit 000000000000'),
                 ((self.repo, self.sha3110, self.sha3110), 'são o mesmo commit')]
        for args, message in cases:
            with self.subTest(message=message), self.assertRaises(SystemExit) as stopped:
                gerar_pacote.build(*args)
            self.assertIn(message, str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-3101 é obrigatório


class InstallTest(unittest.TestCase):
    """3.10.1 publicada → 3.11.0 → reversão → 3.10.1 → 3.11.0 de novo, na hospedagem fictícia copiada para cada teste."""

    @classmethod
    def setUpClass(cls):
        d3100.InstallTest.setUpClass.__func__(cls)  # hospedagem 3.9.0 publicada com acesso fictício (pasta cls.shared)
        cls.archive_name, cls.archive_bytes, cls.manifest = _build_3110(cls.shared / 'repo-3110')
        module = acesso_console.carregar('criar_usuario_dono.py', REPO / 'deploy' / 'versao-3.10.0')
        code, output = acesso_console.rodar(module, cls.golden, acesso_console.respostas(apelido=APELIDO))
        assert code == 0, output
        name, data, _ = package_3100()
        (cls.shared / name).write_bytes(data)
        lines = []
        receipt = i3100.install(cls.shared / name, cls.golden, cls.shared / 'home' / 'Behoms' / 'backups', out=lines.append)
        assert receipt['status'] == 'instalado_aguardando_reload', lines
        name, data, _ = package_3101()
        (cls.shared / name).write_bytes(data)
        receipt = i3101.install(cls.shared / name, cls.golden, cls.shared / 'home' / 'Behoms' / 'backups', out=lines.append)
        assert receipt['status'] == 'instalado_aguardando_reload', lines
        shutil.rmtree(cls.golden / '__pycache__', ignore_errors=True)
        cls.code_3101 = code_tree(cls.golden)
        cls.extracted = cls.shared / 'home' / 'Behoms' / 'deploy-3.11.0'
        with zipfile.ZipFile(__import__('io').BytesIO(cls.archive_bytes)) as package:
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

    def test_hosting_is_the_published_3101(self):
        for name, item in package_3101()[2]['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)

    def test_rehearsal_3101_to_3110_and_back_and_again(self):
        totals = versao_350.open_with(self.root, self.root / 'data', d370.CONFIG)
        money, schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        access = acesso_console.esquema(self.access), acesso_console.conteudo(self.access, 'users'), acesso_console.conteudo(self.access, 'session_users')
        auth_sha = acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json')
        data_backups = instalar.data_backups(self.root / 'data')
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['migracao']),
                         ('instalado_aguardando_reload', True, True, None))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['arquivos_alterados']),
                         (45, [], changed_since_3101()))
        self.assertIn('e-mail e senha fictícios entraram', receipt['ensaio_entrada'])
        self.assertNotIn(EMAIL, done.stdout + done.stderr)
        self.assertNotIn(SENHA, done.stdout + done.stderr)
        backup_dir = Path(receipt['backup'])
        self.assertTrue((backup_dir / 'access.sqlite3').is_file())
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
        # Reversão: só o código, para o da 3.10.1 byte a byte; os bancos não mudam.
        hashes = arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup_dir / 'scripts' / 'reverter.py'), str(backup_dir)],
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['status'], result['esquema_igual_ao_de_antes'], result['removidos']), ('codigo_anterior_restaurado', True, []))
        self.assertEqual((arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())), hashes)
        self.assertEqual(code_tree(self.root), self.code_3101)
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        # Reinstalação.
        receipt = instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')

    def test_install_refuses_when_the_access_is_not_the_3101_one(self):
        with closing(sqlite3.connect(self.access)) as db, db:
            db.execute("UPDATE users SET password_hash=? WHERE id=1", ('cd' * 32,))
        code = code_tree(self.root)
        with self.assertRaises(instalar.InstallError) as stopped:
            instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertIn('O acesso não está como a 3.10.1 deixou', str(stopped.exception))
        self.assertEqual(code_tree(self.root), code)
        self.assertEqual(list(self.backups.glob('antes-3.11.0-*')) if self.backups.is_dir() else [], [])


def _build_3110(folder):
    repo, sha3101 = make_repo_3101(folder)
    return gerar_pacote.build(repo, add_3110(repo, sha3101), sha3101)


if __name__ == '__main__':
    unittest.main()
