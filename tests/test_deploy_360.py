"""Pacote e scripts de publicação da versão 3.6.0 (deploy/versao-3.6.0): gerar, instalar sobre a 3.5.0 publicada, conferir
que a abertura não migra o banco e reverter o código.

A hospedagem fictícia imita /home/Behoms/metas numa pasta temporária: código da 3.5.0 publicada (do commit registrado,
tests/versao_350.py) e uma base criada por esse mesmo código, com dados fictícios. Nada de rede e nenhum acesso à
hospedagem real.
"""
import ast
import errno
import importlib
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

import test_deploy_340 as d340  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui
import test_deploy_350 as d350
import versao_340
import versao_350
import versao_360

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.6.0'


def _load():
    """Carrega os scripts da 3.6.0 sem misturar com os das versões anteriores, que têm os mesmos nomes de módulo."""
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

CONFIG = d340.CONFIG
ENV = d350.ENV
RECORD_350 = 'deploy/versao-3.5.0/publicacao.json'
# Mudança fictícia nos dois arquivos da issue #30, para o pacote ter o que trocar mesmo antes de ela entrar na main.
MARKS = {'static/display-mode.css': '\n/* 3.6.0 fictícia: Início no computador */\n',
         'static/display-mode.js': '\n// 3.6.0 fictícia: Início no computador\n'}

# Lançamento feito com a 3.6.0 depois da instalação (recebimento de freelance).
LAUNCH = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
store.apply(store.proposal({"kind": "payment", "source": "Bar Fictício", "amounts": ["75"], "date": "2026-12-19",
                            "label": "Depois da 3.6.0", "income_category": "freelance"}))
print("ok")
'''


# Com a 3.6.0: R$ 80 da RT166 lançados antes do turno de 03/12 (10h–15h) e o encerramento com "Sim": a base fica com 80 e a diferença,
# ligada ao turno (shift_id), com o resto. Depois da reversão, a 3.5.0 inclui uma comanda tardia nesse turno.
JOB_ACCOUNT_360 = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
import domain
from domain import SameJobQuestion, Store
domain.today = lambda: "2026-12-03"
store = Store(data, copy.deepcopy(config))
def answer(card):
    try:
        return store.apply(card)
    except SameJobQuestion as asked:
        return store.apply(card, same_job=True, same_job_entry=asked.question["entry_id"], same_job_token=asked.question["token"])
answer(store.proposal({"kind": "payment", "source": "RT166", "amounts": ["80"], "date": "2026-12-02", "work_date": "2026-12-03",
                       "label": "Lançado antes", "income_category": "freelance"}))
store.apply(store.proposal({"kind": "start", "date": "2026-12-03", "start_time": "10:00", "workplace_id": "rt166"}))
answer(store.proposal({"kind": "close", "date": "2026-12-03", "end_time": "15:00", "payment_date": "2026-12-20"}))
rows = [r for r in store.snapshot("2026-12-20")["ledger"] if r["source"] == "RT166" and r.get("work_on") == "2026-12-03" and r["status"] != "cancelled"]
print(json.dumps({"shift": next(r["shift_id"] for r in rows if r.get("shift_id")), "rows": sorted([r["status"], r["amount_cents"]] for r in rows)}))
'''

# Com a 3.5.0, depois da reversão: comanda tardia de R$ 330 no turno encerrado pela 3.6.0.
LATE_TICKET_350 = r'''
import copy, json, sys
from pathlib import Path
code, data, config, shift = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3]), sys.argv[4]
sys.path.insert(0, str(code))
import domain
from domain import Store
domain.today = lambda: "2026-12-03"
store = Store(data, copy.deepcopy(config))
store.apply(store.proposal({"kind": "tickets", "shift_id": shift, "amounts": ["330"], "ticket_times": ["14:00"]}))
rows = [r for r in store.snapshot("2026-12-20")["ledger"] if r["source"] == "RT166" and r["status"] != "cancelled" and r["amount_cents"] in (8000, 3000, 12000)]
print(json.dumps(sorted([r["status"], r["amount_cents"]] for r in rows)))
'''


# Instalador do pacote extraído que recebe SIGTERM (sem tratamento: o processo morre na hora, como com o console fechado)
# quando a aplicação nova vai subir sobre a base real, depois da troca dos arquivos.
DIE_IN_FINAL_CHECK = r'''
import os, signal, sys
from pathlib import Path
scripts, archive, root, backups = map(Path, sys.argv[1:5])
sys.path.insert(0, str(scripts))
import instalar
real = instalar.run_startup
def dying(python, code):
    if Path(code).resolve() == root.resolve():
        os.kill(os.getpid(), signal.SIGTERM)
    return real(python, code)
instalar.run_startup = dying
instalar.install(archive, root, backups)
'''


def git(folder, *args):
    return d350.git(folder, *args)


def simulate_30(folder):
    for name, mark in MARKS.items():
        with (folder / name).open('a') as code:
            code.write(mark)


