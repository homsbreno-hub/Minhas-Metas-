"""Pacote e scripts de publicação da versão 3.4.0 (deploy/versao-3.4.0): gerar, instalar, conferir e reverter.

Árvore de hospedagem e base fictícias em pasta temporária; nada de rede e nenhum acesso à hospedagem real.
O código da 3.4.0 vem do commit da main em que ela é gerada (tests/versao_340.py): a raiz desta branch já é a 3.5.0.
"""
import ast
import json
import os
import re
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

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.4.0'
sys.path.insert(0, str(HERE))
import arquivos  # noqa: E402
import gerar_pacote  # noqa: E402
import instalar  # noqa: E402
import reverter  # noqa: E402
import versao_340  # noqa: E402

CONFIG = json.loads((REPO / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[])
RECORDS = ('deploy/layout-pos-login/manifest.json', 'deploy/texto-meta-20261120/publicacao.json')
NEW_IN_340 = ('chat_rules.py', 'general_goals.py', 'static/landing.js', 'static/entrar.html', 'static/demo/inicio.webp')


def make_repo(folder, change=None, extra=()):
    """Repositório Git temporário com o código da 3.4.0, os scripts e os registros da publicação anterior."""
    versao_340.extract(folder, arquivos.FILES)
    for name in ['deploy/versao-3.4.0/' + name for name in arquivos.SCRIPTS] + list(RECORDS) + list(extra):
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / name, target)
    if change:
        change(folder)
    env = {**os.environ, 'GIT_AUTHOR_NAME': 'Teste', 'GIT_AUTHOR_EMAIL': 'teste@example.invalid', 'GIT_COMMITTER_NAME': 'Teste',
           'GIT_COMMITTER_EMAIL': 'teste@example.invalid', 'GIT_AUTHOR_DATE': '2026-12-24T12:00:00-03:00', 'GIT_COMMITTER_DATE': '2026-12-24T12:00:00-03:00'}
    for args in (('init', '-q'), ('add', '-A'), ('-c', 'commit.gpgsign=false', 'commit', '-q', '-m', 'pacote ficticio')):
        subprocess.run(('git', '-C', str(folder)) + args, check=True, env=env, capture_output=True)
    return folder


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def package(self, change=None, name='repo'):
        repo = make_repo(self.tmp / name, change)
        filename, data, manifest = gerar_pacote.build(repo, 'HEAD')
        path = self.tmp / filename
        path.write_bytes(data)
        return path, data, manifest

    def hosting(self):
        """Árvore como a publicada: código anterior (fictício), configuração, dados e um arquivo fora do pacote."""
        root = self.tmp / 'home' / 'metas'
        code = versao_340.extract(self.tmp / 'codigo-340', arquivos.FILES)
        for name in arquivos.FILES:
            if name in NEW_IN_340:
                continue
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            mark = b'\n# versao anterior ficticia\n' if name.endswith('.py') else b'\n/* versao anterior ficticia */\n'
            target.write_bytes(code[name] + mark)
        (root / 'setup_cloud.py').write_text('# ferramenta da instalação inicial, fora do pacote\n')
        (root / 'config.json').write_text(json.dumps(CONFIG))
        data = root / 'data'
        versao_340.make_base(self.tmp / 'codigo-340', data, CONFIG, older=True)  # base criada pelo código da 3.4.0, como era antes dela
        (data / 'config.json').write_text(json.dumps(CONFIG))
        (data / 'deployment.json').write_text(json.dumps({'origin': 'https://exemplo.test'}))
        salt = bytes(range(16))
        (data / 'owner-auth.json').write_text(json.dumps({'salt': salt.hex(), 'iterations': 600000, 'password_hash': '00' * 32}))
        return root

    def tree(self, root):
        return {str(p.relative_to(root)): arquivos.sha256(p.read_bytes()) for p in sorted(root.rglob('*')) if p.is_file()}


