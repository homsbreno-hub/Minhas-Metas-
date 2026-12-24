"""Pacote e scripts de publicação da versão 3.5.0 (deploy/versao-3.5.0): gerar, instalar sobre a 3.4.0, conferir a migração
de clientes e reverter.

A hospedagem fictícia é o código da 3.4.0 (do commit da main em que ela é gerada, tests/versao_340.py) com uma base criada
por esse mesmo código. O código da 3.5.0 vem do commit dela (tests/versao_350.py): a raiz desta branch já tem a área de
trabalhos e ganhos (issue #29), que é publicação posterior. Pasta temporária, dados fictícios, nada de rede e nenhum acesso
à hospedagem real.
"""
import ast
import importlib
import importlib.util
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
from pathlib import Path
from unittest.mock import patch

import test_deploy_340 as d340  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui
import versao_340
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.5.0'


def _load():
    """Carrega os scripts da 3.5.0 sem misturar com os da 3.4.0, que têm os mesmos nomes de módulo."""
    names = ('arquivos', 'gerar_pacote', 'instalar', 'reverter')
    saved = {name: sys.modules.pop(name) for name in names if name in sys.modules}
    sys.path.insert(0, str(HERE))
    try:
        return [importlib.import_module(name) for name in names]
    finally:
        while str(HERE) in sys.path:
            sys.path.remove(str(HERE))
        for name in names:
            sys.modules.pop(name, None)
        sys.modules.update(saved)


arquivos, gerar_pacote, instalar, reverter = _load()
_spec = importlib.util.spec_from_file_location('reverter_clientes_teste', REPO / 'scripts' / 'reverter_clientes.py')
reverter_clientes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reverter_clientes)

CONFIG = d340.CONFIG
ENV = {**os.environ, 'GIT_AUTHOR_NAME': 'Teste', 'GIT_AUTHOR_EMAIL': 'teste@example.invalid', 'GIT_COMMITTER_NAME': 'Teste',
       'GIT_COMMITTER_EMAIL': 'teste@example.invalid', 'GIT_AUTHOR_DATE': '2026-12-24T12:00:00-03:00', 'GIT_COMMITTER_DATE': '2026-12-24T12:00:00-03:00'}

# Lançamento feito com a 3.5.0 depois da instalação: cliente de projeto por hora e horas (gera linha em entry_terms).
LAUNCH_350 = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
place = store.add_workplace({"name": "Cliente Projeto Fictício", "category": "project", "mode": "hourly", "amount": "80"})
store.apply(store.proposal({"kind": "pending", "date": "2026-12-20", "income_category": "project", "workplace_id": place,
                            "hours": "3:30", "amounts": ["280.00"], "label": "Horas fictícias"}))
