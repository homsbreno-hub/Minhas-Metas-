"""Pacote e scripts de publicação da versão 3.8.0 (deploy/versao-3.8.0): gerar, instalar sobre a 3.7.0 publicada, conferir
que nada muda no banco e reverter o código.

A hospedagem fictícia imita /home/Behoms/metas numa pasta temporária: código da 3.5.0 publicada (tests/versao_350.py), base
criada por esse código, a 3.6.0 publicada instalada por cima pelo instalador da 3.6.0 e a 3.7.0 publicada instalada pelo
instalador da 3.7.0, cada pacote gerado pelo gerador da própria versão a partir do commit registrado em
``deploy/versao-x/publicacao.json`` (o pacote 3.7.0 gerado aqui tem o mesmo sha256 do publicado, conferido). A 3.8.0 é o
código desta árvore. Só dados fictícios, nada de rede e nenhum acesso à hospedagem real.

O commit da 3.7.0: ``METAS_COMMIT_370`` ou o registrado em ``deploy/versao-3.7.0/publicacao.json``. O CI busca o histórico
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
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.8.0'
arquivos, gerar_pacote, instalar, reverter = d370._load(HERE)
a370, g370, i370 = d370.arquivos, d370.gerar_pacote, d370.instalar
a360, g360, i360 = d370.a360, d370.g360, d370.i360

CONFIG = d370.CONFIG
RECORD_370 = 'deploy/versao-3.7.0/publicacao.json'
PUBLISHED_370 = json.loads((REPO / RECORD_370).read_text())
COMMIT_370 = os.environ.get('METAS_COMMIT_370') or PUBLISHED_370['commit']
OWNER_AUTH = d370.OWNER_AUTH
tree, code_tree, git, commit_all = d370.tree, d370.code_tree, d370.git, d370.commit_all
# Os 13 arquivos que a #46 muda em relação à 3.7.0 publicada (textos do chat e cabeçalho).
CHANGED_BY_46 = ['chat_rules.py', 'domain.py', 'server.py', 'static/app.js', 'static/assistant.js', 'static/central.js',
                 'static/display-mode.css', 'static/display-mode.js', 'static/experience.css', 'static/experience.js',
                 'static/index.html', 'static/presentation.js', 'static/style.css']
# Depois da publicação da 3.8.0, esta árvore já é a versão seguinte: os arquivos que ela muda em relação ao commit publicado
# da 3.8.0 também aparecem como alterados no pacote gerado daqui. Antes da publicação (sem o registro), vale só a lista da #46.
RECORD_380 = REPO / 'deploy' / 'versao-3.8.0' / 'publicacao.json'


def changed_since_370():
    """Lista exata que o gerador deve calcular desta árvore: a da #46 mais o que mudou depois da 3.8.0 publicada."""
    if not RECORD_380.exists():
        return CHANGED_BY_46
    commit = json.loads(RECORD_380.read_text())['commit']
    later = {n for n in arquivos.FILES
             if subprocess.run(['git', '-C', str(REPO), 'show', f'{commit}:{n}'], capture_output=True).stdout != d370.tree_bytes(n)}
    return sorted(set(CHANGED_BY_46) | later)


def extract_370(target, names=None):
    """Grava em ``target`` os arquivos do commit da 3.7.0 publicada (por padrão, os do pacote 3.7.0)."""
    for name in list(names or a370.FILES):
        path = Path(target) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.run(['git', '-C', str(REPO), 'show', f'{COMMIT_370}:{name}'], check=True, capture_output=True).stdout)


def package_370():
    """O pacote 3.7.0 que o gerador da 3.7.0 produz do commit publicado: (nome, bytes, manifesto)."""
    return g370.build(REPO, COMMIT_370, PUBLISHED_370['previous_commit'])


def make_repo_370(folder):
    """Repositório temporário com um commit da 3.7.0 publicada (código e scripts lidos do commit dela). Devolve (repo, commit)."""
    extract_370(folder, list(a370.FILES) + list(a370.SCRIPT_SOURCES.values()))
    git(folder, 'init', '-q')
    return folder, commit_all(folder, '3.7.0')