class PackageTest(Base):
    def test_package_is_reproducible_and_has_only_the_list(self):
        path, data, manifest = self.package()
        again = gerar_pacote.build(self.tmp / 'repo', 'HEAD')[1]
        self.assertEqual(arquivos.sha256(again), arquivos.sha256(data))
        with zipfile.ZipFile(path) as package:
            names = set(package.namelist())
            payload = {name[len('payload/'):]: package.read(name) for name in names if name.startswith('payload/')}
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        self.assertEqual(set(payload), set(arquivos.FILES))
        for name, content in payload.items():
            self.assertEqual(arquivos.sha256(content), manifest['arquivos'][name]['sha256'])
            self.assertEqual(content, versao_340.read(name))
            self.assertFalse(name.startswith(('data/', 'tests/', '.github/')) or Path(name).name in ('config.json', 'owner-auth.json'))
        self.assertEqual(len(manifest['base_publicada']), 33)  # 33 arquivos conferidos na publicação de 20/11/2026
        self.assertEqual(manifest['base_publicada']['static/experience.js'], '5931d404312d405249852ae524b558f8596e24523e1a4e695c6b796c8fd38564')

    def test_commit_with_the_350_code_is_refused(self):
        # Revisão: um pacote 3.4.0 gerado de um commit com o cadastro de clientes migraria o banco e falharia no ensaio.
        repo = make_repo(self.tmp / 'repo-350', extra=['clients.py'])
        with self.assertRaisesRegex(SystemExit, 'Este commit já traz a versão 3.5.0'):
            gerar_pacote.build(repo, 'HEAD')
        self.assertNotIn('clients.py', arquivos.FILES)

    def test_list_refuses_paths_outside_the_code(self):
        for name in ('data/metas.sqlite3', 'config.json', 'tests/test_x.py', '.github/workflows/testes.yml', '../wsgi.py', '/etc/passwd',
                     'static/../config.json', 'deploy/versao-3.4.0/instalar.py', 'owner-auth.json', 'notas.txt', 'resources/contexto.md'):
            with self.subTest(name=name):
                self.assertFalse(arquivos.safe_path(name))

    def test_list_covers_every_module_and_file_the_app_loads(self):
        # Módulos do projeto importados a partir de wsgi.py, no código da 3.4.0.
        code = self.tmp / 'codigo-340'
        names = [n for n in versao_340.git('ls-tree', '-r', '--name-only', versao_340.COMMIT_340).decode().splitlines()
                 if (n.endswith('.py') and '/' not in n) or n.startswith('static/')]
        versao_340.extract(code, names)
        shutil.copy2(REPO / 'config.example.json', code / 'config.json')
        local = {p.stem for p in code.glob('*.py')}
        needed, queue = set(), ['wsgi']
        while queue:
            module = queue.pop()
            if module in needed:
                continue
            needed.add(module)
            for node in ast.walk(ast.parse((code / (module + '.py')).read_text())):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
                queue.extend(n.split('.')[0] for n in names if n.split('.')[0] in local)
        self.assertEqual({m + '.py' for m in needed}, set(arquivos.PYTHON_FILES))
        # Arquivos de static/ servidos pelo painel, pela consulta pública e pela landing.
        listed = subprocess.run([sys.executable, '-I', '-c', 'import json, sys; sys.path.insert(0, "."); import cloud_app, public_server; '
                                 'print(json.dumps(sorted({n for n, k in cloud_app.PUBLIC_ASSETS.values()} | set(cloud_app.CLOUD_ASSETS.values()) '
                                 '| set(public_server.FILES.values()))))'], cwd=str(code), capture_output=True, text=True, timeout=120)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        served = set(re.findall(r'"/[^"]+":\s*"([^"]+)"', re.search(r'allowed_files = \{[^}]+\}', (code / 'server.py').read_text())[0]))
        served |= set(json.loads(listed.stdout)) | {'landing.html', 'entrar.html', 'index.html'}
        existing = {str(p.relative_to(code / 'static')) for p in (code / 'static').rglob('*') if p.is_file()}
        self.assertEqual({'static/' + n for n in served & existing}, set(arquivos.STATIC_FILES))
        self.assertEqual(served - existing, {'lion.svg'})  # citado pelo servidor, nunca existiu: responde 404


