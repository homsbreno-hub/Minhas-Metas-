"""Pacote e scripts de publicação da versão 3.10.1 (deploy/versao-3.10.1, issue #89): só troca de arquivos de tela sobre a
3.10.0 publicada, sem migração e sem gravar no acesso. O usuário do dono já existe: o instalador só confere o acesso.

A hospedagem fictícia é a de tests/test_deploy_3100.py (3.5.0 + instaladores da 3.6.0 à 3.9.0) com o usuário 1 fictício
criado pelo criar_usuario_dono.py do pacote 3.10.0 e a 3.10.0 publicada instalada por cima, pelo instalador dela e com o
pacote gerado do commit registrado em ``deploy/versao-3.10.0/publicacao.json`` (mesmo sha256 do publicado, conferido). A
3.10.1 é o código do commit publicado (``METAS_COMMIT_3101`` ou o registrado em ``deploy/versao-3.10.1/publicacao.json``),
não o desta árvore, que já é a 3.11.0. Só dados fictícios, nada de rede e nenhum acesso à hospedagem real.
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

import acesso_console
import test_deploy_370 as d370  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui
import test_deploy_3100 as d3100
from pendentes_pacote import NOVOS_313

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.10.1'
arquivos, gerar_pacote, instalar, reverter = d370._load(HERE)
a3100, g3100, i3100 = d3100.arquivos, d3100.gerar_pacote, d3100.instalar

RECORD_3100 = 'deploy/versao-3.10.0/publicacao.json'
PUBLISHED_3100 = json.loads((REPO / RECORD_3100).read_text())
COMMIT_3100 = os.environ.get('METAS_COMMIT_3100') or PUBLISHED_3100['commit']
git, commit_all, code_tree = d370.git, d370.commit_all, d370.code_tree
EMAIL, SENHA = d3100.EMAIL, d3100.SENHA
RECORD_3101 = 'deploy/versao-3.10.1/publicacao.json'
PUBLISHED_3101 = json.loads((REPO / RECORD_3101).read_text())
COMMIT_3101 = os.environ.get('METAS_COMMIT_3101') or PUBLISHED_3101['commit']


def show(commit, name):
    return subprocess.run(['git', '-C', str(REPO), 'show', f'{commit}:{name}'], check=True, capture_output=True).stdout


def package_3100():
    """O pacote 3.10.0 que o gerador da 3.10.0 produz do commit publicado: (nome, bytes, manifesto)."""
    return g3100.build(REPO, COMMIT_3100, PUBLISHED_3100['previous_commit'])


def changed_since_3100():
    return sorted(n for n in arquivos.FILES if show(COMMIT_3100, n) != show(COMMIT_3101, n))


def package_3101():
    """O pacote 3.10.1 que o gerador da 3.10.1 produz do commit publicado: (nome, bytes, manifesto)."""
    return gerar_pacote.build(REPO, COMMIT_3101, PUBLISHED_3101['previous_commit'])


def make_repos(folder, record=True):
    """Repositório temporário com o commit da 3.10.0 publicada e, por cima, o da 3.10.1 (código e scripts do commit publicado
    da 3.10.1 e o registro da 3.10.0). Devolve (repo, commit 3.10.0, commit 3.10.1)."""
    for name in list(a3100.FILES) + list(a3100.SCRIPT_SOURCES.values()):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(show(COMMIT_3100, name))
    git(folder, 'init', '-q')
    sha3100 = commit_all(folder, '3.10.0')
    for name in list(arquivos.FILES) + list(arquivos.SCRIPT_SOURCES.values()):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(show(COMMIT_3101, name))
    if record:
        content = record if isinstance(record, dict) else {'version': '3.10.0', 'commit': sha3100, 'package_sha256': 'f' * 64}
        (folder / RECORD_3100).write_text(json.dumps(content))
    return folder, sha3100, commit_all(folder, '3.10.1 ficticia')


class ListTest(unittest.TestCase):
    def test_list_is_exactly_the_3100_list(self):
        self.assertEqual((arquivos.VERSION, arquivos.PREVIOUS), ('3.10.1', '3.10.0'))
        self.assertEqual((arquivos.NEW_FILES, arquivos.LEFT_BEHIND), ((), ()))
        self.assertEqual(arquivos.FILES, a3100.FILES)
        self.assertEqual((arquivos.FINANCIAL_TABLES, arquivos.SCHEMA_MARKS), (a3100.FINANCIAL_TABLES, a3100.SCHEMA_MARKS))
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertEqual((REPO / source).name, name)
        self.assertEqual({m + '.py' for m in d370.version_modules('3.10.1')}, set(arquivos.PYTHON_FILES))
        existing = {'static/' + str(p.relative_to(REPO / 'static')) for p in (REPO / 'static').rglob('*') if p.is_file()} - {'static/' + n for n in NOVOS_313}
        self.assertEqual(existing, set(arquivos.STATIC_FILES))

    def test_approved_changes_are_only_the_inherited_ones(self):
        mine = json.loads((HERE / 'mudancas_aprovadas.json').read_text())
        published = json.loads((REPO / 'deploy' / 'versao-3.10.0' / 'mudancas_aprovadas.json').read_text())
        self.assertEqual(mine['versao'], '3.10.1')
        self.assertEqual([m for m in mine['mudancas'] if not m.get('herdada')], [])
        self.assertEqual(mine['mudancas'], [dict(m, herdada=m.get('herdada', '3.10.0')) for m in published['mudancas']])
        sys.path.insert(0, str(REPO / 'scripts'))
        try:
            import homologar
        finally:
            sys.path.remove(str(REPO / 'scripts'))
        self.assertEqual(len(homologar.load_changes([HERE / 'mudancas_aprovadas.json'], '3.10.1').entries), len(mine['mudancas']))


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha3100, cls.sha3101 = make_repos(cls.shared / 'repo')
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha3101, cls.sha3100)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_only_changes_the_screen(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha3101, self.sha3100)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.10.1-{self.sha3101[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
            for name in arquivos.FILES:
                self.assertEqual(package.read('payload/' + name), show(COMMIT_3101, name), name)
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        published = {n: item['sha256'] for n, item in package_3100()[2]['arquivos'].items()}
        self.assertEqual(self.manifest['base_publicada'], published)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['arquivos']), ('3.10.0', 45))
        self.assertEqual(self.manifest['deixados_na_hospedagem'], {})
        self.assertEqual(self.manifest['alterados'], changed_since_3100())
        self.assertTrue(self.manifest['alterados'])
        self.assertFalse([n for n in self.manifest['alterados'] if n.endswith('.py')])

    def test_the_3100_package_built_here_is_the_published_one(self):
        name, data, _ = package_3100()
        self.assertEqual((name, arquivos.sha256(data)), (PUBLISHED_3100['uploaded_name'], PUBLISHED_3100['package_sha256']))

    def test_the_3101_package_built_here_is_the_published_one(self):
        name, data, _ = package_3101()
        self.assertEqual((name, arquivos.sha256(data)), (PUBLISHED_3101['uploaded_name'], PUBLISHED_3101['package_sha256']))

    def test_generator_refusals(self):
        cases = [(make_repos(self.shared / 'sem-registro', record=None), 'não tem deploy/versao-3.10.0/publicacao.json'),
                 (make_repos(self.shared / 'outro', record={'version': '3.10.0', 'commit': '0' * 40}), 'registra o commit 000000000000')]
        for (repo, sha3100, sha3101), message in cases:
            with self.subTest(message=message), self.assertRaises(SystemExit) as stopped:
                gerar_pacote.build(repo, sha3101, sha3100)
            self.assertIn(message, str(stopped.exception))
        with self.assertRaises(SystemExit) as stopped:
            gerar_pacote.build(self.repo, self.sha3101, self.sha3101)
        self.assertIn('são o mesmo commit', str(stopped.exception))


class InstallTest(unittest.TestCase):
    """3.10.0 publicada (com o usuário 1 fictício) → 3.10.1 → reversão → 3.10.1, sem rodar o script do dono."""

    @classmethod
    def setUpClass(cls):
        base = d3100.InstallTest
        base.setUpClass()  # hospedagem 3.9.0 publicada e o pacote 3.10.0 extraído (dela vem o criar_usuario_dono.py)
        cls.base = base
        cls.shared = Path(tempfile.mkdtemp())
        golden = cls.shared / 'home' / 'Behoms' / 'metas'
        backups = cls.shared / 'home' / 'Behoms' / 'backups'
        shutil.copytree(base.golden, golden, symlinks=True)
        module = acesso_console.carregar('criar_usuario_dono.py', base.extracted / 'scripts')
        code, output = acesso_console.rodar(module, golden, acesso_console.respostas(apelido=d3100.APELIDO))
        assert code == 0, output
        name, data, _ = package_3100()
        (cls.shared / name).write_bytes(data)
        receipt = i3100.install(cls.shared / name, golden, backups, out=lambda line: None)
        assert receipt['status'] == 'instalado_aguardando_reload', receipt
        shutil.rmtree(golden / '__pycache__', ignore_errors=True)
        cls.golden, cls.code_3100 = golden, code_tree(golden)
        repo, sha3100, sha3101 = make_repos(cls.shared / 'repo')
        cls.archive_name, cls.archive_bytes, cls.manifest = gerar_pacote.build(repo, sha3101, sha3100)
        cls.extracted = cls.shared / 'home' / 'Behoms' / 'deploy-3.10.1'
        with zipfile.ZipFile(io.BytesIO(cls.archive_bytes)) as package:
            package.extractall(cls.extracted)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)
        cls.base.tearDownClass()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'home' / 'Behoms' / 'metas'
        shutil.copytree(self.golden, self.root, symlinks=True)
        self.backups = self.tmp / 'home' / 'Behoms' / 'backups'
        self.access = self.root / 'data' / 'access.sqlite3'
        self.archive = self.tmp / self.archive_name
        self.archive.write_bytes(self.archive_bytes)

    def cli(self, script, *args):
        return subprocess.run([sys.executable, '-I', str(self.extracted / 'scripts' / script), *map(str, args)],
                              capture_output=True, text=True, timeout=600)

    def facts(self):
        database = self.root / 'data' / 'metas.sqlite3'
        return (arquivos.financial_summary(database), arquivos.schema_summary(database), arquivos.content_summary(self.access),
                acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json'), instalar.data_backups(self.root / 'data'))

    def test_hosting_is_the_published_3100_with_the_owner_user(self):
        for name, item in package_3100()[2]['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertEqual(instalar.owner_ready(self.root, arquivos.owner_credentials(self.root / 'data')[0])[0], [])

    def test_install_revert_and_install_again_without_the_owner_script(self):
        before = self.facts()
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['migracao']),
                         ('instalado_aguardando_reload', True, True, None))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['arquivos_alterados']),
                         (45, [], changed_since_3100()))
        self.assertEqual(receipt['acesso']['alterado'], False)
        self.assertIn('e-mail e senha fictícios entraram', receipt['ensaio_entrada'])
        self.assertNotIn(EMAIL, done.stdout + done.stderr)
        for name, item in self.manifest['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertEqual(self.facts(), before)  # bancos, acesso, owner-auth.json e data/backups iguais
        backup_dir = Path(receipt['backup'])
        self.assertFalse((backup_dir / 'access.sqlite3').exists())
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        seen = d3100.probe(self.root)
        self.assertEqual((seen['entrar'], seen['so_senha']), (200, 400))
        # Reversão: só o código, de volta ao da 3.10.0 byte a byte; os bancos não mudam.
        before = self.facts()
        done = self.cli('reverter.py', backup_dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['status'], result['esquema_igual_ao_de_antes'], result['removidos']), ('codigo_anterior_restaurado', True, []))
        self.assertEqual(code_tree(self.root), self.code_3100)
        self.assertEqual(self.facts()[:4], before[:4])
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        # Reinstalação, de novo sem o script do dono.
        receipt = instalar.install(self.archive, self.root, self.backups, out=lambda line: None)
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        self.assertEqual(len(list(self.backups.glob('antes-3.10.1-*'))), 2)

    def test_install_refuses_an_access_that_is_not_the_3100_one(self):
        cases = {
            'a senha do usuário 1 não é a de owner-auth.json': "UPDATE users SET password_hash='" + 'cd' * 32 + "' WHERE id=1",
            'o usuário 1 não está ativo': "UPDATE users SET status='bloqueado' WHERE id=1",
            'objetos não declarados no acesso: extra': 'CREATE TABLE extra(x)',
            'faltam no acesso: session_users_user': 'DROP INDEX session_users_user',
        }
        for message, sql in cases.items():
            with self.subTest(message=message):
                shutil.rmtree(self.root)
                shutil.copytree(self.golden, self.root, symlinks=True)
                with closing(sqlite3.connect(self.access)) as db, db:
                    db.execute(sql)
                code, access = code_tree(self.root), arquivos.content_summary(self.access)
                with self.assertRaises(instalar.InstallError) as stopped:
                    instalar.install(self.archive, self.root, self.backups, out=lambda line: None)
                self.assertIn('O acesso não está como a 3.10.0 publicada o deixa', str(stopped.exception))
                self.assertIn(message, str(stopped.exception))
                self.assertIn('Nada foi alterado', str(stopped.exception))
                self.assertEqual((code_tree(self.root), arquivos.content_summary(self.access)), (code, access))
                self.assertFalse(list(self.backups.glob('antes-3.10.1-*')))


if __name__ == '__main__':
    unittest.main()