def add_380(folder, sha370, record=True, change=None):
    """Commit da 3.8.0 por cima: código da raiz, scripts da 3.8.0 e o registro da 3.7.0."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(d370.tree_bytes(name))
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.7.0', 'commit': sha370, 'package_sha256': 'f' * 64}
        (folder / RECORD_370).parent.mkdir(parents=True, exist_ok=True)
        (folder / RECORD_370).write_text(json.dumps(content))
    elif (folder / RECORD_370).exists():
        (folder / RECORD_370).unlink()
    if change:
        change(folder)
    return commit_all(folder, '3.8.0 ficticia')


def build_380(folder, change=None):
    """(nome, bytes, manifesto) do pacote 3.8.0 gerado de um repositório temporário 3.7.0 → 3.8.0."""
    repo, sha370 = make_repo_370(folder)
    sha380 = add_380(repo, sha370, change=change)
    return gerar_pacote.build(repo, sha380, sha370)


def migrated_370_base(code, data):
    """Base no esquema da 3.7.0: criada pela 3.5.0 e aberta pelo código da 3.7.0 em ``code`` (que faz a migração dela)."""
    versao_350.make_base(code, data, CONFIG)
    versao_350.open_with(code, data, CONFIG)


class ListTest(unittest.TestCase):
    def test_list_is_the_370_list_without_new_files(self):
        self.assertEqual(arquivos.FILES, a370.FILES)
        self.assertEqual(arquivos.NEW_FILES, ())
        self.assertEqual(len(arquivos.FILES), 47)
        self.assertEqual((arquivos.VERSION, arquivos.PREVIOUS), ('3.8.0', '3.7.0'))
        self.assertEqual(arquivos.FINANCIAL_TABLES, a370.FINANCIAL_TABLES)
        self.assertEqual(arquivos.PREVIOUS_TABLES, a370.NEW_TABLES)
        # Sem migração: só instalação e reversão (os 2 scripts do plano da migração da 3.7.0 não entram).
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        self.assertEqual(set(arquivos.REVERT_SCRIPTS), set(arquivos.SCRIPTS))
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertTrue((REPO / source).is_file(), source)
            self.assertEqual(Path(source).name, name)
        for name in ('../wsgi.py', 'data/metas.sqlite3', 'config.json', 'tests/x.py', '.env', 'deploy/x.py', 'scripts/x.py', '/etc/x.py'):
            with self.subTest(name=name):
                self.assertFalse(arquivos.safe_path(name))

    def test_list_covers_every_module_and_file_the_app_loads(self):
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
        # Saíram depois da publicação (consulta pública, limpeza da #16): ficam na lista publicada, fora da árvore e do que o app carrega.
        removed = d370.removed_after_publication(set(arquivos.FILES))
        self.assertLessEqual(removed, {'public_server.py', 'static/public.js', 'static/public.css'})
        self.assertEqual({m + '.py' for m in needed}, set(arquivos.PYTHON_FILES) - removed)
        import cloud_app
        served = set(re.findall(r'"/[^"]+":\s*"([^"]+)"', re.search(r'allowed_files = \{[^}]+\}', (REPO / 'server.py').read_text())[0]))
        served |= {name for name, kind in cloud_app.PUBLIC_ASSETS.values()} | set(cloud_app.CLOUD_ASSETS.values())
        served |= {'landing.html', 'entrar.html', 'index.html'}
        existing = {str(p.relative_to(REPO / 'static')) for p in (REPO / 'static').rglob('*') if p.is_file()}
        self.assertEqual({'static/' + n for n in served & existing}, set(arquivos.STATIC_FILES) - removed)

    def test_approved_changes_inherit_every_entry_of_the_370(self):
        # A #46 não traz mudança de comportamento: o arquivo da 3.8.0 repete todas as entradas da 3.7.0, cada uma "herdada"
        # com a versão que a trouxe (as da 3.6.0 continuam 3.6.0).
        mine = json.loads((HERE / 'mudancas_aprovadas.json').read_text())
        published = json.loads((REPO / 'deploy' / 'versao-3.7.0' / 'mudancas_aprovadas.json').read_text())
        self.assertEqual(mine['versao'], '3.8.0')
        self.assertEqual([m['id'] for m in mine['mudancas']], [m['id'] for m in published['mudancas']])
        for own, old in zip(mine['mudancas'], published['mudancas']):
            with self.subTest(id=own['id']):
                self.assertEqual({k: v for k, v in own.items() if k != 'herdada'}, {k: v for k, v in old.items() if k != 'herdada'})
                self.assertEqual(own['herdada'], old.get('herdada') or '3.7.0')


class CheckTest(unittest.TestCase):
    """Conferências do instalador sobre uma base de verdade no esquema da 3.7.0 (criada pela 3.5.0, migrada pela 3.7.0)."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.code = cls.shared / 'codigo-370'
        extract_370(cls.code)
        migrated_370_base(cls.code, cls.shared / 'data')
        cls.code_360 = cls.shared / 'codigo-360'
        d370.extract_360(cls.code_360)
        versao_350.make_base(cls.code_360, cls.shared / 'data-360', CONFIG)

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

    def test_base_of_the_370_is_accepted_and_one_of_the_360_is_not(self):
        self.assertEqual(arquivos.schema_370_problems(self.schema), [])
        self.assertEqual((self.schema['schema_clientes'], self.schema['schema_trabalhos']), ('1', '1'))
        self.assertTrue(all(t in self.before and 'ausente' not in self.before[t] for t in arquivos.FINANCIAL_TABLES))
        self.assertEqual(self.check(), [])
        problems = arquivos.schema_370_problems(arquivos.schema_summary(self.shared / 'data-360' / 'metas.sqlite3'))
        self.assertIn('falta a marca schema_trabalhos em meta', problems)
        self.assertIn('falta a tabela entry_details (migração da 3.7.0)', problems)
        self.assertIn('falta a tabela client_agreements (migração da 3.7.0)', problems)

    def test_any_change_in_the_schema_money_marks_or_a_backup_is_caught(self):
        cases = {
            'tabelas financeiras mudaram: ledger': "UPDATE ledger SET amount_cents=amount_cents+1 WHERE rowid=(SELECT MIN(rowid) FROM ledger)",
            'tabelas financeiras mudaram: client_agreements': "INSERT INTO client_agreements VALUES((SELECT id FROM workplaces LIMIT 1),7,'','2026-12-26')",
            'o esquema do banco mudou (objetos novos: extra)': 'CREATE TABLE extra(x)',
            'o esquema do banco mudou (objetos novos: ledger_extra)': 'CREATE INDEX ledger_extra ON ledger(source)',
            'o esquema do banco mudou (objetos removidos: action_events_entity)': 'DROP INDEX action_events_entity',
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
        shutil.rmtree(self.data)
        shutil.copytree(self.shared / 'data', self.data)
        (self.data / 'backups').mkdir(exist_ok=True)
        (self.data / 'backups' / 'antes-outra-coisa.sqlite3').write_bytes(b'')
        self.assertIn('a abertura da base fez backup (sinal de migração): antes-outra-coisa.sqlite3', self.check())

    def test_backup_of_the_installer_is_compared_in_every_table(self):
        target = self.tmp / 'copia.sqlite3'
        done = instalar.database_backup(self.database, target)
        self.assertEqual(done[:2], (self.before, self.schema))
        self.assertEqual(done[2], len(arquivos.content_summary(self.database)))
        target.unlink()
        statement = "DELETE FROM entry_terms WHERE rowid=(SELECT MAX(rowid) FROM entry_terms)"
        with sqlite3.connect(self.database) as db:
            if not db.execute('SELECT COUNT(*) FROM entry_terms').fetchone()[0]:
                statement = "DELETE FROM agenda WHERE rowid=(SELECT MAX(rowid) FROM agenda)"
        with patch.object(instalar, 'closing', d370.tampering(target, statement)):
            with self.assertRaisesRegex(instalar.InstallError, 'O backup não corresponde ao banco atual'):
                instalar.database_backup(self.database, target)

    def test_revert_uses_the_install_lock(self):
        root = self.tmp / 'metas'
        (root / 'data').mkdir(parents=True)
        (root / 'wsgi.py').write_text('# código fictício\n')
        shutil.copy2(self.database, root / 'data' / 'metas.sqlite3')
        backup = self.tmp / 'antes-3.8.0-teste'
        backup.mkdir()
        (backup / 'reversao.json').write_text(json.dumps({'versao': '3.8.0', 'raiz': str(root), 'arquivos': {}}))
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
        cls.repo, cls.sha370 = make_repo_370(cls.shared / 'repo')
        cls.sha380 = add_380(cls.repo, cls.sha370)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha380, cls.sha370)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_370(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha380, self.sha370)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.8.0-{self.sha380[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
            payload = {n[len('payload/'):]: package.read(n) for n in names if n.startswith('payload/')}
            scripts = {n[len('scripts/'):]: package.read(n) for n in names if n.startswith('scripts/')}
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        for name, content in payload.items():
            self.assertEqual(content, d370.tree_bytes(name), name)
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertEqual(scripts[name], (REPO / source).read_bytes())
        # A base publicada é exatamente o manifesto do pacote 3.7.0 que o gerador da 3.7.0 produz do commit publicado.
        published = {n: item['sha256'] for n, item in package_370()[2]['arquivos'].items()}
        self.assertEqual(self.manifest['base_publicada'], published)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['arquivos']), ('3.7.0', 47))
        changed = sorted(n for n in arquivos.FILES if arquivos.sha256(d370.tree_bytes(n)) != published.get(n))
        self.assertEqual(self.manifest['alterados'], changed)
        self.assertEqual(changed, changed_since_370())

    def test_the_370_package_built_here_is_the_published_one(self):
        name, data, _ = package_370()
        self.assertEqual((name, arquivos.sha256(data)), (PUBLISHED_370['uploaded_name'], PUBLISHED_370['package_sha256']))

    def test_generator_refusals(self):
        cases = []
        repo, sha370 = make_repo_370(self.shared / 'sem-registro')
        cases.append(((repo, add_380(repo, sha370, record=None), sha370), 'não tem deploy/versao-3.7.0/publicacao.json'))
        repo2, sha370b = make_repo_370(self.shared / 'outro-registro')
        cases.append(((repo2, add_380(repo2, sha370b, record={'version': '3.7.0', 'commit': '0' * 40}), sha370b), 'registra o commit 000000000000'))
        repo3, sha370c = make_repo_370(self.shared / 'outra-versao')
        cases.append(((repo3, add_380(repo3, sha370c, record={'version': '3.6.0', 'commit': sha370c}), sha370c), 'registra a versão 3.6.0'))
        cases.append(((self.repo, self.sha380, self.sha380), 'são o mesmo commit'))
        repo4, sha370d = make_repo_370(self.shared / 'sem-mudanca')
        cases.append(((repo4, add_380(repo4, sha370d, change=lambda folder: extract_370(folder)), sha370d), 'Nenhum arquivo do pacote muda'))
        later_repo = self.shared / 'depois-da-380'
        shutil.copytree(self.repo, later_repo)
        with (later_repo / 'wsgi.py').open('a') as code:
            code.write('\n# depois da 3.8.0\n')
        later = commit_all(later_repo, 'depois da 3.8.0')
        cases.append(((later_repo, later, self.sha380), 'já tem deploy/versao-3.8.0/arquivos.py'))
        for args, message in cases:
            with self.subTest(message=message):
                with self.assertRaises(SystemExit) as stopped:
                    gerar_pacote.build(*args)
                self.assertIn(message, str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-370 é obrigatório


class InstallTest(unittest.TestCase):
    """Ensaio 3.7.0 publicada → 3.8.0 → reversão → 3.8.0. A hospedagem é montada uma vez (3.5.0 + instalador da 3.6.0 +
    instalador da 3.7.0, com os pacotes publicados) e copiada para cada teste."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.archive_name, cls.archive_bytes, cls.manifest = build_380(cls.shared / 'repo')
        golden = cls.shared / 'home' / 'Behoms' / 'metas'
        backups = cls.shared / 'home' / 'Behoms' / 'backups'
        d370.make_hosting_350(golden)
        for build, installer in ((lambda: g360.build(REPO, d370.commit_360(), versao_350.COMMIT_350), i360), (package_370, i370)):
            name, data, _ = build()
            path = cls.shared / name
            path.write_bytes(data)
            lines = []
            receipt = installer.install(path, golden, backups, out=lines.append)
            assert receipt['status'] == 'instalado_aguardando_reload', lines
            shutil.rmtree(golden / '__pycache__', ignore_errors=True)
        cls.golden = golden
        cls.code_370 = code_tree(golden)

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
        staging = self.tmp / 'home' / 'Behoms' / 'deploy-3.8.0'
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
        return sorted(p.resolve() for p in self.backups.glob('antes-3.8.0-*'))

    def data_backups(self):
        return instalar.data_backups(self.root / 'data')

    def test_hosting_is_the_published_370(self):
        self.assertEqual(arquivos.schema_370_problems(arquivos.schema_summary(self.database)), [])
        for name, item in package_370()[2]['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertIsNone(self.startup())

    def test_rehearsal_370_to_380_and_back_and_again(self):
        totals_370 = versao_350.open_with(self.root, self.root / 'data', CONFIG)
        money, schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        content, backups_before = arquivos.content_summary(self.database), self.data_backups()
        # Instalação pela linha de comando, a partir do pacote extraído, como no console.
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['integridade'], receipt['migracao']),
                         ('instalado_aguardando_reload', True, True, 'ok', None))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['arquivos_alterados']), (47, [], changed_since_370()))
        self.assertEqual((receipt['versao_anterior']['versao'], receipt['versao_anterior']['commit']), ('3.7.0', self.manifest['versao_anterior']['commit']))
        self.assertEqual(receipt['esquema']['antes'], receipt['esquema']['depois'])
        backup_dir = Path(receipt['backup'])
        self.assertFalse((backup_dir / 'conferencia').exists())
        self.assertFalse((backup_dir / instalar.INSTALL_MARKER).exists())
        self.assertTrue((backup_dir / instalar.SWAP_STARTED).is_file())
        self.assertEqual({oct(p.stat().st_mode & 0o777) for p in backup_dir.rglob('*') if p.is_file()}, {'0o600'})
        self.assertEqual(sorted(p.name for p in (backup_dir / 'scripts').iterdir()), sorted(arquivos.REVERT_SCRIPTS))
        self.assertIn(f'python3.13 "{backup_dir / "scripts" / "reverter.py"}" "{backup_dir}"', done.stdout)
        self.assertEqual(arquivos.content_summary(backup_dir / 'metas.sqlite3'), content)
        # Nada muda no banco: financeiro, esquema e marcas iguais, nenhum backup novo em data/backups.
        self.assertEqual(arquivos.financial_summary(self.database), money)
        self.assertEqual(arquivos.schema_summary(self.database), schema)
        self.assertEqual(self.data_backups(), backups_before)
        for name, item in self.manifest['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertIsNone(self.startup())  # /health da 3.8.0, como no Reload
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', CONFIG), totals_370)  # os mesmos totais
        # Prova da versão no ar (#46): o cabeçalho do chat é só "Assistente por regras", sem o diálogo "Sobre seus dados".
        self.assertIn("offline:'Assistente por regras'", (self.root / 'static' / 'app.js').read_text())
        self.assertNotIn('privacy-dialog', (self.root / 'static' / 'assistant.js').read_text())
        # Reversão: só o código; o banco não muda nem um byte.
        db_bytes = arquivos.sha256(self.database.read_bytes())
        done = self.cli('reverter.py', backup_dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['status'], result['esquema_igual_ao_de_antes'], result['removidos'], result['restaurados']),
                         ('codigo_anterior_restaurado', True, [], 47))
        self.assertIn('o esquema do banco continua igual ao de antes da instalação', done.stdout)
        self.assertEqual(arquivos.sha256(self.database.read_bytes()), db_bytes)
        self.assertEqual(code_tree(self.root), self.code_370)
        self.assertIn("offline:'Assistente por regras · sem IA'", (self.root / 'static' / 'app.js').read_text())
        # A 3.7.0 de volta: sobe como no Reload, mostra os mesmos totais e grava.
        self.assertIsNone(self.startup())
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', CONFIG), totals_370)
        self.assertEqual(d370.run_code(d370.WORK_370, self.root, self.root / 'data'), {'servico_na_consulta': True})
        money_after_370 = arquivos.financial_summary(self.database)
        # De novo a 3.8.0, sobre o que a 3.7.0 gravou depois da reversão.
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual']), ('instalado_aguardando_reload', True, True))
        self.assertEqual(arquivos.financial_summary(self.database), money_after_370)
        self.assertEqual(arquivos.schema_summary(self.database), schema)
        self.assertEqual(len(self.attempts()), 2)

    def test_revert_does_not_need_the_package_folder(self):
        receipt = self.install()
        backup = Path(receipt['backup'])
        with zipfile.ZipFile(self.archive) as package:
            for name in arquivos.REVERT_SCRIPTS:
                self.assertEqual((backup / 'scripts' / name).read_bytes(), package.read('scripts/' + name), name)
        self.assertFalse((self.tmp / 'home' / 'Behoms' / 'deploy-3.8.0').exists())
        db_bytes = arquivos.sha256(self.database.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup / 'scripts' / 'reverter.py'), str(backup)], capture_output=True,
                              text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(json.loads(done.stdout.splitlines()[0])['esquema_igual_ao_de_antes'])
        self.assertEqual(code_tree(self.root), self.code_370)
        self.assertEqual(arquivos.sha256(self.database.read_bytes()), db_bytes)

    def test_opening_that_touches_the_base_is_refused_in_the_rehearsal(self):
        # Uma 3.8.0 que mexesse no banco ao abrir (tabela, índice, backup ou valor) para no ensaio, sem mudar nada no ar.
        touch = ('\nimport sqlite3 as _s, pathlib as _p\n_d = _p.Path(__file__).resolve().parent / "data"\n'
                 '_c = _s.connect(str(_d / "metas.sqlite3"))\n_c.executescript({!r})\n_c.commit()\n_c.close()\n{}\n')
        cases = {
            'o esquema do banco mudou (objetos novos: extra_380)': touch.format('CREATE TABLE IF NOT EXISTS extra_380(x);', ''),
            'o esquema do banco mudou (objetos novos: ledger_380)': touch.format('CREATE INDEX IF NOT EXISTS ledger_380 ON ledger(source);', ''),
            'tabelas financeiras mudaram: ledger': touch.format('UPDATE ledger SET amount_cents=amount_cents+1 WHERE rowid=(SELECT MIN(rowid) FROM ledger);', ''),
            'a abertura da base fez backup': touch.format('SELECT 1;', '(_d / "backups").mkdir(exist_ok=True); (_d / "backups" / "antes-380-x.sqlite3").write_bytes(b"")'),
        }
        before = tree(self.root)
        for index, (expected, code) in enumerate(cases.items()):
            with self.subTest(expected=expected):
                def change(folder, code=code):
                    with (folder / 'wsgi.py').open('a') as source:
                        source.write(code)
                name, data, _ = build_380(self.tmp / f'repo-{index}', change)
                archive = self.tmp / f'{index}-{name}'
                archive.write_bytes(data)
                with self.assertRaises(instalar.InstallError) as stopped:
                    self.install(archive)
                self.assertIn('No ensaio, a abertura da base pela versão nova não passou nas conferências', str(stopped.exception))
                self.assertIn(expected, str(stopped.exception))
                self.assertEqual(tree(self.root), before)
                self.assertEqual(self.attempts(), [])  # falha antes da troca: a pasta da tentativa sai inteira

    def test_install_killed_before_the_swap_is_discarded_and_after_is_kept(self):
        before = tree(self.root)
        done = self.die_at('ensaio')
        self.assertEqual(done.returncode, -signal.SIGKILL, done.stderr)
        [dead] = self.attempts()
        self.assertTrue((dead / 'metas.sqlite3').is_file())
        self.assertEqual(tree(self.root), before)
        done = self.die_at('troca')
        self.assertEqual(done.returncode, -signal.SIGKILL, done.stderr)
        [swapped] = self.attempts()  # a morta antes da troca saiu; esta chegou à troca e fica
        self.assertNotEqual(swapped, dead)
        self.assertTrue((swapped / instalar.SWAP_STARTED).is_file() and (swapped / instalar.INSTALL_MARKER).is_file())
        with self.assertRaises(instalar.InstallError) as stopped:
            self.install()
        self.assertIn(f'python3.13 "{swapped / "scripts" / "reverter.py"}" "{swapped}"', str(stopped.exception))
        done = subprocess.run([sys.executable, '-I', str(swapped / 'scripts' / 'reverter.py'), str(swapped)], capture_output=True,
                              text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(code_tree(self.root), self.code_370)
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        self.assertEqual(self.attempts(), sorted([swapped, Path(receipt['backup'])]))

    def test_failure_on_the_real_base_puts_back_the_370(self):
        real = instalar.run_startup

        def fails_on_the_real_base(python, code):
            result = real(python, code)
            return 'falha simulada na base real' if Path(code).resolve() == self.root.resolve() else result

        db_before = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        with patch.object(instalar, 'run_startup', fails_on_the_real_base):
            with self.assertRaises(instalar.InstallError) as stopped:
                self.install()
        self.assertIn('O código anterior foi restaurado e conferido arquivo a arquivo.', str(stopped.exception))
        self.assertEqual(code_tree(self.root), self.code_370)
        self.assertEqual((arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)), db_before)
        self.assertIsNone(self.startup())
        self.assertEqual(self.install()['status'], 'instalado_aguardando_reload')

    def test_stops_without_changes(self):
        import fcntl
        before = tree(self.root)
        # Outra instalação ao mesmo tempo.
        handle = os.open(self.root, os.O_RDONLY)
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with self.assertRaisesRegex(instalar.InstallError, 'Outra instalação ou reversão está rodando'):
                self.install()
        finally:
            os.close(handle)
        # Pacote danificado, com script fora da lista e de outra versão.
        damaged = self.tmp / 'danificado.zip'
        damaged.write_bytes(self.archive_bytes[:-200])
        with zipfile.ZipFile(self.archive) as package:
            entries = {name: package.read(name) for name in package.namelist()}
        extra = self.tmp / 'extra.zip'
        with zipfile.ZipFile(extra, 'w') as output:
            for name, data in {**entries, 'scripts/outro.py': b'print(1)\n'}.items():
                output.writestr(name, data)
        for archive, message in ((damaged, 'Não consegui ler o pacote'), (extra, 'arquivos inesperados ou faltando')):
            with self.subTest(archive=archive.name):
                with self.assertRaisesRegex(instalar.InstallError, message):
                    self.install(archive)
        self.assertEqual(tree(self.root), before)
        # Código no ar que não é o da 3.7.0.
        original = (self.root / 'static' / 'display-mode.js').read_bytes()
        (self.root / 'static' / 'display-mode.js').write_text('// mudado à mão\n')
        changed = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não é o do pacote 3.7.0.*static/display-mode.js'):
            self.install()
        self.assertEqual(tree(self.root), changed)
        (self.root / 'static' / 'display-mode.js').write_bytes(original)
        # Base fora do esquema da 3.7.0 (sem a marca da migração dela).
        with sqlite3.connect(self.database) as db:
            db.execute("DELETE FROM meta WHERE key='schema_trabalhos'")
        changed = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não está no esquema da 3.7.0.*schema_trabalhos'):
            self.install()
        self.assertEqual(tree(self.root), changed)
        self.assertEqual(list(self.backups.glob('antes-3.8.0-*')), [])

    def test_installing_twice_changes_nothing(self):
        self.install()
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'já está instalada'):
            self.install()
        self.assertEqual(tree(self.root), before)


if __name__ == '__main__':
    unittest.main()