print("ok")
'''


def git(folder, *args):
    return subprocess.run(('git', '-C', str(folder)) + args, check=True, env=ENV, capture_output=True).stdout.decode().strip()


def make_repo(folder, change=None, extra=None):
    """Repositório temporário com dois commits: o da 3.4.0 (código do commit da main) e o da 3.5.0 (código do commit da 3.5.0
    e scripts de publicação da raiz)."""
    versao_340.extract(folder, list(versao_340.files_340()) + ['deploy/versao-3.4.0/arquivos.py'])
    git(folder, 'init', '-q')
    git(folder, 'add', '-A')
    git(folder, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', '3.4.0 ficticia')
    sha340 = git(folder, 'rev-parse', 'HEAD')
    for name in arquivos.FILES:
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(versao_350.read(name))
    for name in arquivos.SCRIPT_SOURCES.values():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / name, target)
    if change:
        change(folder)
    for name, content in (extra or {}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(content)
    git(folder, 'add', '-A')
    git(folder, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', '3.5.0 ficticia')
    return folder, sha340


def append(name, text):
    def change(folder):
        with (folder / name).open('a') as code:
            code.write(text)
    return change


def patch_migration(old, new):
    """Altera a migração de clients.py no pacote, para simular uma migração errada."""
    def change(folder):
        source = (folder / 'clients.py').read_text()
        assert old in source
        (folder / 'clients.py').write_text(source.replace(old, new))
    return change


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.lines = []

    def package(self, change=None, name='repo', extra=None):
        repo, sha340 = make_repo(self.tmp / name, change, extra)
        filename, data, manifest = gerar_pacote.build(repo, 'HEAD', sha340)
        path = self.tmp / filename
        path.write_bytes(data)
        return path, data, manifest

    def hosting(self):
        """Árvore como estará no ar: exatamente o pacote 3.4.0, configuração, dados criados pela 3.4.0 e um arquivo fora do pacote."""
        root = self.tmp / 'home' / 'metas'
        versao_340.extract(root)
        (root / 'setup_cloud.py').write_text('# ferramenta da instalação inicial, fora do pacote\n')
        (root / 'config.json').write_text(json.dumps(CONFIG))
        data = root / 'data'
        versao_340.make_base(root, data, CONFIG)
        (data / 'config.json').write_text(json.dumps(CONFIG))
        (data / 'deployment.json').write_text(json.dumps({'origin': 'https://exemplo.test'}))
        (data / 'owner-auth.json').write_text(json.dumps({'salt': bytes(range(16)).hex(), 'iterations': 600000, 'password_hash': '00' * 32}))
        shutil.rmtree(root / '__pycache__', ignore_errors=True)
        return root

    def tree(self, root):
        return {str(p.relative_to(root)): arquivos.sha256(p.read_bytes()) for p in sorted(root.rglob('*'))
                if p.is_file() and '__pycache__' not in p.parts}

    def code_tree(self, root):
        return {k: v for k, v in self.tree(root).items() if not k.startswith('data/')}


class PackageTest(Base):
    def test_package_is_reproducible_and_starts_from_the_340_package(self):
        path, data, manifest = self.package()
        again = gerar_pacote.build(self.tmp / 'repo', 'HEAD', manifest['versao_anterior']['commit'])[1]
        self.assertEqual(arquivos.sha256(again), arquivos.sha256(data))
        with zipfile.ZipFile(path) as package:
            names = set(package.namelist())
            payload = {name[len('payload/'):]: package.read(name) for name in names if name.startswith('payload/')}
            scripts = {name[len('scripts/'):]: package.read(name) for name in names if name.startswith('scripts/')}
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        self.assertEqual(len(payload), 43)
        for name, content in payload.items():
            self.assertEqual(arquivos.sha256(content), manifest['arquivos'][name]['sha256'])
            self.assertEqual(content, versao_350.read(name))
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertEqual(scripts[name], (REPO / source).read_bytes())
        self.assertIn('reverter_clientes.py', scripts)
        # A base publicada é exatamente o manifesto do pacote 3.4.0 gerado pelo gerar_pacote da 3.4.0 no mesmo commit.
        package_340 = d340.gerar_pacote.build(d340.make_repo(self.tmp / 'repo-340'), 'HEAD')[2]
        self.assertEqual(manifest['base_publicada'], {name: item['sha256'] for name, item in package_340['arquivos'].items()})
        self.assertEqual(manifest['versao_anterior']['arquivos'], 42)
        self.assertEqual(set(arquivos.FILES) - set(manifest['base_publicada']), set(arquivos.NEW_FILES))

    def test_commit_of_the_340_is_mandatory_and_checked(self):
        with patch('sys.stderr'):
            with self.assertRaises(SystemExit) as stopped:
                gerar_pacote.main(['--saida', str(self.tmp / 'dist')])
        self.assertEqual(stopped.exception.code, 2)  # argparse: --commit-340 é obrigatório
        repo, sha340 = make_repo(self.tmp / 'repo')
        with self.assertRaisesRegex(SystemExit, 'já tem clients.py: não é o da 3.4.0'):
            gerar_pacote.build(repo, 'HEAD', 'HEAD')
        with self.assertRaisesRegex(SystemExit, 'Arquivos ausentes no commit .*clients.py'):
            gerar_pacote.build(repo, sha340, sha340)  # "3.5.0" sem o código da 3.5.0
        # Um commit que não está na história da 3.5.0 não é a 3.4.0 de que ela parte.
        git(repo, 'checkout', '-q', '--orphan', 'outra')
        git(repo, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', 'outra historia')
        git(repo, 'rm', '-q', '-r', '--cached', 'clients.py')
        git(repo, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', 'sem clients')
        stranger = git(repo, 'rev-parse', 'HEAD')
        git(repo, 'checkout', '-q', '-f', 'master' if 'master' in git(repo, 'branch') else 'main')
        with self.assertRaisesRegex(SystemExit, 'não contém o commit da 3.4.0'):
            gerar_pacote.build(repo, 'HEAD', stranger)

    def test_registered_340_publication_must_match(self):
        repo, sha340 = make_repo(self.tmp / 'repo', extra={'deploy/versao-3.4.0/publicacao.json': json.dumps({'commit': 'abcdef1'})})
        with self.assertRaisesRegex(SystemExit, 'registra o commit abcdef1 e foi informado'):
            gerar_pacote.build(repo, 'HEAD', sha340)
        repo, sha340 = make_repo(self.tmp / 'repo-ok', extra={'deploy/versao-3.4.0/publicacao.json': '{}'})
        with self.assertRaisesRegex(SystemExit, r'registra o commit \(vazio\)'):
            gerar_pacote.build(repo, 'HEAD', sha340)

    def test_list_refuses_paths_outside_the_code(self):
        for name in ('data/metas.sqlite3', 'config.json', 'tests/test_x.py', '.github/workflows/testes.yml', '../wsgi.py', '/etc/passwd',
                     'static/../config.json', 'deploy/versao-3.5.0/instalar.py', 'scripts/reverter_clientes.py', 'owner-auth.json'):
            with self.subTest(name=name):
                self.assertFalse(arquivos.safe_path(name))

    def test_list_covers_every_module_and_file_the_app_loads(self):
        # Sobre o código do commit da 3.5.0: a lista dela não leva a área de trabalhos e ganhos (issue #29).
        tree = versao_350.names()
        source = lambda name: versao_350.read(name).decode()
        local = {name[:-3] for name in tree if '/' not in name and name.endswith('.py')}
        needed, queue = set(), ['wsgi']
        while queue:
            module = queue.pop()
            if module in needed:
                continue
            needed.add(module)
            for node in ast.walk(ast.parse(source(module + '.py'))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
                queue.extend(n.split('.')[0] for n in names if n.split('.')[0] in local)
        self.assertEqual({m + '.py' for m in needed}, set(arquivos.PYTHON_FILES))
        values = lambda name, variable: next(ast.literal_eval(node.value) if isinstance(node.value, ast.Dict) else ast.literal_eval(node.value.generators[0].iter)
                                             for node in ast.parse(source(name)).body
                                             if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', None) == variable)
        served = set(re.findall(r'"/[^"]+":\s*"([^"]+)"', re.search(r'allowed_files = \{[^}]+\}', source('server.py'))[0]))
        served |= {name for name, kind in values('cloud_app.py', 'PUBLIC_ASSETS').values()} | set(values('cloud_app.py', 'CLOUD_ASSETS').values())
        served |= set(values('public_server.py', 'FILES'))
        served |= {'landing.html', 'entrar.html', 'index.html'}
        existing = {name[len('static/'):] for name in tree if name.startswith('static/')}
        self.assertEqual({'static/' + n for n in served & existing}, set(arquivos.STATIC_FILES))

    def test_financial_summary_compares_workplaces_by_the_340_columns(self):
        database = self.tmp / 'base.sqlite3'
        with sqlite3.connect(database) as db:
            db.execute('CREATE TABLE workplaces(id TEXT PRIMARY KEY, name TEXT, mode TEXT, amount_cents INTEGER, commission_divisor INTEGER)')
            db.execute("INSERT INTO workplaces VALUES('a','Bar','fixed',0,NULL)")
            db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)')
        before, schema = arquivos.financial_summary(database), arquivos.schema_summary(database)
        with sqlite3.connect(database) as db:
            db.execute("ALTER TABLE workplaces ADD COLUMN category TEXT NOT NULL DEFAULT 'freelance'")
            db.execute('CREATE TABLE entry_terms(entry_id TEXT PRIMARY KEY, workplace_id TEXT, mode TEXT, rate_cents INTEGER, minutes INTEGER, created_at TEXT)')
            db.execute("INSERT INTO meta VALUES('schema_clientes','1')")
        after, migrated = arquivos.financial_summary(database), arquivos.schema_summary(database)
        self.assertEqual(after, before)
        self.assertEqual(arquivos.migration_problems(before, after, schema, migrated), [])
        with sqlite3.connect(database) as db:
            db.execute("UPDATE workplaces SET amount_cents=100")
        self.assertEqual(arquivos.migration_problems(before, arquivos.financial_summary(database), schema, migrated),
                         ['tabelas financeiras mudaram: workplaces'])


class InstallTest(Base):
    def setUp(self):
        super().setUp()
        self.archive, self.data, self.manifest = self.package()
        self.root = self.hosting()
        self.backups = self.tmp / 'home' / 'backups'
        self.database = self.root / 'data' / 'metas.sqlite3'

    def install(self, archive=None, **extra):
        return instalar.install(archive or self.archive, self.root, self.backups, out=self.lines.append, **extra)

    def open_340(self):
        """Abre a base com o código da 3.4.0 (pasta à parte, do commit), como a hospedagem faria depois da reversão."""
        code = self.tmp / 'codigo-340'
        if not code.exists():
            versao_340.extract(code)
        return versao_340.open_with(code, self.root / 'data', CONFIG)

    def test_install_migrates_a_copy_first_checks_and_reverts(self):
        before_tree = self.tree(self.root)
        before_money = arquivos.financial_summary(self.database)
        shown_340 = self.open_340()
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['integridade']), ('instalado_aguardando_reload', True, 'ok'))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['divergencias_aceitas']), (43, ['clients.py'], []))
        self.assertEqual(receipt['versao_anterior']['commit'], self.manifest['versao_anterior']['commit'])
        migration = receipt['migracao']
        self.assertEqual((migration['coluna_workplaces_category'], migration['entry_terms_linhas'], migration['schema_clientes']),
                         ({'freelance': 3}, 0, '1'))  # RT166, A+ Gastronomia e o bar fictício
        self.assertEqual(migration['esquema_antes'], {'workplaces_category': None, 'clientes': 3, 'entry_terms': None, 'schema_clientes': None})
        self.assertEqual(migration['ensaio']['workplaces_category'], {'freelance': 3})
        migration_backup = Path(migration['backup_antes_clientes'])
        self.assertEqual(migration_backup.parent, (self.root / 'data' / 'backups').resolve())
        self.assertTrue(migration_backup.name.startswith('antes-clientes-'))
        self.assertEqual(arquivos.financial_summary(migration_backup), before_money)
        self.assertEqual(receipt['auxiliares_depois']['meta'], receipt['auxiliares_antes']['meta'] + 1)  # marca schema_clientes
        text = '\n'.join(self.lines)
        for piece in ('Conferências:', 'código no ar antes: 3.4.0', 'coluna workplaces.category criada (3 freelance)',
                      'entry_terms com 0 linha(s)', 'financeiro igual ao de antes', 'Reload', 'reverter_clientes.py'):
            self.assertIn(piece, text)
        for name in arquivos.FILES:
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), self.manifest['arquivos'][name]['sha256'], name)
        after_tree = self.tree(self.root)
        for name in ('config.json', 'setup_cloud.py', 'data/config.json', 'data/deployment.json', 'data/owner-auth.json'):
            self.assertEqual(after_tree[name], before_tree[name])
        self.assertEqual(arquivos.financial_summary(self.database), before_money)
        backup = Path(receipt['backup'])
        self.assertEqual(sorted(p.name for p in backup.iterdir()), ['codigo-anterior.zip', 'metas.sqlite3', 'recibo.json', 'reversao.json'])
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        self.assertFalse(arquivos.migrated(arquivos.schema_summary(backup / 'metas.sqlite3')))  # banco de antes
        # A 3.5.0 abre a base migrada com os mesmos totais e lançamentos.
        self.assertEqual(versao_340.open_with(self.root, self.root / 'data', CONFIG), shown_340)

        # Uso da 3.5.0 depois do Reload: cliente de projeto por hora e um lançamento por horas.
        done = subprocess.run([sys.executable, '-I', '-c', LAUNCH_350, str(self.root), str(self.root / 'data'), json.dumps(CONFIG)],
                              cwd=str(self.root), capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(arquivos.schema_summary(self.database)['entry_terms'], 1)
        used = arquivos.financial_summary(self.database)

        # Reversão do código: clients.py sai, o banco não muda e o script avisa que falta desfazer o esquema.
        database_bytes = self.database.read_bytes()
        result = reverter.revert(backup, out=self.lines.append)
        self.assertEqual((result['removidos'], result['esquema_clientes_a_desfazer']), (['clients.py'], True))
        self.assertEqual(self.database.read_bytes(), database_bytes)
        self.assertEqual(self.code_tree(self.root), {k: v for k, v in before_tree.items() if not k.startswith('data/')})
        self.assertIn('--confirmar', self.lines[-1])
        # O código da 3.4.0 não sobe com a coluna nova: é por isso que o roteiro manda rodar reverter_clientes.py antes de religar.
        with self.assertRaisesRegex(RuntimeError, 'table workplaces has 6 columns but 5 values were supplied'):
            self.open_340()
        reverted = reverter_clientes.revert(self.root / 'data', confirm=True)
        self.assertTrue(reverted['done'])
        self.assertEqual((reverted['project_clients'], reverted['terms_rows']), (['Cliente Projeto Fictício'], 1))
        # Agora a 3.4.0 abre a base: os lançamentos de antes e o feito com a 3.5.0 continuam, com os mesmos valores.
        shown = self.open_340()
        new = [row for row in shown['ledger'] if row not in shown_340['ledger']]
        self.assertEqual([row[1:4] for row in new], [['Cliente Projeto Fictício', 28000, 'pending']])
        self.assertEqual(shown['pending_cents'] - shown_340['pending_cents'], 28000)  # o a receber da meta geral inclui o projeto
        self.assertIn(['Cliente Projeto Fictício', 'hourly', 8000], [row[1:] for row in shown['workplaces']])
        final = arquivos.financial_summary(self.database)
        for table in arquivos.FINANCIAL_TABLES:
            if table != 'entry_terms':
                self.assertEqual(final[table], used[table], table)
        self.assertEqual(final['entry_terms']['linhas'], 0)
        self.assertFalse(arquivos.migrated(arquivos.schema_summary(self.database)))

    def test_code_that_is_not_the_340_stops_before_any_change(self):
        (self.root / 'static' / 'app.js').write_text('// correção feita direto na hospedagem\n')
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, r'não é o do pacote 3\.4\.0 \(commit .*Arquivos: static/app.js\.'):
            self.install()
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse(self.backups.exists())
        receipt = self.install(accept_divergence=True)
        self.assertEqual(receipt['divergencias_aceitas'], ['static/app.js'])

    def test_340_not_published_yet_or_leftover_350_file_stops(self):
        (self.root / 'chat_rules.py').unlink()  # código de antes da 3.4.0
        (self.root / 'clients.py').write_text('# sobra de uma tentativa anterior\n')
        with self.assertRaisesRegex(instalar.InstallError, 'Arquivos: chat_rules.py, clients.py'):
            self.install()
        self.assertFalse(self.backups.exists())

    def test_installing_twice_or_the_wrong_package_changes_nothing(self):
        self.install()
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'já está instalada'):
            self.install()
        archive_340 = self.tmp / 'pacote-340.zip'
        archive_340.write_bytes(d340.gerar_pacote.build(d340.make_repo(self.tmp / 'repo-340'), 'HEAD')[1])
        with self.assertRaisesRegex(instalar.InstallError, 'não corresponde à lista dela'):
            self.install(archive_340)
        self.assertEqual(self.tree(self.root), before)

    def test_damaged_package_changes_nothing(self):
        broken = self.tmp / 'danificado.zip'
        with zipfile.ZipFile(self.archive) as source, zipfile.ZipFile(broken, 'w') as target:
            for item in source.infolist():
                content = source.read(item)
                target.writestr(item, content + b'#' if item.filename == 'payload/clients.py' else content)
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'Conteúdo inválido no pacote: clients.py'):
            self.install(broken)
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse(self.backups.exists())

    def test_wrong_migrations_are_caught_in_the_trial(self):
        alter = "db.execute('ALTER TABLE workplaces ADD COLUMN ' + CATEGORY_COLUMN)"
        cases = (
            ('dinheiro', alter + "\n            db.execute('UPDATE ledger SET amount_cents=amount_cents+1')",
             'tabelas financeiras mudaram: ledger, ledger_por_situacao'),
            ('tipo', alter + "\n            db.execute(\"UPDATE workplaces SET category='project'\")", 'não ficaram todos como freelance'),
            ('valor', alter + "\n            db.execute('UPDATE workplaces SET amount_cents=amount_cents+1')", 'tabelas financeiras mudaram: workplaces'),
        )
        before = self.tree(self.root)
        for name, replacement, message in cases:
            with self.subTest(case=name):
                archive = self.package(patch_migration(alter, replacement), 'repo-' + name)[0]
                with self.assertRaisesRegex(instalar.InstallError, 'No ensaio, a migração não passou nas conferências: .*' + message):
                    self.install(archive)
                self.assertEqual(self.tree(self.root), before)
        terms = "db.execute(ENTRY_TERMS)"
        archive = self.package(patch_migration(terms, terms + "\n        db.execute(\"INSERT INTO entry_terms SELECT id,'rt166','hourly',2200,60,'x' FROM ledger LIMIT 1\")"),
                               'repo-termos')[0]
        with self.assertRaisesRegex(instalar.InstallError, r'entry_terms ganhou 1 linha\(s\) na migração'):
            self.install(archive)
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse(arquivos.migrated(arquivos.schema_summary(self.database)))
        for backup in self.backups.iterdir():
            self.assertFalse((backup / 'conferencia').exists())  # a cópia com dados não fica para trás

    def test_new_code_that_cannot_open_the_base_is_caught_in_the_trial(self):
        archive = self.package(append('domain.py', '\nraise RuntimeError("falha simulada na abertura")\n'), 'repo-quebrado')[0]
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não subiu sobre a cópia da base .*falha simulada'):
            self.install(archive)
        self.assertEqual(self.tree(self.root), before)

    def test_failure_on_the_real_base_puts_back_the_code_and_the_schema(self):
        real = instalar.check_migration

        def fail_on_real(data, known, before, schema_before, where):
            report = real(data, known, before, schema_before, where)
            if where == 'base real':
                report['problemas'].append('falha simulada na base real')
            return report

        shown_340 = self.open_340()
        before = self.code_tree(self.root)
        with patch.object(instalar, 'check_migration', side_effect=fail_on_real):
            with self.assertRaisesRegex(instalar.InstallError, 'falha simulada na base real.*código anterior foi restaurado'):
                self.install()
        self.assertEqual(self.code_tree(self.root), before)
        self.assertTrue(any('O esquema de clientes foi desfeito na base real' in line for line in self.lines))
        self.assertFalse(arquivos.migrated(arquivos.schema_summary(self.database)))
        self.assertEqual(self.open_340(), shown_340)  # o site segue na 3.4.0 e abre a base no próximo Reload

    def test_busy_database_stops_before_any_change(self):
        before = self.code_tree(self.root)
        holder = sqlite3.connect(self.database, isolation_level=None)
        self.addCleanup(holder.close)
        holder.execute('BEGIN IMMEDIATE')
        with patch.object(instalar.sqlite3, 'connect', side_effect=lambda *a, **k: sqlite3.Connection(*a, **{**k, 'timeout': 0.2})):
            with self.assertRaisesRegex(instalar.InstallError, 'O banco está ocupado'):
                self.install()
        holder.execute('ROLLBACK')
        self.assertEqual(self.code_tree(self.root), before)

    def test_revert_stops_when_code_changed_after_the_install(self):
        backup = Path(self.install()['backup'])
        (self.root / 'static' / 'app.js').write_text('// correção feita direto na hospedagem\n')
        with self.assertRaisesRegex(reverter.RevertError, 'mudaram depois da instalação e a reversão apagaria a mudança: static/app.js'):
            reverter.revert(backup, out=self.lines.append)
        self.assertTrue((self.root / 'clients.py').exists())
        result = reverter.revert(backup, force=True, out=self.lines.append)
        self.assertEqual(result['alterados_depois_da_instalacao'], ['static/app.js'])
        self.assertEqual((self.root / 'static' / 'app.js').read_bytes(), versao_340.read('static/app.js'))

    def test_command_line_runs_from_the_extracted_package(self):
        # Como no console: extrai o pacote e roda scripts/instalar.py, scripts/reverter.py e scripts/reverter_clientes.py.
        staging = self.tmp / 'home' / 'deploy-3.5.0'
        with zipfile.ZipFile(self.archive) as package:
            package.extractall(staging)
        run = lambda *args: subprocess.run([sys.executable, '-I', *map(str, args)], capture_output=True, text=True, timeout=300)
        shown_340 = self.open_340()
        done = run(staging / 'scripts' / 'instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['migracao']['entry_terms_linhas']), ('instalado_aguardando_reload', 0))
        done = run(staging / 'scripts' / 'reverter.py', receipt['backup'])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('"esquema_clientes_a_desfazer": true', done.stdout)
        done = run(staging / 'scripts' / 'reverter_clientes.py', self.root / 'data')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('Nada foi alterado', done.stdout)
        done = run(staging / 'scripts' / 'reverter_clientes.py', self.root / 'data', '--confirmar')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('Esquema revertido', done.stdout)
        self.assertEqual(self.open_340(), shown_340)


if __name__ == '__main__':
    unittest.main()