class InstallTest(Base):
    def setUp(self):
        super().setUp()
        self.archive, self.data, self.manifest = self.package()
        self.root = self.hosting()
        self.backups = self.tmp / 'home' / 'backups'
        self.lines = []

    def install(self, **extra):
        return instalar.install(self.archive, self.root, self.backups, out=self.lines.append, **{'accept_divergence': True, **extra})

    def test_install_checks_and_reverts_only_the_code(self):
        database = self.root / 'data' / 'metas.sqlite3'
        before_tree = self.tree(self.root)
        before_money = arquivos.financial_summary(database)
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['integridade']), ('instalado_aguardando_reload', True, 'ok'))
        self.assertEqual(receipt['arquivos_atualizados'], len(arquivos.FILES))
        self.assertEqual(receipt['auxiliares_depois']['agenda'], receipt['auxiliares_antes']['agenda'])
        self.assertGreater(receipt['auxiliares_depois']['action_events'], receipt['auxiliares_antes']['action_events'])  # agenda reconciliada
        self.assertTrue(any('Reload' in line for line in self.lines))
        for name in arquivos.FILES:
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), self.manifest['arquivos'][name]['sha256'], name)
        after_tree = self.tree(self.root)
        for name in ('config.json', 'setup_cloud.py', 'data/config.json', 'data/deployment.json', 'data/owner-auth.json'):
            self.assertEqual(after_tree[name], before_tree[name])
        self.assertEqual(arquivos.financial_summary(database), before_money)
        with sqlite3.connect(database) as db:
            self.assertTrue(db.execute("SELECT 1 FROM sqlite_master WHERE name='action_events_entity'").fetchone())  # migração rodou
            self.assertEqual({json.loads(r[0])['state'] for r in db.execute('SELECT payload FROM agenda')}, {'worked'})
        backup = Path(receipt['backup'])
        self.assertEqual(sorted(p.name for p in backup.iterdir()), ['codigo-anterior.zip', 'metas.sqlite3', 'recibo.json', 'reversao.json'])
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        with sqlite3.connect(backup / 'metas.sqlite3') as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='action_events_entity'").fetchone())  # banco de antes
        self.assertEqual(arquivos.financial_summary(backup / 'metas.sqlite3'), before_money)
        with zipfile.ZipFile(backup / 'codigo-anterior.zip') as saved:
            self.assertIn('setup_cloud.py', saved.namelist())
            self.assertFalse(any(n.startswith('data/') or n == 'config.json' for n in saved.namelist()))

        database_bytes = database.read_bytes()
        result = reverter.revert(backup, out=self.lines.append)
        self.assertEqual(sorted(result['removidos']), sorted(NEW_IN_340))
        self.assertEqual(database.read_bytes(), database_bytes)  # a reversão não abre o banco
        reverted = self.tree(self.root)
        for name, digest in before_tree.items():
            if not name.startswith('data/'):
                self.assertEqual(reverted.get(name), digest, name)
        self.assertFalse(any(name in reverted for name in NEW_IN_340))

    def test_published_code_that_diverges_stops_before_any_change(self):
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não é o registrado na última publicação'):
            self.install(accept_divergence=False)
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse(self.backups.exists())

    def test_published_code_equal_to_the_record_installs_without_the_flag(self):
        # Na hospedagem real a base bate com o registro; aqui os 33 arquivos recebem exatamente os sha256 registrados.
        with patch.object(instalar, 'diverged', return_value=[]):
            receipt = self.install(accept_divergence=False)
        self.assertEqual(receipt['divergencias_aceitas'], [])

    def test_damaged_package_changes_nothing(self):
        broken = self.tmp / 'danificado.zip'
        with zipfile.ZipFile(self.archive) as source, zipfile.ZipFile(broken, 'w') as target:
            for item in source.infolist():
                data = source.read(item)
                target.writestr(item, data + b'#' if item.filename == 'payload/domain.py' else data)
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'Conteúdo inválido no pacote: domain.py'):
            instalar.install(broken, self.root, self.backups, accept_divergence=True, out=self.lines.append)
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse(self.backups.exists())

    def test_wrong_folder_changes_nothing(self):
        (self.root / 'data' / 'deployment.json').unlink()
        with self.assertRaisesRegex(instalar.InstallError, 'não parece a pasta da aplicação'):
            self.install()
        self.assertFalse(self.backups.exists())

    def test_new_code_that_cannot_open_the_base_is_caught_in_the_trial(self):
        def broken(folder):
            with (folder / 'domain.py').open('a') as code:
                code.write('\nraise RuntimeError("falha simulada na abertura")\n')
        self.archive = self.package(broken, 'repo-quebrado')[0]
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não subiu sobre a cópia da base .*falha simulada'):
            self.install()
        self.assertEqual(self.tree(self.root), before)
        backup = next(self.backups.iterdir())
        self.assertFalse((backup / 'conferencia').exists())  # a cópia com dados não fica para trás

    def test_web_module_that_fails_at_startup_is_caught_in_the_trial(self):
        def broken(folder):
            with (folder / 'cloud_app.py').open('a') as code:
                code.write('\nraise RuntimeError("falha simulada no site")\n')
        self.archive = self.package(broken, 'repo-site-quebrado')[0]
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não subiu sobre a cópia da base .*falha simulada no site'):
            self.install()
        self.assertEqual(self.tree(self.root), before)

    def test_busy_database_stops_before_any_change(self):
        before = self.tree(self.root)
        holder = sqlite3.connect(self.root / 'data' / 'metas.sqlite3', isolation_level=None)
        self.addCleanup(holder.close)
        holder.execute('BEGIN IMMEDIATE')
        with patch.object(instalar.sqlite3, 'connect', side_effect=lambda *a, **k: sqlite3.Connection(*a, **{**k, 'timeout': 0.2})):
            with self.assertRaisesRegex(instalar.InstallError, 'O banco está ocupado'):
                self.install()
        holder.execute('ROLLBACK')
        self.assertEqual({k: v for k, v in self.tree(self.root).items() if not k.startswith('data/')}, {k: v for k, v in before.items() if not k.startswith('data/')})

    def test_failure_on_the_real_base_puts_the_previous_code_back(self):
        real = instalar.run_startup

        def fail_on_real(python, code):
            return 'falha simulada na base real' if Path(code).resolve() == self.root.resolve() else real(python, code)

        before = self.tree(self.root)
        with patch.object(instalar, 'run_startup', side_effect=fail_on_real):
            with self.assertRaisesRegex(instalar.InstallError, 'código anterior foi restaurado'):
                self.install()
        after = self.tree(self.root)
        self.assertEqual({k: v for k, v in after.items() if not k.startswith('data/')}, {k: v for k, v in before.items() if not k.startswith('data/')})

    def test_revert_stops_when_code_changed_after_the_install(self):
        backup = Path(self.install()['backup'])
        (self.root / 'static' / 'app.js').write_text('// correção feita direto na hospedagem\n')
        with self.assertRaisesRegex(reverter.RevertError, 'mudaram depois da instalação e a reversão apagaria a mudança: static/app.js'):
            reverter.revert(backup, out=self.lines.append)
        self.assertEqual((self.root / 'static' / 'app.js').read_text(), '// correção feita direto na hospedagem\n')
        result = reverter.revert(backup, force=True, out=self.lines.append)
        self.assertEqual(result['alterados_depois_da_instalacao'], ['static/app.js'])
        self.assertTrue((self.root / 'static' / 'app.js').read_bytes().endswith(b'/* versao anterior ficticia */\n'))

    def test_revert_interrupted_halfway_can_be_run_again(self):
        backup = Path(self.install()['backup'])
        real = reverter.atomic_write
        calls = []

        def fail_once(path, data):
            calls.append(path)
            if len(calls) == 5:
                raise OSError(28, 'sem espaço (simulado)')
            real(path, data)

        with patch.object(reverter, 'atomic_write', side_effect=fail_once):
            with self.assertRaisesRegex(reverter.RevertError, 'parou no meio .*não faça Reload'):
                reverter.revert(backup, out=self.lines.append)
        result = reverter.revert(backup, out=self.lines.append)  # sem --forcar
        self.assertEqual(result['alterados_depois_da_instalacao'], [])
        self.assertTrue((self.root / 'domain.py').read_bytes().endswith(b'# versao anterior ficticia\n'))

    def test_empty_table_created_by_the_migration_counts_as_absent(self):
        database = self.tmp / 'antiga.sqlite3'
        with closing(sqlite3.connect(database)) as db:
            db.execute('CREATE TABLE ledger(id TEXT PRIMARY KEY, amount_cents INTEGER, status TEXT)')
            db.execute("INSERT INTO ledger VALUES('a',100,'received')")
            db.commit()
        before = arquivos.financial_summary(database)
        with closing(sqlite3.connect(database)) as db:
            db.execute('CREATE TABLE shift_settlements(shift_id TEXT PRIMARY KEY, total_cents INTEGER)')
            db.commit()
        self.assertEqual(arquivos.financial_summary(database), before)

    def test_command_line_runs_from_the_extracted_package(self):
        # Como no console: extrai o pacote numa pasta e roda scripts/instalar.py e scripts/reverter.py.
        staging = self.tmp / 'home' / 'deploy-3.4.0'
        with zipfile.ZipFile(self.archive) as package:
            package.extractall(staging)
        run = lambda *args: subprocess.run([sys.executable, '-I', *map(str, args)], capture_output=True, text=True, timeout=300)
        done = run(staging / 'scripts' / 'instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups, '--aceitar-divergencia')
        self.assertEqual(done.returncode, 0, done.stderr)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        done = run(staging / 'scripts' / 'reverter.py', receipt['backup'])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('codigo_anterior_restaurado_aguardando_reload', done.stdout)


if __name__ == '__main__':
    unittest.main()