def make_repo(folder, change=simulate_30, record=True, code_350=False):
    """Repositório temporário com dois commits: o da 3.5.0 (código do commit publicado) e o da 3.6.0.

    No da 3.6.0 vão o código atual (ou o da 3.5.0, com ``code_350``), os scripts, a mudança fictícia da #30 e o registro da
    publicação da 3.5.0 apontando para o primeiro commit (``record`` True), outro conteúdo (dict) ou nenhum (None).
    """
    versao_350.extract(folder, list(versao_350.files_350()) + [versao_350.LIST_350])
    git(folder, 'init', '-q')
    git(folder, 'add', '-A')
    git(folder, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', '3.5.0 ficticia')
    sha350 = git(folder, 'rev-parse', 'HEAD')
    if code_350:
        versao_350.extract(folder, arquivos.FILES)
    else:
        # Código da 3.6.0 do commit dela (tests/versao_360.py): a raiz já tem a área de trabalhos e ganhos (issue #29, 3.7.0).
        for name in arquivos.FILES:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(versao_360.read(name))
    for name in arquivos.SCRIPT_SOURCES.values():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / name, folder / name)
    if change:
        change(folder)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.5.0', 'commit': sha350, 'package_sha256': 'f' * 64}
        (folder / RECORD_350).write_text(json.dumps(content))
    git(folder, 'add', '-A')
    git(folder, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', '3.6.0 ficticia')
    return folder, sha350


def append(name, text):
    def change(folder):
        simulate_30(folder)
        with (folder / name).open('a') as code:
            code.write(text)
    return change


def on_open(statement):
    """wsgi.py que, depois de abrir a aplicação, mexe na base: simula uma versão com migração ou efeito inesperado."""
    return append('wsgi.py', '\nimport sqlite3 as _teste\n_base = _teste.connect(str(DATA / "metas.sqlite3"))\n'
                             f'_base.executescript({statement!r})\n_base.commit()\n_base.close()\n')


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.lines = []

    def package(self, change=simulate_30, name='repo'):
        repo, sha350 = make_repo(self.tmp / name, change)
        filename, data, manifest = gerar_pacote.build(repo, 'HEAD', sha350)
        path = self.tmp / filename
        path.write_bytes(data)
        return path, data, manifest

    def hosting(self):
        """Árvore como está no ar: exatamente o pacote 3.5.0, configuração, dados criados pela 3.5.0 e um arquivo fora do pacote."""
        root = self.tmp / 'home' / 'Behoms' / 'metas'
        versao_350.extract(root)
        (root / 'setup_cloud.py').write_text('# ferramenta da instalação inicial, fora do pacote\n')
        (root / 'config.json').write_text(json.dumps(CONFIG))
        data = root / 'data'
        versao_350.make_base(root, data, CONFIG)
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
    def test_package_is_reproducible_and_starts_from_the_published_350(self):
        path, data, manifest = self.package()
        again = gerar_pacote.build(self.tmp / 'repo', 'HEAD', manifest['versao_anterior']['commit'])[1]
        self.assertEqual(arquivos.sha256(again), arquivos.sha256(data))
        with zipfile.ZipFile(path) as package:
            names = set(package.namelist())
            payload = {name[len('payload/'):]: package.read(name) for name in names if name.startswith('payload/')}
            scripts = {name[len('scripts/'):]: package.read(name) for name in names if name.startswith('scripts/')}
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        self.assertEqual(len(payload), len(arquivos.FILES))
        self.assertEqual(set(scripts), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name, content in payload.items():
            self.assertEqual(arquivos.sha256(content), manifest['arquivos'][name]['sha256'])
            self.assertEqual(content, versao_360.read(name) + MARKS.get(name, '').encode())
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertEqual(scripts[name], (REPO / source).read_bytes())
        # A base publicada é exatamente o manifesto do pacote 3.5.0 que o gerar_pacote da 3.5.0 gera do commit publicado.
        package_350 = d350.gerar_pacote.build(REPO, versao_350.COMMIT_350, versao_340.COMMIT_340)[2]
        self.assertEqual(manifest['base_publicada'], {name: item['sha256'] for name, item in package_350['arquivos'].items()})
        self.assertEqual(package_350['commit'], versao_350.commit())
        self.assertEqual(manifest['versao_anterior']['arquivos'], 43)
        self.assertEqual(set(arquivos.FILES) - set(manifest['base_publicada']), set(arquivos.NEW_FILES))
        # Só muda o que difere do código publicado; os dois arquivos da #30 sempre estão entre eles.
        expected = sorted(name for name in arquivos.FILES if manifest['base_publicada'].get(name) != manifest['arquivos'][name]['sha256'])
        self.assertEqual(manifest['alterados'], expected)
        self.assertTrue(set(MARKS) <= set(manifest['alterados']))

    def test_real_record_points_to_the_commit_the_tests_use(self):
        record = json.loads((REPO / RECORD_350).read_text())
        self.assertEqual((record['version'], record['commit']), ('3.5.0', versao_350.commit()))

    def test_commit_of_the_350_is_mandatory_and_checked(self):
        with patch('sys.stderr'):
            with self.assertRaises(SystemExit) as stopped:
                gerar_pacote.main(['--saida', str(self.tmp / 'dist')])
        self.assertEqual(stopped.exception.code, 2)  # argparse: --commit-350 é obrigatório
        repo, sha350 = make_repo(self.tmp / 'repo')
        with self.assertRaisesRegex(SystemExit, 'já tem deploy/versao-3.6.0/arquivos.py: não é o da 3.5.0'):
            gerar_pacote.build(repo, 'HEAD', 'HEAD')
        # Um commit que não está na história da 3.6.0 não é a 3.5.0 de que ela parte.
        git(repo, 'checkout', '-q', '--orphan', 'outra')
        git(repo, 'rm', '-q', '-r', '--cached', 'deploy/versao-3.6.0')
        git(repo, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', 'outra historia')
        stranger = git(repo, 'rev-parse', 'HEAD')
        git(repo, 'checkout', '-q', '-f', 'master' if 'master' in git(repo, 'branch') else 'main')
        with self.assertRaisesRegex(SystemExit, 'não contém o commit da 3.5.0'):
            gerar_pacote.build(repo, 'HEAD', stranger)
        # No repositório de verdade: a 3.4.0 não é a 3.5.0, e o commit do ensaio (f95ae35, mesmo conteúdo) não é o publicado.
        with self.assertRaisesRegex(SystemExit, 'não tem deploy/versao-3.5.0/arquivos.py: não é o da 3.5.0'):
            gerar_pacote.build(REPO, 'HEAD', versao_340.COMMIT_340)
        with self.assertRaisesRegex(SystemExit, r'registra o commit 4caafd940b07 e foi informado f95ae35'):
            gerar_pacote.build(REPO, 'HEAD', 'f95ae35')
        # O próprio commit publicado não tem a lista da 3.6.0: não serve como commit da 3.6.0.
        with self.assertRaisesRegex(SystemExit, 'Arquivos ausentes no commit 4caafd9: deploy/versao-3.6.0/arquivos.py'):
            gerar_pacote.build(REPO, versao_350.COMMIT_350, versao_350.COMMIT_350)

    def test_list_of_the_working_folder_must_match_the_commit(self):
        # Regressão: o gerador lia a lista da pasta de trabalho e os scripts do commit, sem conferir se eram a mesma.
        def other_list(folder):
            simulate_30(folder)
            with (folder / 'deploy' / 'versao-3.6.0' / 'arquivos.py').open('a') as code:
                code.write("\nPYTHON_FILES = PYTHON_FILES + ('extra.py',)\n")
        repo, sha350 = make_repo(self.tmp / 'repo', change=other_list)
        with self.assertRaisesRegex(SystemExit, r'deploy/versao-3\.6\.0/arquivos\.py da pasta de trabalho é diferente do commit'):
            gerar_pacote.build(repo, 'HEAD', sha350)

    def test_registered_350_publication_is_mandatory_and_must_match(self):
        cases = ((None, 'não tem deploy/versao-3.5.0/publicacao.json'),
                 ({'version': '3.5.0', 'commit': 'abcdef1'}, 'registra o commit abcdef1 e foi informado'),
                 ({'version': '3.5.0'}, r'registra o commit \(vazio\)'),
                 ({'version': '3.4.0', 'commit': 'abcdef1'}, 'registra a versão 3.4.0, não a 3.5.0'))
        for index, (record, message) in enumerate(cases):
            with self.subTest(record=record):
                repo, sha350 = make_repo(self.tmp / f'repo-{index}', record=record)
                with self.assertRaisesRegex(SystemExit, message):
                    gerar_pacote.build(repo, 'HEAD', sha350)

    def test_package_without_changes_since_the_350_is_refused(self):
        repo, sha350 = make_repo(self.tmp / 'repo', change=None, code_350=True)
        with self.assertRaisesRegex(SystemExit, r'Nenhum arquivo do pacote muda em relação à 3\.5\.0.*issue #30'):
            gerar_pacote.build(repo, 'HEAD', sha350)

    def test_list_refuses_paths_outside_the_code(self):
        for name in ('data/metas.sqlite3', 'config.json', 'tests/test_x.py', '.github/workflows/testes.yml', '../wsgi.py', '/etc/passwd',
                     'static/../config.json', 'deploy/versao-3.6.0/instalar.py', 'scripts/reverter_clientes.py', 'owner-auth.json'):
            with self.subTest(name=name):
                self.assertFalse(arquivos.safe_path(name))

    def test_list_covers_every_module_and_file_the_app_loads(self):
        # Sobre o código do commit da 3.6.0 (tests/versao_360.py): a lista dela não leva a área de trabalhos e ganhos (issue #29).
        tree = versao_360.names()
        source = lambda name: versao_360.read(name).decode()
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

    def test_new_files_are_absent_from_the_published_350(self):
        self.assertFalse(set(arquivos.NEW_FILES) & set(versao_350.files_350()))
        self.assertEqual(set(versao_350.files_350()) - set(arquivos.FILES), set())  # nada da 3.5.0 sai sem reversão

    def test_opening_problems_detect_schema_backups_and_money(self):
        database = self.tmp / 'base.sqlite3'
        with sqlite3.connect(database) as db:
            db.execute("CREATE TABLE workplaces(id TEXT PRIMARY KEY, name TEXT, mode TEXT, amount_cents INTEGER, commission_divisor INTEGER, category TEXT)")
            db.execute("INSERT INTO workplaces VALUES('a','Bar','fixed',0,NULL,'freelance')")
            db.execute('CREATE TABLE entry_terms(entry_id TEXT PRIMARY KEY)')
            db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)')
            db.execute("INSERT INTO meta VALUES('schema_clientes','1')")
        before, schema = arquivos.financial_summary(database), arquivos.schema_summary(database)
        self.assertEqual(arquivos.schema_350_problems(schema), [])
        self.assertEqual(arquivos.opening_problems(before, before, schema, schema, set()), [])
        with sqlite3.connect(database) as db:
            db.execute("UPDATE workplaces SET category='project'")  # coluna nova da 3.5.0 também é conferida
            db.execute('CREATE TABLE nova(a)')
            db.execute('CREATE INDEX workplaces_nome ON workplaces(name)')
        after, changed = arquivos.financial_summary(database), arquivos.schema_summary(database)
        self.assertEqual(arquivos.opening_problems(before, after, schema, changed, {'antes-x.sqlite3'}),
                         ['tabelas financeiras mudaram: workplaces', 'o esquema do banco mudou (tabelas novas: nova)',
                          'a abertura da base fez backup (sinal de migração): antes-x.sqlite3'])
        with sqlite3.connect(database) as db:
            db.execute('DROP TABLE nova')
        self.assertEqual(arquivos.opening_problems(after, after, schema, arquivos.schema_summary(database), set()),
                         ['o esquema do banco mudou (colunas, índices ou gatilhos)'])
        with sqlite3.connect(database) as db:
            db.execute('DROP TABLE entry_terms')
            db.execute('DELETE FROM meta')
        self.assertEqual(arquivos.schema_350_problems(arquivos.schema_summary(database)),
                         ['falta a tabela entry_terms', 'falta a marca schema_clientes em meta'])


class InstallTest(Base):
    def setUp(self):
        super().setUp()
        self.archive, self.data, self.manifest = self.package()
        self.root = self.hosting()
        self.backups = self.tmp / 'home' / 'Behoms' / 'backups'
        self.database = self.root / 'data' / 'metas.sqlite3'

    def install(self, archive=None, **extra):
        return instalar.install(archive or self.archive, self.root, self.backups, out=self.lines.append, **extra)

    def open_350(self):
        """Abre a base com o código da 3.5.0 (pasta à parte, do commit publicado), como a hospedagem faria depois da reversão."""
        code = self.tmp / 'codigo-350'
        if not code.exists():
            versao_350.extract(code)
        return versao_350.open_with(code, self.root / 'data', CONFIG)

    def test_rehearsal_350_to_360_and_back(self):
        before_tree = self.tree(self.root)
        before_money = arquivos.financial_summary(self.database)
        before_schema = arquivos.schema_summary(self.database)
        self.assertEqual(arquivos.schema_350_problems(before_schema), [])
        self.assertGreater(before_money['entry_terms']['linhas'], 0)  # condições gravadas pela 3.5.0, inclusive o lançamento por horas
        shown_350 = self.open_350()
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['integridade']),
                         ('instalado_aguardando_reload', True, True, 'ok'))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['divergencias_aceitas']),
                         (len(arquivos.FILES), [], []))
        self.assertEqual(receipt['arquivos_alterados'], self.manifest['alterados'])
        self.assertEqual(receipt['versao_anterior']['commit'], self.manifest['versao_anterior']['commit'])
        self.assertEqual(receipt['esquema']['schema_clientes'], '1')
        self.assertEqual(receipt['auxiliares_depois']['meta'], receipt['auxiliares_antes']['meta'])
        text = '\n'.join(self.lines)
        for piece in ('Conferências:', 'código no ar antes: 3.5.0', 'static/display-mode.css, static/display-mode.js',
                      'esquema igual ao da 3.5.0', 'sem migração', 'financeiro igual ao de antes', 'Reload', 'reverter.py'):
            self.assertIn(piece, text)
        self.assertNotIn('reverter_clientes', text)
        for name in arquivos.FILES:
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), self.manifest['arquivos'][name]['sha256'], name)
        after_tree = self.tree(self.root)
        for name in ('config.json', 'setup_cloud.py', 'data/config.json', 'data/deployment.json', 'data/owner-auth.json'):
            self.assertEqual(after_tree[name], before_tree[name])
        self.assertEqual({k for k in after_tree if k.startswith('data/backups/')}, {k for k in before_tree if k.startswith('data/backups/')})
        self.assertEqual(arquivos.financial_summary(self.database), before_money)
        self.assertEqual(arquivos.schema_summary(self.database), before_schema)
        backup = Path(receipt['backup'])
        self.assertEqual(backup.parent, self.backups.resolve())
        self.assertEqual(sorted(p.name for p in backup.iterdir()), ['codigo-anterior.zip', 'metas.sqlite3', 'recibo.json', 'reversao.json', 'troca-iniciada.json'])
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        self.assertEqual(arquivos.financial_summary(backup / 'metas.sqlite3'), before_money)
        # A 3.6.0 abre a base com os mesmos totais e lançamentos.
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', CONFIG), shown_350)

        # Uso da 3.6.0 depois do Reload: um recebimento.
        done = subprocess.run([sys.executable, '-I', '-c', LAUNCH, str(self.root), str(self.root / 'data'), json.dumps(CONFIG)],
                              cwd=str(self.root), capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr)
        used = arquivos.financial_summary(self.database)
        self.assertEqual(used['ledger']['linhas'], before_money['ledger']['linhas'] + 1)

        # Reversão: só o código volta, o banco não muda um byte e a 3.5.0 abre a base com o lançado na 3.6.0.
        database_bytes = self.database.read_bytes()
        result = reverter.revert(backup, out=self.lines.append)
        self.assertEqual((result['removidos'], result['esquema_igual_ao_de_antes'], result['alterados_depois_da_instalacao']), ([], True, []))
        self.assertEqual(self.database.read_bytes(), database_bytes)
        self.assertEqual(self.code_tree(self.root), {k: v for k, v in before_tree.items() if not k.startswith('data/')})
        self.assertIn('Faça Reload', self.lines[-1])
        shown = self.open_350()
        new = [row for row in shown['ledger'] if row not in shown_350['ledger']]
        self.assertEqual([row[1:4] for row in new], [['Bar Fictício', 7500, 'received']])
        self.assertEqual(shown['received_cents'] - shown_350['received_cents'], 7500)
        self.assertEqual(shown['workplaces'], shown_350['workplaces'])
        self.assertEqual(arquivos.financial_summary(self.database), used)
        # Reversão repetida (por exemplo, depois de uma interrupção) não acusa mudança.
        self.assertEqual(reverter.revert(backup, out=self.lines.append)['alterados_depois_da_instalacao'], [])

    def test_revert_lists_shifts_with_job_account_and_warns_about_tickets(self):
        # Conta do trabalho feita pela 3.6.0 (80 recebidos antes + diferença de 30 = turno de R$ 110). A reversão lista o turno e avisa
        # para não incluir comanda nele com a 3.5.0. O teste documenta por quê: a 3.5.0 grava o total do turno (R$ 120 com a comanda)
        # no lançamento com o vínculo, a diferença, e o trabalho passa a 80 + 120 = R$ 200 em vez de R$ 120.
        receipt = self.install()
        run = lambda script, code, *extra: subprocess.run([sys.executable, '-I', '-c', script, str(code), str(self.root / 'data'), json.dumps(CONFIG), *extra],
                                                          cwd=str(code), capture_output=True, text=True, timeout=300)
        done = run(JOB_ACCOUNT_360, self.root)
        self.assertEqual(done.returncode, 0, done.stderr)
        made = json.loads(done.stdout)
        self.assertEqual(made['rows'], [['pending', 3000], ['received', 8000]])
        result = reverter.revert(Path(receipt['backup']), out=self.lines.append)
        self.assertEqual([(item['turno'], item['dia'], item['cliente']) for item in result['turnos_com_conta_do_trabalho']], [(made['shift'], '2026-12-03', 'RT166')])
        self.assertIn('não inclua nem cancele comanda nesses turnos', self.lines[-1])
        self.assertIn('03/12 (RT166)', self.lines[-1])
        code = self.tmp / 'codigo-350'
        versao_350.extract(code)
        done = run(LATE_TICKET_350, code, made['shift'])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [['pending', 12000], ['received', 8000]])  # 80 + 120 = 200: o risco do aviso

    def test_code_that_is_not_the_350_stops_before_any_change(self):
        (self.root / 'static' / 'app.js').write_text('// correção feita direto na hospedagem\n')
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, r'não é o do pacote 3\.5\.0 \(commit .*Arquivos: static/app.js\.'):
            self.install()
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse(self.backups.exists())
        receipt = self.install(accept_divergence=True)
        self.assertEqual(receipt['divergencias_aceitas'], ['static/app.js'])
        # Regressão: a reversão dizia "Código da 3.5.0 restaurado", mas volta o código de antes, com a divergência.
        result = reverter.revert(Path(receipt['backup']), out=self.lines.append)
        self.assertIn('static/app.js', result['codigo_restaurado'])
        self.assertIn('Código de antes da instalação restaurado (não era o do pacote 3.5.0; diferentes: static/app.js)', self.lines[-1])
        self.assertNotIn('Código da 3.5.0', self.lines[-1])
        self.assertEqual(self.tree(self.root)['static/app.js'], before['static/app.js'])

    def test_350_not_published_yet_stops(self):
        (self.root / 'clients.py').unlink()  # código de antes da 3.5.0
        with self.assertRaisesRegex(instalar.InstallError, 'Arquivos: clients.py'):
            self.install()
        self.assertFalse(self.backups.exists())

    def test_base_outside_the_350_schema_stops(self):
        with sqlite3.connect(self.database) as db:
            db.execute("DELETE FROM meta WHERE key='schema_clientes'")
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não está no esquema da 3.5.0 .*falta a marca schema_clientes'):
            self.install()
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse(self.backups.exists())

    def test_installing_twice_or_the_wrong_package_changes_nothing(self):
        self.install()
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'já está instalada'):
            self.install()
        archive_350 = self.tmp / 'pacote-350.zip'
        archive_350.write_bytes(d350.gerar_pacote.build(REPO, versao_350.COMMIT_350, versao_340.COMMIT_340)[1])
        with self.assertRaisesRegex(instalar.InstallError, 'não corresponde à lista dela'):
            self.install(archive_350)
        self.assertEqual(self.tree(self.root), before)

    def test_damaged_package_changes_nothing(self):
        broken = self.tmp / 'danificado.zip'
        with zipfile.ZipFile(self.archive) as source, zipfile.ZipFile(broken, 'w') as target:
            for item in source.infolist():
                content = source.read(item)
                target.writestr(item, content + b'#' if item.filename == 'payload/static/display-mode.js' else content)
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'Conteúdo inválido no pacote: static/display-mode.js'):
            self.install(broken)
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse(self.backups.exists())

    def test_unexpected_changes_on_opening_are_caught_in_the_trial(self):
        cases = (
            ('dinheiro', 'UPDATE ledger SET amount_cents=amount_cents+1;', 'tabelas financeiras mudaram: ledger, ledger_por_situacao'),
            ('cliente', "UPDATE workplaces SET category='project';", 'tabelas financeiras mudaram: workplaces'),
            ('condicoes', 'DELETE FROM entry_terms;', 'tabelas financeiras mudaram: entry_terms'),
            ('esquema', 'ALTER TABLE ledger ADD COLUMN extra TEXT;', 'o esquema do banco mudou'),
            ('tabela', 'CREATE TABLE migracao_nova(a);', r'o esquema do banco mudou \(tabelas novas: migracao_nova\)'),
        )
        before = self.tree(self.root)
        for name, statement, message in cases:
            with self.subTest(case=name):
                archive = self.package(on_open(statement), 'repo-' + name)[0]
                with self.assertRaisesRegex(instalar.InstallError, 'No ensaio, a abertura da base pela versão nova não passou nas conferências: .*' + message):
                    self.install(archive)
                self.assertEqual(self.tree(self.root), before)
        backup_on_open = append('wsgi.py', '\n(DATA / "backups").mkdir(exist_ok=True)\n(DATA / "backups" / "antes-migracao-teste.sqlite3").write_bytes(b"")\n')
        archive = self.package(backup_on_open, 'repo-backup')[0]
        with self.assertRaisesRegex(instalar.InstallError, r'fez backup \(sinal de migração\): antes-migracao-teste.sqlite3'):
            self.install(archive)
        self.assertEqual(self.tree(self.root), before)
        for backup in self.backups.iterdir():
            self.assertFalse((backup / 'conferencia').exists())  # a cópia com dados não fica para trás

    def test_new_code_that_cannot_open_the_base_is_caught_in_the_trial(self):
        archive = self.package(append('domain.py', '\nraise RuntimeError("falha simulada na abertura")\n'), 'repo-quebrado')[0]
        before = self.tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não subiu sobre a cópia da base .*falha simulada'):
            self.install(archive)
        self.assertEqual(self.tree(self.root), before)

    def test_failure_on_the_real_base_puts_back_the_code(self):
        real = instalar.check_opening

        def fail_on_real(data, known, before, schema_before, where):
            report = real(data, known, before, schema_before, where)
            if where == 'base real':
                report['problemas'].append('falha simulada na base real')
            return report

        shown_350 = self.open_350()
        before = self.code_tree(self.root)
        with patch.object(instalar, 'check_opening', side_effect=fail_on_real):
            with self.assertRaisesRegex(instalar.InstallError, 'falha simulada na base real.*código anterior foi restaurado.*NÃO faça Reload'):
                self.install()
        self.assertEqual(self.code_tree(self.root), before)
        self.assertEqual(self.open_350(), shown_350)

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
        self.assertEqual((self.root / 'static' / 'display-mode.css').read_bytes(), self.archive_file('static/display-mode.css'))
        result = reverter.revert(backup, force=True, out=self.lines.append)
        self.assertEqual(result['alterados_depois_da_instalacao'], ['static/app.js'])
        self.assertEqual((self.root / 'static' / 'app.js').read_bytes(), versao_350.read('static/app.js'))
        self.assertEqual((self.root / 'static' / 'display-mode.css').read_bytes(), versao_350.read('static/display-mode.css'))

    def archive_file(self, name):
        with zipfile.ZipFile(self.archive) as package:
            return package.read('payload/' + name)

    def test_disk_full_during_the_swap_reports_mixed_code_and_points_to_the_revert(self):
        # Regressão: com o disco cheio a partir da 20ª gravação na raiz, a volta automática também falhava, parava no primeiro
        # erro e a mensagem dizia "o código anterior foi restaurado" com static/display-mode.css ainda na 3.6.0.
        before = self.code_tree(self.root)
        real_write, root, writes = instalar.atomic_write, self.root.resolve(), []

        def disk_full(path, data):
            if root in Path(path).resolve().parents:
                writes.append(path)
                if len(writes) >= 20:
                    raise OSError(errno.ENOSPC, 'No space left on device')
            return real_write(path, data)

        with patch.object(instalar, 'atomic_write', side_effect=disk_full):
            with self.assertRaises(instalar.InstallError) as stopped:
                self.install()
        first19 = arquivos.FILES[:19]
        mixed = [n for n in first19 if self.manifest['arquivos'][n]['sha256'] != self.manifest['base_publicada'][n]]
        self.assertIn('static/display-mode.css', mixed)
        message = str(stopped.exception)
        self.assertRegex(message, r'NÃO pôde ser restaurado: o código no ar está misturado\. Ainda na versão 3\.6\.0: '
                                  + re.escape(', '.join(sorted(mixed))) + r'\. NÃO faça Reload.*reverter\.py')
        self.assertIn('No space left on device', message)
        self.assertNotIn('foi restaurado e', message)
        backup = next(self.backups.iterdir()).resolve()
        self.assertIn(str(backup), message)
        self.assertTrue((backup / instalar.INSTALL_MARKER).is_file())
        self.assertEqual((self.root / 'static' / 'display-mode.css').read_bytes(), self.archive_file('static/display-mode.css'))
        self.assertFalse(list(self.root.rglob('*.instalar-tmp')))
        # Rodar de novo não sugere --aceitar-divergencia (que guardaria o código misturado como "anterior"): aponta o backup.
        for accept in (False, True):
            with self.assertRaisesRegex(instalar.InstallError, r'instalação da 3\.6\.0 interrompida em ' + re.escape(str(backup))
                                        + r'.*já iguais aos deste pacote: .*static/display-mode\.css.*reverter\.py') as again:
                self.install(accept_divergence=accept)
            self.assertNotIn('--aceitar-divergencia', str(again.exception))
        self.assertEqual(len(list(self.backups.iterdir())), 1)
        # Com espaço de novo, o reverter.py indicado devolve a 3.5.0 inteira e a instalação passa.
        reverter.revert(backup, out=self.lines.append)
        self.assertEqual(self.code_tree(self.root), before)
        self.assertFalse((backup / instalar.INSTALL_MARKER).exists())
        self.assertEqual(self.install()['status'], 'instalado_aguardando_reload')

    def test_restore_that_works_still_says_restored(self):
        before = self.code_tree(self.root)
        real_write, root, writes = instalar.atomic_write, self.root.resolve(), []

        def one_failure(path, data):
            if root in Path(path).resolve().parents:
                writes.append(path)
                if len(writes) == 20:
                    raise OSError(errno.EIO, 'falha simulada de gravação')
            return real_write(path, data)

        with patch.object(instalar, 'atomic_write', side_effect=one_failure):
            with self.assertRaisesRegex(instalar.InstallError, r'^OSError: \[Errno \d+\] falha simulada de gravação\. O código anterior foi '
                                        r'restaurado e conferido arquivo a arquivo\. O site segue na versão anterior\.'):
                self.install()
        self.assertEqual(self.code_tree(self.root), before)
        self.assertFalse((next(self.backups.iterdir()) / instalar.INSTALL_MARKER).exists())

    def failing_root_writes(self, should_fail):
        """atomic_write que falha com ENOSPC quando ``should_fail(n)``; n conta só as gravações na raiz da aplicação."""
        real_write, root, count = instalar.atomic_write, self.root.resolve(), [0]

        def write(path, data):
            if root in Path(path).resolve().parents:
                count[0] += 1
                if should_fail(count[0]):
                    raise OSError(errno.ENOSPC, 'No space left on device')
            return real_write(path, data)
        return patch.object(instalar, 'atomic_write', side_effect=write)

    def assert_mixed_message(self, message, cause):
        """Mensagem de código misturado: só a causa e o que aconteceu, inteira (sem corte), com o comando de reversão."""
        backup = next(self.backups.iterdir()).resolve()
        self.assertTrue(message.startswith(f'A instalação parou ({cause}) e o código anterior NÃO pôde ser restaurado'), message)
        self.assertNotIn('foi restaurado', message)
        self.assertTrue(message.endswith(f'reverter.py" "{backup}".') or f'reverter.py" "{backup}". A base real' in message, message)
        return backup

    def test_startup_failure_with_disk_full_does_not_claim_restored(self):
        # Regressão: a causa já trazia "O código anterior foi restaurado" e a volta falhava; a mensagem misturava as duas.
        real_startup, full = instalar.run_startup, []

        def startup(python, code):
            if Path(code).resolve() == self.root.resolve():
                full.append(True)
                return 'sqlite3.OperationalError: database or disk is full'
            return real_startup(python, code)
        with patch.object(instalar, 'run_startup', side_effect=startup), self.failing_root_writes(lambda n: bool(full)):
            with self.assertRaises(instalar.InstallError) as stopped:
                self.install()
        self.assert_mixed_message(str(stopped.exception),
                                  'A aplicação nova não subiu sobre a base real (sqlite3.OperationalError: database or disk is full)')

    def test_written_file_mismatch_with_disk_full_does_not_claim_restored(self):
        total, corrupted = len(arquivos.FILES), []
        real_write = instalar.atomic_write

        def corrupt(path, data):
            if Path(path).name == 'display-mode.js' and not corrupted and self.root.resolve() in Path(path).resolve().parents:
                corrupted.append(True)
                data = data + b'#'
            return real_write(path, data)
        with patch.object(instalar, 'atomic_write', side_effect=corrupt):
            with self.failing_root_writes(lambda n: n > total):
                with self.assertRaises(instalar.InstallError) as stopped:
                    self.install()
        self.assert_mixed_message(str(stopped.exception), 'Arquivo gravado não corresponde ao pacote: static/display-mode.js')

    def test_system_error_after_the_final_check_keeps_the_marker(self):
        # Regressão: disco cheio ao gravar recibo.json caía na mensagem genérica "o código anterior foi restaurado".
        real_write_text = Path.write_text

        def write_text(path, *args, **kwargs):
            if path.name == 'recibo.json':
                raise OSError(errno.ENOSPC, 'No space left on device')
            return real_write_text(path, *args, **kwargs)
        with patch.object(Path, 'write_text', write_text):
            with self.assertRaises(SystemExit) as stopped, patch('sys.stdout', new=io.StringIO()):
                instalar.main([str(self.archive), '--raiz', str(self.root), '--backups', str(self.backups)])
        message = str(stopped.exception.code)
        backup = next(self.backups.iterdir()).resolve()
        self.assertRegex(message, r'Erro do sistema depois da troca dos arquivos \(OSError: .*No space left on device\)\. O código no ar '
                                  r'é o da 3\.6\.0, sem a conferência final concluída: NÃO faça Reload\. .*mesmo comando de novo.*reverter\.py')
        self.assertIn(str(backup), message)
        self.assertNotIn('restaurado', message)
        self.assertTrue((backup / instalar.INSTALL_MARKER).is_file())
        receipt = self.install()  # com espaço, o mesmo comando refaz a conferência final
        self.assertEqual((receipt['status'], receipt['conferencia_final_retomada']), ('instalado_aguardando_reload', True))

    def test_system_error_before_the_swap_does_not_claim_restored(self):
        with patch.object(instalar, 'database_backup', side_effect=OSError(errno.ENOSPC, 'No space left on device')):
            with self.assertRaises(SystemExit) as stopped, patch('sys.stdout', new=io.StringIO()):
                instalar.main([str(self.archive), '--raiz', str(self.root), '--backups', str(self.backups)])
        message = str(stopped.exception.code)
        self.assertIn('Instalação interrompida por erro do sistema (OSError: [Errno 28] No space left on device)', message)
        self.assertIn('rode o mesmo comando de novo', message)
        self.assertNotIn('restaurado', message)

    def test_atomic_write_leaves_no_temporary_file_behind(self):
        target = self.tmp / 'arquivo.txt'
        with patch.object(instalar.os, 'replace', side_effect=OSError(errno.ENOSPC, 'No space left on device')):
            with self.assertRaises(OSError):
                instalar.atomic_write(target, b'conteudo')
        self.assertEqual(list(self.tmp.glob('arquivo.txt*')), [])

    def test_failure_before_the_swap_leaves_no_orphan_copy_of_the_database(self):
        """#59: uma falha no backup ou no ensaio deixava a cópia do banco desta tentativa (dados privados) ocupando o disco."""
        real_copy = shutil.copy2

        def disk_full_on_the_trial_copy(source, target, *args, **kwargs):
            # A segunda cópia do banco (a do ensaio) é a que enche o disco: o backup já está gravado.
            if Path(target).name == 'metas.sqlite3' and 'conferencia' in Path(target).parts:
                Path(target).write_bytes(Path(source).read_bytes()[:4096])
                raise OSError(errno.ENOSPC, 'No space left on device')
            return real_copy(source, target, *args, **kwargs)

        real_backup = instalar.database_backup

        def disk_full_in_the_backup(database, target):
            target.write_bytes(self.database.read_bytes()[:4096])  # cópia pela metade
            raise OSError(errno.ENOSPC, 'No space left on device')

        broken = self.package(append('domain.py', '\nraise RuntimeError("falha simulada na abertura")\n'), 'repo-quebrado')[0]
        cases = (
            ('cópia do ensaio', patch.object(instalar.shutil, 'copy2', side_effect=disk_full_on_the_trial_copy), None, OSError),
            ('backup do banco', patch.object(instalar, 'database_backup', side_effect=disk_full_in_the_backup), None, OSError),
            ('abertura no ensaio', patch.object(instalar, 'database_backup', side_effect=real_backup), broken, instalar.InstallError),
        )
        before = self.tree(self.root)
        for name, failure, archive, kind in cases:
            with self.subTest(falha=name):
                self.lines.clear()
                with failure, self.assertRaises(kind) as stopped:
                    self.install(archive)
                said = str(stopped.exception) + ' ' + ' '.join(self.lines)
                self.assertIn('A cópia do banco feita para esta tentativa foi apagada.', said)
                self.assertEqual(self.tree(self.root), before)
                self.assertEqual(list(self.backups.iterdir()), [], 'nenhuma cópia do banco pode ficar órfã')
        # Com o disco liberado, o mesmo comando instala, e só a pasta desta instalação fica.
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        self.assertEqual([p.resolve() for p in self.backups.iterdir()], [Path(receipt['backup'])])

    def test_busy_database_says_nothing_about_a_copy_it_never_made(self):
        holder = sqlite3.connect(self.database, isolation_level=None)
        self.addCleanup(holder.close)
        holder.execute('BEGIN IMMEDIATE')
        with patch.object(instalar.sqlite3, 'connect', side_effect=lambda *a, **k: sqlite3.Connection(*a, **{**k, 'timeout': 0.2})):
            with self.assertRaises(instalar.InstallError) as stopped:
                self.install()
        holder.execute('ROLLBACK')
        self.assertNotIn('cópia do banco', str(stopped.exception))
        self.assertEqual(list(self.backups.iterdir()), [])

    def test_attempts_killed_before_the_swap_are_removed_by_the_next_run(self):
        """Console fechado no backup, no ensaio ou logo depois dele: a pasta da tentativa, com a cópia do banco, ficava para sempre."""
        def attempt(stamp, *names, partial=False):
            folder = self.backups / f'antes-3.6.0-20261224T{stamp}000000Z'
            folder.mkdir(parents=True)
            for name in names:
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                if name.endswith('metas.sqlite3'):
                    shutil.copy2(self.database, folder / name)
                else:
                    (folder / name).write_text('{}')
            if partial:
                (folder / 'metas.sqlite3').write_bytes(self.database.read_bytes()[:4096])  # morta no meio da cópia
            return folder
        in_backup = attempt('2010', partial=True)
        in_trial = attempt('2000', 'metas.sqlite3', 'reversao.json', 'conferencia/codigo/data/metas.sqlite3')
        # Morta entre o fim do ensaio e a gravação do marcador: antes, a pasta parecia um backup de retorno e ficava.
        after_trial = attempt('2020', 'metas.sqlite3', 'codigo-anterior.zip', 'reversao.json')
        right_after_mkdir = attempt('2030')
        # Tentativa que chegou à troca (o código voltou e o marcador saiu): é backup de retorno e fica.
        kept = attempt('1900', 'metas.sqlite3', 'reversao.json', instalar.SWAP_STARTED)
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        for gone in (in_trial, in_backup, after_trial):
            self.assertFalse(gone.exists())
            self.assertIn(f'Tentativa interrompida antes da troca dos arquivos apagada, com a cópia do banco dela: {gone.resolve()}', self.lines)
        self.assertFalse(right_after_mkdir.exists())
        # Sem cópia do banco, a mensagem não fala de uma cópia que não existia.
        self.assertIn(f'Tentativa interrompida antes da troca dos arquivos apagada: {right_after_mkdir.resolve()}', self.lines)
        self.assertTrue(kept.is_dir())
        self.assertEqual(sorted(p.resolve() for p in self.backups.iterdir()), sorted([kept.resolve(), Path(receipt['backup'])]))

    def test_stale_attempt_that_cannot_be_removed_is_reported_not_called_removed(self):
        """Pasta de tentativa morta que não sai inteira (permissão, erro de disco): antes ficava em silêncio, com a cópia do banco."""
        stuck = self.backups / 'antes-3.6.0-20261224T200000000000Z'
        locked = stuck / 'conferencia' / 'codigo' / 'data'
        locked.mkdir(parents=True)
        shutil.copy2(self.database, locked / 'metas.sqlite3')
        shutil.copy2(self.database, stuck / 'metas.sqlite3')
        locked.chmod(0o500)  # o arquivo dentro dela não pode ser apagado
        self.addCleanup(locked.chmod, 0o700)
        # Pasta de instalação concluída (com recibo.json), ainda sem troca-iniciada.json: nunca é apagada.
        done = self.backups / 'antes-3.6.0-20261224T190000000000Z'
        done.mkdir()
        (done / 'recibo.json').write_text('{}')
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        self.assertTrue((locked / 'metas.sqlite3').exists())
        self.assertIn(f'Não consegui apagar a pasta {stuck.resolve()} de uma tentativa interrompida antes da troca '
                      '(ainda com cópia do banco, dados privados): apague-a à mão.', self.lines)
        self.assertFalse(any(line.startswith('Tentativa interrompida antes da troca dos arquivos apagada') for line in self.lines))
        self.assertTrue((done / 'recibo.json').is_file())

    def test_stale_attempt_message_says_what_is_left_after_the_removal(self):
        """A frase dizia "cópia do banco" sobre uma pasta que, depois da tentativa de apagar, já não tinha a cópia."""
        stuck = self.backups / 'antes-3.6.0-20261224T200000000000Z'
        locked = stuck / 'sem-permissao'
        locked.mkdir(parents=True)
        (locked / 'nota.txt').write_text('arquivo que não sai')
        shutil.copy2(self.database, stuck / 'metas.sqlite3')  # esta sai: a pasta dela aceita apagar
        locked.chmod(0o500)
        self.addCleanup(locked.chmod, 0o700)
        self.assertEqual(self.install()['status'], 'instalado_aguardando_reload')
        self.assertFalse((stuck / 'metas.sqlite3').exists())
        self.assertIn(f'Não consegui apagar a pasta {stuck.resolve()} de uma tentativa interrompida antes da troca: apague-a à mão.', self.lines)

    def test_failure_before_the_swap_message_says_what_is_left(self):
        """Na falha da própria execução, a frase também diz o que ficou depois de apagar, não o que havia antes."""
        real = instalar.discard_attempt

        def partial(backup):
            (backup / 'metas.sqlite3').unlink()  # a cópia sai; o resto da pasta fica
            return False
        archive = self.package(append('domain.py', '\nraise RuntimeError("falha simulada na abertura")\n'), 'repo-quebrado')[0]
        with patch.object(instalar, 'discard_attempt', side_effect=partial):
            with self.assertRaises(instalar.InstallError) as stopped:
                self.install(archive)
        self.assertIn('desta tentativa (a cópia do banco já saiu): apague-a à mão.', str(stopped.exception))
        self.assertNotIn('ainda com cópia do banco', str(stopped.exception))
        for leftover in self.backups.iterdir():
            real(leftover)

    def test_failure_writing_the_marker_leaves_no_orphan_copy(self):
        """Falha entre o fim do ensaio e a troca (gravação do marcador): nada mudou no ar e a cópia do banco sai junto."""
        real = instalar.atomic_write
        before = self.tree(self.root)

        for name in (instalar.INSTALL_MARKER, instalar.SWAP_STARTED):
            with self.subTest(arquivo=name):
                self.lines.clear()
                calls = []

                def failing(path, data):
                    if Path(path).name == name:
                        calls.append(name)
                        raise OSError(errno.ENOSPC, 'No space left on device')
                    return real(path, data)
                with patch.object(instalar, 'atomic_write', side_effect=failing), self.assertRaises(OSError):
                    self.install()
                self.assertEqual(calls, [name])
                self.assertIn('A cópia do banco feita para esta tentativa foi apagada.', self.lines)
                self.assertEqual(self.tree(self.root), before)
                self.assertEqual(list(self.backups.iterdir()), [])
        self.assertEqual(self.install()['status'], 'instalado_aguardando_reload')

    def test_second_install_or_revert_at_the_same_time_stops_without_changing_anything(self):
        before = self.tree(self.root)
        with instalar.app_lock(self.root.resolve()):
            with self.assertRaisesRegex(instalar.InstallError, 'Outra instalação ou reversão está rodando agora'):
                self.install()
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse(self.backups.exists())
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        installed = self.code_tree(self.root)
        with instalar.app_lock(self.root.resolve()):
            with self.assertRaisesRegex(reverter.RevertError, 'instalação ou outra reversão está rodando agora'):
                reverter.revert(Path(receipt['backup']), out=self.lines.append)
        self.assertEqual(self.code_tree(self.root), installed)
        self.assertEqual(reverter.revert(Path(receipt['backup']), out=self.lines.append)['status'], 'codigo_anterior_restaurado')

    def test_disk_without_locks_still_installs_with_a_warning(self):
        with patch.object(instalar.fcntl, 'flock', side_effect=OSError(errno.ENOLCK, 'No locks available')):
            receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        self.assertTrue(any(line.startswith('Aviso: não consegui travar') and 'No locks available' in line for line in self.lines))

    def die_in_the_final_check(self):
        """Roda o instalador do pacote extraído e o mata com SIGTERM na subida sobre a base real (etapa 8), como um console fechado."""
        staging = self.tmp / 'home' / 'Behoms' / 'deploy-3.6.0'
        with zipfile.ZipFile(self.archive) as package:
            package.extractall(staging)
        done = subprocess.run([sys.executable, '-I', '-c', DIE_IN_FINAL_CHECK, str(staging / 'scripts'), str(self.archive), str(self.root),
                               str(self.backups)], capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, -signal.SIGTERM, done.stderr)
        backup = next(self.backups.iterdir()).resolve()
        self.assertTrue((backup / instalar.INSTALL_MARKER).is_file())
        self.assertFalse((backup / 'recibo.json').exists())
        for name in arquivos.FILES:  # os 43 arquivos ficaram trocados, sem a conferência na base real
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), self.manifest['arquivos'][name]['sha256'], name)
        return backup

    def test_install_killed_before_the_final_check_is_resumed(self):
        # Regressão: morto na etapa 8, a execução seguinte respondia "já está instalada" sem conferir a base real.
        before_money = arquivos.financial_summary(self.database)
        backup = self.die_in_the_final_check()
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['conferencia_final_retomada'], receipt['backup']),
                         ('instalado_aguardando_reload', True, str(backup)))
        self.assertTrue(any('Instalação anterior interrompida' in line for line in self.lines))
        self.assertTrue(any('instalação interrompida retomada' in line for line in self.lines))
        self.assertFalse((backup / instalar.INSTALL_MARKER).exists())
        self.assertTrue((backup / 'recibo.json').is_file())
        self.assertEqual(arquivos.financial_summary(self.database), before_money)
        with self.assertRaisesRegex(instalar.InstallError, 'já está instalada'):
            self.install()

    def test_resumed_final_check_that_fails_points_to_the_revert(self):
        before = self.code_tree(self.root)
        backup = self.die_in_the_final_check()
        with sqlite3.connect(self.database) as db:
            db.execute('CREATE TABLE sobra_da_versao_nova(a)')
        with self.assertRaisesRegex(instalar.InstallError, r'o esquema do banco mudou.*NÃO faça Reload\. Rode python3\.13 .*reverter\.py.*'
                                    + re.escape(str(backup))):
            self.install()
        self.assertTrue((backup / instalar.INSTALL_MARKER).is_file())
        reverter.revert(backup, out=self.lines.append)
        self.assertEqual(self.code_tree(self.root), before)
        self.assertFalse((backup / instalar.INSTALL_MARKER).exists())

    def test_system_error_in_the_resumed_check_keeps_the_marker(self):
        # Regressão: "database is locked" na conferência retomada caía na mensagem genérica de restauração.
        backup = self.die_in_the_final_check()
        with patch.object(instalar, 'check_opening', side_effect=sqlite3.OperationalError('database is locked')):
            with self.assertRaises(SystemExit) as stopped, patch('sys.stdout', new=io.StringIO()):
                instalar.main([str(self.archive), '--raiz', str(self.root), '--backups', str(self.backups)])
        message = str(stopped.exception.code)
        self.assertIn('Erro do sistema depois da troca dos arquivos (OperationalError: database is locked)', message)
        self.assertIn('NÃO faça Reload', message)
        self.assertIn(str(backup), message)
        self.assertNotIn('restaurado', message)
        self.assertTrue((backup / instalar.INSTALL_MARKER).is_file())
        self.assertEqual(self.install()['conferencia_final_retomada'], True)

    def test_other_package_after_an_interrupted_install_points_to_its_backup(self):
        # Regressão: pacote A morto na etapa 8 e depois o pacote B, que muda os mesmos arquivos de outro jeito: o instalador
        # sugeria --aceitar-divergencia, gravava o código de A como "anterior" e o reverter dizia "Código da 3.5.0 restaurado".
        before = self.code_tree(self.root)
        backup = self.die_in_the_final_check()

        def other(folder):
            for name in MARKS:
                with (folder / name).open('a') as code:
                    code.write('\n/* pacote B, outra mudança */\n')
        archive_b = self.package(other, 'repo-b')[0]
        for accept in (False, True):
            with self.assertRaisesRegex(instalar.InstallError, r'instalação da 3\.6\.0 interrompida em ' + re.escape(str(backup))
                                        + r'.*diferentes da 3\.5\.0 e deste pacote: static/display-mode\.css, static/display-mode\.js'
                                        + r'.*reverter\.py" "' + re.escape(str(backup))) as stopped:
                self.install(archive_b, accept_divergence=accept)
            self.assertNotIn('--aceitar-divergencia', str(stopped.exception))
        self.assertEqual(len(list(self.backups.iterdir())), 1)
        reverter.revert(backup, out=self.lines.append)
        self.assertIn('Código da 3.5.0 restaurado', self.lines[-1])
        self.assertEqual(self.code_tree(self.root), before)
        self.assertEqual(self.install(archive_b)['status'], 'instalado_aguardando_reload')

    def test_command_line_runs_from_the_extracted_package(self):
        # Como no console: extrai o pacote e roda scripts/instalar.py e scripts/reverter.py.
        staging = self.tmp / 'home' / 'Behoms' / 'deploy-3.6.0'
        with zipfile.ZipFile(self.archive) as package:
            package.extractall(staging)
        run = lambda *args: subprocess.run([sys.executable, '-I', *map(str, args)], capture_output=True, text=True, timeout=300)
        shown_350 = self.open_350()
        before = self.code_tree(self.root)
        done = run(staging / 'scripts' / 'instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual']), ('instalado_aguardando_reload', True))
        done = run(staging / 'scripts' / 'reverter.py', receipt['backup'])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('"esquema_igual_ao_de_antes": true', done.stdout)
        self.assertEqual(self.code_tree(self.root), before)
        self.assertEqual(self.open_350(), shown_350)


if __name__ == '__main__':
    unittest.main()
