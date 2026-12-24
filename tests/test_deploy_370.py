"""Pacote e scripts de publicação da versão 3.7.0 (deploy/versao-3.7.0): gerar, instalar sobre a 3.6.0 publicada, conferir
a migração da issue #29 e reverter o código.

A hospedagem fictícia imita /home/Behoms/metas numa pasta temporária: código da 3.5.0 publicada (do commit registrado,
tests/versao_350.py), base criada por esse código e a 3.6.0 instalada por cima pelo próprio instalador da 3.6.0, com o
pacote que o gerador da 3.6.0 produz do commit dela. Só dados fictícios, nada de rede e nenhum acesso à hospedagem real.

O commit da 3.6.0, nesta ordem (o mesmo critério de tests/versao_360.py da #29): ``METAS_COMMIT_360``; o registrado em
``deploy/versao-3.6.0/publicacao.json`` depois da publicação; senão, a ``main`` de antes da #29 (``fd4f749``, com a #30).
A 3.7.0 é o código da raiz. A lista de arquivos alterados é a que o gerador calcula comparando os dois.

As classes que precisam do código da 3.7.0 (issue #29: earnings.py na raiz) são puladas enquanto ela não estiver nesta
árvore. Para o ensaio completo antes do merge, rode num worktree descartável com a branch do pacote e a
feat/meus-trabalhos-e-ganhos mescladas. A conferência de que o código da 3.6.0 abre a base migrada roda sempre: a migração
é refeita com o mesmo SQL de earnings.py (e, com a #29 presente, o teste confere que o SQL é o mesmo).
"""
import ast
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
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.7.0'
HERE_360 = REPO / 'deploy' / 'versao-3.6.0'
NAMES = ('arquivos', 'gerar_pacote', 'instalar', 'reverter')


def _load(folder):
    """Carrega os scripts de uma versão sem misturar com os das outras, que têm os mesmos nomes de módulo."""
    saved = {name: sys.modules.pop(name) for name in NAMES if name in sys.modules}
    sys.path.insert(0, str(folder))
    try:
        return [importlib.import_module(name) for name in NAMES]
    finally:
        while str(folder) in sys.path:
            sys.path.remove(str(folder))
        for name in NAMES:
            sys.modules.pop(name, None)
        sys.modules.update(saved)


arquivos, gerar_pacote, instalar, reverter = _load(HERE)
a360, g360, i360, r360 = _load(HERE_360)

CONFIG = d340.CONFIG
ENV = {**os.environ, 'GIT_AUTHOR_NAME': 'Teste', 'GIT_AUTHOR_EMAIL': 'teste@example.invalid', 'GIT_COMMITTER_NAME': 'Teste',
       'GIT_COMMITTER_EMAIL': 'teste@example.invalid', 'GIT_AUTHOR_DATE': '2026-12-24T20:00:00-03:00',
       'GIT_COMMITTER_DATE': '2026-12-24T20:00:00-03:00'}
RECORD_350 = 'deploy/versao-3.5.0/publicacao.json'
RECORD_360 = 'deploy/versao-3.6.0/publicacao.json'
HAS_29 = (REPO / 'earnings.py').is_file()
needs_29 = unittest.skipUnless(HAS_29, 'a issue #29 (earnings.py) ainda não está nesta árvore: o ensaio 3.6.0 → 3.7.0 roda num '
                                       'worktree com a feat/meus-trabalhos-e-ganhos mesclada, ou depois do merge dela')


# main de 24/12/2026 com o pacote da 3.6.0 (PR #44) e a issue #30 (PR #50), antes da issue #29.
MAIN_BEFORE_29 = 'fd4f749eea8fd0fdabac28575565e809ccc39b47'


def commit_360():
    """Commit da 3.6.0: METAS_COMMIT_360, o do registro da publicação ou, antes dele, a main de antes da #29."""
    if os.environ.get('METAS_COMMIT_360'):
        return os.environ['METAS_COMMIT_360']
    record = REPO / RECORD_360
    if record.is_file() and json.loads(record.read_text()).get('commit'):
        return json.loads(record.read_text())['commit']
    return MAIN_BEFORE_29


def extract_360(target, names=None):
    """Grava em ``target`` os arquivos do commit da 3.6.0 (por padrão, os do pacote 3.6.0)."""
    for name in list(names or a360.FILES):
        path = Path(target) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.run(['git', '-C', str(REPO), 'show', f'{commit_360()}:{name}'], check=True, capture_output=True).stdout)

# Migração da #29 refeita à mão, para conferir a 3.6.0 sobre a base migrada mesmo sem earnings.py na árvore. Precisa ser o
# mesmo SQL de earnings.py (conferido quando ele existe).
ENTRY_DETAILS = ("CREATE TABLE IF NOT EXISTS entry_details(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),"
                 "service TEXT CHECK(service IS NULL OR length(service) BETWEEN 1 AND 100),"
                 "minutes INTEGER CHECK(minutes IS NULL OR minutes>0),request_key TEXT,created_at TEXT NOT NULL,previous TEXT)")
CLIENT_AGREEMENTS = ("CREATE TABLE IF NOT EXISTS client_agreements(workplace_id TEXT PRIMARY KEY,"
                     "payment_days INTEGER CHECK(payment_days IS NULL OR payment_days BETWEEN 0 AND 365),"
                     "notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=1000),updated_at TEXT NOT NULL)")

# Com a 3.7.0: cliente com acordo (prazo e observações) e um recebimento com serviço e duração. Grava nas duas tabelas novas.
WORK_370 = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
place = store.add_workplace({"name": "Cliente Acordo Fictício", "mode": "fixed", "amount": "150"})
store.edit_agreement({"request_key": "acordo-ficticio", "id": place, "expected": {"payment_days": None, "notes": ""},
                      "payment_days": 15, "notes": "Acordo fictício"})
store.apply(store.proposal({"kind": "payment", "source": "Bar Fictício", "amounts": ["50"], "date": "2026-12-21",
                            "income_category": "freelance", "service": "Show fictício", "duration": "3:30", "label": "Com a 3.7.0"}))
report = store.earnings_report({"period": "all"})
print(json.dumps({"servico_na_consulta": "Show fictício" in json.dumps(report, ensure_ascii=False)}))
'''

# Com a 3.6.0, sobre a base migrada: abre, mostra os totais, grava um recebimento, desfaz e grava de novo, e exporta.
WORK_360 = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
def launch(label):
    pid = store.proposal({"kind": "payment", "source": "Bar Fictício", "amounts": ["70"], "date": "2026-12-22",
                          "income_category": "freelance", "label": label})
    store.apply(pid)
    with store.connection() as db:
        return db.execute("SELECT id FROM action_events WHERE request_key=?", (pid,)).fetchone()["id"]
before = store.snapshot("2026-12-22")["received_cents"]
event = launch("Com a 3.6.0, desfeito")
launched = store.snapshot("2026-12-22")["received_cents"]
undo = store.command({"action": "undo", "event_id": event, "request_key": "desfaz-na-360"})
undone = store.snapshot("2026-12-22")["received_cents"]
launch("Com a 3.6.0 depois da reversão")
after = store.snapshot("2026-12-22")["received_cents"]
exported = store.export()["tables"]
print(json.dumps({"antes": before, "lancado": launched, "desfeito": undone, "depois": after, "undo": undo.get("undone"),
                  "tabelas_exportadas": sorted(exported), "lancamentos_exportados": len(exported["ledger"])}))
'''

# Instalador do pacote extraído que recebe SIGTERM (sem tratamento: o processo morre na hora, como com o console fechado)
# logo DEPOIS de a aplicação nova subir sobre a base real (a migração da base real já aconteceu), antes da conferência.
DIE_AFTER_REAL_MIGRATION = r'''
import os, signal, sys
from pathlib import Path
scripts, archive, root, backups = map(Path, sys.argv[1:5])
sys.path.insert(0, str(scripts))
import instalar
real = instalar.run_startup
def dying(python, code):
    result = real(python, code)
    if Path(code).resolve() == root.resolve():
        os.kill(os.getpid(), signal.SIGTERM)
    return result
instalar.run_startup = dying
instalar.install(archive, root, backups)
'''


def git(folder, *args):
    return subprocess.run(('git', '-C', str(folder)) + args, check=True, env=ENV, capture_output=True).stdout.decode().strip()


def commit_all(folder, message):
    git(folder, 'add', '-A')
    git(folder, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', message)
    return git(folder, 'rev-parse', 'HEAD')


def make_repo_360(folder):
    """Repositório temporário com um commit da 3.6.0 (código e scripts lidos do commit dela). Devolve (repo, commit, pacote
    3.6.0 como (nome, bytes, manifesto)), com o pacote gerado pelo gerador da 3.6.0 a partir do repositório de verdade."""
    extract_360(folder, list(a360.FILES) + list(a360.SCRIPT_SOURCES.values()))
    git(folder, 'init', '-q')
    sha360 = commit_all(folder, '3.6.0')
    return folder, sha360, g360.build(REPO, commit_360(), versao_350.COMMIT_350)


def add_370(folder, sha360, package_360, record=True, change=None):
    """Commit da 3.7.0 por cima: código da raiz, scripts da 3.7.0 e o registro da 3.6.0."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / name, folder / name)
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.6.0', 'commit': sha360, 'package_sha256': arquivos.sha256(package_360[1])}
        (folder / RECORD_360).write_text(json.dumps(content))
    elif (folder / RECORD_360).exists():
        (folder / RECORD_360).unlink()
    if change:
        change(folder)
    return commit_all(folder, '3.7.0 ficticia')


def migrate_by_hand(database):
    """A migração da #29 com o SQL de earnings.py, sem o código dela (para a conferência da 3.6.0 rodar sempre)."""
    with sqlite3.connect(database) as db:
        db.execute(ENTRY_DETAILS)
        db.execute(CLIENT_AGREEMENTS)
        db.execute("INSERT INTO meta(key,value) VALUES('schema_trabalhos','1') ON CONFLICT(key) DO UPDATE SET value=excluded.value")


def assert_360_works(test, shown):
    """A 3.6.0 lançou (+R$ 70), desfez (de volta ao total de antes), lançou de novo e exportou, sobre a base migrada."""
    test.assertEqual((shown['lancado'] - shown['antes'], shown['desfeito'], shown['undo'], shown['depois'] - shown['antes']),
                     (7000, shown['antes'], True, 7000))
    test.assertNotIn('entry_details', shown['tabelas_exportadas'])  # a 3.6.0 ignora as tabelas novas
    test.assertNotIn('client_agreements', shown['tabelas_exportadas'])


def run_code(script, code, data):
    done = subprocess.run([sys.executable, '-I', '-c', script, str(code), str(data), json.dumps(CONFIG)], cwd=str(code),
                          capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr.strip()[-1500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def make_hosting_350(root):
    """Árvore como estava no ar com a 3.5.0: o pacote 3.5.0, configuração, dados criados pela 3.5.0 e um arquivo fora do pacote."""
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


def tree(root):
    return {str(p.relative_to(root)): arquivos.sha256(p.read_bytes()) for p in sorted(root.rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts}


def code_tree(root):
    return {k: v for k, v in tree(root).items() if not k.startswith('data/')}


def trabalhos_backups(root):
    folder = root / 'data' / 'backups'
    return sorted(p.name for p in folder.glob(arquivos.MIGRATION_BACKUP_PREFIX + '*')) if folder.is_dir() else []


class ListTest(unittest.TestCase):
    """Roda sempre, com ou sem a #29 na árvore."""

    def test_list_is_the_360_plus_the_new_files_of_the_29(self):
        self.assertEqual(set(arquivos.FILES) - set(a360.FILES), set(arquivos.NEW_FILES))
        self.assertEqual(set(a360.FILES) - set(arquivos.FILES), set())  # nada da 3.6.0 sai sem reversão
        self.assertEqual(set(arquivos.NEW_FILES), {'earnings.py', 'xlsx.py', 'static/earnings.css', 'static/earnings.js'})
        self.assertEqual(len(arquivos.FILES), 47)
        self.assertEqual(set(arquivos.FINANCIAL_TABLES) - set(a360.FINANCIAL_TABLES), set(arquivos.NEW_TABLES))
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name in ('../wsgi.py', 'data/metas.sqlite3', 'config.json', 'tests/x.py', '.env', 'deploy/x.py', 'scripts/x.py', '/etc/x.py'):
            with self.subTest(name=name):
                self.assertFalse(arquivos.safe_path(name))

    def test_hand_migration_is_the_one_in_earnings(self):
        if not HAS_29:
            self.skipTest('earnings.py ainda não está nesta árvore')
        source = (REPO / 'earnings.py').read_text()
        values = {node.targets[0].id: ast.literal_eval(node.value) for node in ast.parse(source).body
                  if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                  and node.targets[0].id in ('ENTRY_DETAILS', 'CLIENT_AGREEMENTS', 'BACKUP_PREFIX', 'SCHEMA_KEY')}
        self.assertEqual(values, {'ENTRY_DETAILS': ENTRY_DETAILS, 'CLIENT_AGREEMENTS': CLIENT_AGREEMENTS,
                                  'BACKUP_PREFIX': arquivos.MIGRATION_BACKUP_PREFIX, 'SCHEMA_KEY': arquivos.SCHEMA_KEY})


class CheckTest(unittest.TestCase):
    """Conferências da migração sobre uma base de verdade da 3.6.0 (criada pelo código do commit da 3.6.0). Roda sempre."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.code = cls.shared / 'codigo-360'
        extract_360(cls.code)
        versao_350.make_base(cls.code, cls.shared / 'data', CONFIG)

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

    def migrated_copy(self):
        """Como a 3.7.0 faria: backup antes-trabalhos da base de antes, depois as duas tabelas e a marca."""
        (self.data / 'backups').mkdir(exist_ok=True)
        shutil.copy2(self.database, self.data / 'backups' / (arquivos.MIGRATION_BACKUP_PREFIX + 'teste.sqlite3'))
        migrate_by_hand(self.database)

    def check(self, known=()):
        return instalar.check_opening(self.data, set(known), self.before, self.schema, 'teste')['problemas']

    def test_base_of_the_360_is_accepted_and_not_migrated(self):
        self.assertEqual(arquivos.schema_360_problems(self.schema), [])
        self.assertFalse(arquivos.migrated(self.schema))
        self.assertEqual(self.before['entry_details'], {'linhas': 0, 'hash': arquivos.sha256(b'')})

    def test_expected_migration_passes(self):
        self.migrated_copy()
        self.assertEqual(self.check(), [])
        after = arquivos.schema_summary(self.database)
        self.assertTrue(arquivos.migrated(after))
        self.assertEqual(arquivos.schema_360_problems(after), [])  # reinstalação depois de uma reversão só do código
        self.assertEqual(arquivos.financial_summary(self.database), self.before)  # tabelas novas vazias = ausentes

    def test_migration_without_backup_or_with_two_is_caught(self):
        migrate_by_hand(self.database)
        self.assertIn('esperado 1 backup antes-trabalhos-*, encontrados 0', self.check())
        self.migrated_copy()
        shutil.copy2(self.database, self.data / 'backups' / (arquivos.MIGRATION_BACKUP_PREFIX + 'outro.sqlite3'))
        self.assertTrue(any('encontrados 2' in p for p in self.check()))

    def test_backup_that_is_not_the_base_of_before_is_caught(self):
        migrate_by_hand(self.database)
        (self.data / 'backups').mkdir()
        shutil.copy2(self.database, self.data / 'backups' / (arquivos.MIGRATION_BACKUP_PREFIX + 'teste.sqlite3'))  # já migrado
        self.assertTrue(any('não corresponde à base de antes da migração' in p for p in self.check()))

    def test_money_schema_and_other_backups_are_caught(self):
        cases = {
            'tabelas financeiras mudaram: ledger': "UPDATE ledger SET amount_cents=amount_cents+1",
            'tabelas financeiras mudaram: entry_details': "INSERT INTO entry_details(entry_id,service,minutes,request_key,created_at) VALUES((SELECT id FROM ledger LIMIT 1),'x',10,'k','2026-12-24')",
            'objetos novos inesperados no esquema: extra': 'CREATE TABLE extra(x)',
            'objetos removidos do esquema: action_events_entity': 'DROP INDEX action_events_entity',
            'objetos do esquema alterados: workplaces': 'ALTER TABLE workplaces ADD COLUMN extra TEXT',
            'a marca schema_trabalhos não foi gravada em meta': "DELETE FROM meta WHERE key='schema_trabalhos'",
        }
        for expected, statement in cases.items():
            with self.subTest(expected=expected):
                shutil.rmtree(self.data)
                shutil.copytree(self.shared / 'data', self.data)
                self.migrated_copy()
                with sqlite3.connect(self.database) as db:
                    db.execute(statement)
                self.assertTrue(any(p.startswith(expected) for p in self.check()), self.check())
        shutil.rmtree(self.data)
        shutil.copytree(self.shared / 'data', self.data)
        self.migrated_copy()
        (self.data / 'backups' / 'antes-outra-coisa.sqlite3').write_bytes(b'')
        self.assertIn('a abertura da base fez backup inesperado: antes-outra-coisa.sqlite3', self.check())

    def test_already_migrated_base_must_not_change_or_back_up(self):
        self.migrated_copy()
        self.before, self.schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        known = set(os.listdir(self.data / 'backups'))
        self.assertEqual(self.check(known), [])
        shutil.copy2(self.database, self.data / 'backups' / (arquivos.MIGRATION_BACKUP_PREFIX + 'de-novo.sqlite3'))
        self.assertTrue(any('fez backup numa base que já tinha as tabelas' in p for p in self.check(known)))

    def test_half_migration_stops_the_install(self):
        with sqlite3.connect(self.database) as db:
            db.execute(ENTRY_DETAILS)
        problems = arquivos.schema_360_problems(arquivos.schema_summary(self.database))
        self.assertTrue(any('migração da 3.7.0 pela metade' in p for p in problems), problems)
        with sqlite3.connect(self.database) as db:
            db.execute('DROP TABLE entry_details')
            db.execute("INSERT INTO meta VALUES('schema_trabalhos','1')")
        self.assertIn('a marca schema_trabalhos está em meta sem as tabelas da 3.7.0',
                      arquivos.schema_360_problems(arquivos.schema_summary(self.database)))

    def test_code_of_the_360_opens_the_migrated_base(self):
        # Decide a reversão: se a 3.6.0 abre a base migrada (com linhas nas tabelas novas), a reversão é só do código.
        self.migrated_copy()
        with sqlite3.connect(self.database) as db:
            entry, place = db.execute('SELECT id FROM ledger LIMIT 1').fetchone()[0], db.execute('SELECT id FROM workplaces LIMIT 1').fetchone()[0]
            db.execute("INSERT INTO entry_details VALUES(?,'Serviço fictício',90,'k','2026-12-24T20:00:00-03:00',"
                       "'{\"service\": null, \"minutes\": null, \"request_key\": \"k0\", \"previous\": null}')", (entry,))
            db.execute("INSERT INTO client_agreements VALUES(?,15,'Acordo fictício','2026-12-24T20:00:00-03:00')", (place,))
        shown = run_code(WORK_360, self.code, self.data)
        assert_360_works(self, shown)
        self.assertNotIn('entry_details', shown['tabelas_exportadas'])  # a 3.6.0 ignora as tabelas novas
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM entry_details').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM client_agreements').fetchone()[0], 1)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])


@needs_29
class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha360, cls.package_360 = make_repo_360(cls.shared / 'repo')
        cls.sha370 = add_370(cls.repo, cls.sha360, cls.package_360)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha370, cls.sha360)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_360(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha370, self.sha360)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.7.0-{self.sha370[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
            payload = {n[len('payload/'):]: package.read(n) for n in names if n.startswith('payload/')}
            scripts = {n[len('scripts/'):]: package.read(n) for n in names if n.startswith('scripts/')}
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        for name, content in payload.items():
            self.assertEqual(content, (REPO / name).read_bytes(), name)
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertEqual(scripts[name], (REPO / source).read_bytes())
        # A base publicada é exatamente o manifesto do pacote 3.6.0 que o gerador da 3.6.0 produz do commit dela.
        self.assertEqual(self.manifest['base_publicada'], {n: item['sha256'] for n, item in self.package_360[2]['arquivos'].items()})
        self.assertEqual(self.manifest['versao_anterior']['arquivos'], 43)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['commit']), ('3.6.0', self.sha360))
        # Alterados: o que o gerador calcula comparando com a 3.6.0, sem lista fixa (a 3.6.0 ainda pode receber o PR #47).
        changed = sorted(n for n in arquivos.FILES if arquivos.sha256((REPO / n).read_bytes()) != self.manifest['base_publicada'].get(n))
        self.assertEqual(self.manifest['alterados'], changed)
        self.assertTrue(set(arquivos.NEW_FILES) <= set(changed))

    def test_generator_refusals(self):
        cases = []
        bare = self.shared / 'sem-registro'
        repo, sha360, package = make_repo_360(bare)
        sha370 = add_370(repo, sha360, package, record=None)
        cases.append(((repo, sha370, sha360), 'não tem deploy/versao-3.6.0/publicacao.json'))
        other = self.shared / 'outro-registro'
        repo2, sha360b, package2 = make_repo_360(other)
        sha370b = add_370(repo2, sha360b, package2, record={'version': '3.6.0', 'commit': '0' * 40})
        cases.append(((repo2, sha370b, sha360b), 'registra o commit 000000000000'))
        cases.append(((self.repo, self.sha370, self.sha370), 'são o mesmo commit'))
        cases.append(((self.repo, self.sha360, self.sha360), 'a issue #29 ainda não entrou'))
        for args, message in cases:
            with self.subTest(message=message):
                with self.assertRaises(SystemExit) as stopped:
                    gerar_pacote.build(*args)
                self.assertIn(message, str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-360 é obrigatório

    def test_commit_with_the_29_is_not_the_360(self):
        repo = self.shared / 'depois-da-370'
        shutil.copytree(self.repo, repo)
        with (repo / 'wsgi.py').open('a') as code:
            code.write('\n# depois da 3.7.0\n')
        later = commit_all(repo, 'depois da 3.7.0')
        with self.assertRaises(SystemExit) as stopped:
            gerar_pacote.build(repo, later, self.sha370)  # a 3.7.0 passada como se fosse a 3.6.0
        self.assertIn('já tem earnings.py', str(stopped.exception))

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
        self.assertEqual({m + '.py' for m in needed}, set(arquivos.PYTHON_FILES))
        import cloud_app
        import public_server
        served = set(re.findall(r'"/[^"]+":\s*"([^"]+)"', re.search(r'allowed_files = \{[^}]+\}', (REPO / 'server.py').read_text())[0]))
        served |= {name for name, kind in cloud_app.PUBLIC_ASSETS.values()} | set(cloud_app.CLOUD_ASSETS.values()) | set(public_server.FILES.values())
        served |= {'landing.html', 'entrar.html', 'index.html'}
        existing = {str(p.relative_to(REPO / 'static')) for p in (REPO / 'static').rglob('*') if p.is_file()}
        self.assertEqual({'static/' + n for n in served & existing}, set(arquivos.STATIC_FILES))


@needs_29
class InstallTest(unittest.TestCase):
    """Ensaio 3.6.0 → 3.7.0 → reversão. A hospedagem com a 3.6.0 é montada uma vez (3.5.0 + instalador da 3.6.0) e copiada."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        repo, sha360, package_360 = make_repo_360(cls.shared / 'repo')
        sha370 = add_370(repo, sha360, package_360)
        name, data, cls.manifest = gerar_pacote.build(repo, sha370, sha360)
        cls.archive_bytes, cls.archive_name = data, name
        golden = cls.shared / 'home' / 'Behoms' / 'metas'
        make_hosting_350(golden)
        path_360 = cls.shared / package_360[0]
        path_360.write_bytes(package_360[1])
        lines = []
        receipt = i360.install(path_360, golden, cls.shared / 'home' / 'Behoms' / 'backups', out=lines.append)
        assert receipt['status'] == 'instalado_aguardando_reload', lines
        shutil.rmtree(golden / '__pycache__', ignore_errors=True)
        cls.golden = golden
        cls.code_360 = code_tree(golden)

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

    def install(self, **extra):
        return instalar.install(self.archive, self.root, self.backups, out=self.lines.append, **extra)

    def startup(self):
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        return instalar.run_startup(sys.executable, self.root)

    def staging(self):
        staging = self.tmp / 'home' / 'Behoms' / 'deploy-3.7.0'
        if not staging.exists():
            with zipfile.ZipFile(self.archive) as package:
                package.extractall(staging)
        return staging

    def cli(self, script, *args):
        return subprocess.run([sys.executable, '-I', str(self.staging() / 'scripts' / script), *map(str, args)],
                              capture_output=True, text=True, timeout=600)

    def test_rehearsal_360_to_370_and_back_and_again(self):
        totals_360 = versao_350.open_with(self.root, self.root / 'data', CONFIG)
        money = arquivos.financial_summary(self.database)
        schema = arquivos.schema_summary(self.database)
        self.assertFalse(arquivos.migrated(schema))
        # Instalação pela linha de comando, a partir do pacote extraído, como no console.
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['integridade']), ('instalado_aguardando_reload', True, 'ok'))
        self.assertEqual(receipt['arquivos_novos'], list(arquivos.NEW_FILES))
        self.assertEqual(receipt['arquivos_atualizados'], 47)
        migration = receipt['migracao']
        self.assertEqual((migration['tabelas_criadas'], migration['base_ja_migrada'], migration['schema_trabalhos']),
                         (list(arquivos.NEW_TABLES), False, '1'))
        self.assertEqual(migration['linhas_nas_tabelas_novas'], {'entry_details': 0, 'client_agreements': 0})
        backups = trabalhos_backups(self.root)
        self.assertEqual(len(backups), 1)  # o backup da migração aparece uma vez (o do ensaio ficou na cópia, já apagada)
        self.assertEqual(migration['backup_antes_trabalhos'], str((self.root / 'data' / 'backups' / backups[0]).resolve()))
        backup_dir = Path(receipt['backup'])
        self.assertFalse((backup_dir / 'conferencia').exists())
        self.assertFalse((backup_dir / instalar.INSTALL_MARKER).exists())
        self.assertEqual({oct(p.stat().st_mode & 0o777) for p in backup_dir.rglob('*') if p.is_file()}, {'0o600'})
        self.assertIn('1 backup antes-trabalhos conferido', done.stdout)
        # Tabelas financeiras idênticas, esquema anterior intacto, só as duas tabelas novas a mais.
        self.assertEqual(arquivos.financial_summary(self.database), money)
        after = arquivos.schema_summary(self.database)
        self.assertEqual(set(after['objetos']) - set(schema['objetos']), set(arquivos.NEW_TABLES))
        self.assertTrue(all(after['objetos'][k] == v for k, v in schema['objetos'].items()))
        self.assertEqual(arquivos.schema_summary(self.root / 'data' / 'backups' / backups[0])['hash'], schema['hash'])
        for name, item in self.manifest['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', CONFIG), totals_360)  # a 3.7.0 mostra os mesmos totais
        # Uso da 3.7.0: acordo de cliente e recebimento com serviço e duração.
        self.assertEqual(run_code(WORK_370, self.root, self.root / 'data'), {'servico_na_consulta': True})
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute('SELECT service,minutes FROM entry_details').fetchall(), [('Show fictício', 210)])
            self.assertEqual(db.execute('SELECT payment_days,notes FROM client_agreements').fetchall(), [(15, 'Acordo fictício')])
        totals_370 = versao_350.open_with(self.root, self.root / 'data', CONFIG)
        # Reversão: só o código; o banco não muda nem um byte.
        db_bytes = arquivos.sha256(self.database.read_bytes())
        done = self.cli('reverter.py', backup_dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['esquema_anterior_igual'], result['tabelas_da_versao_que_ficam'], sorted(result['removidos'])),
                         (True, sorted(arquivos.NEW_TABLES), sorted(arquivos.NEW_FILES)))
        self.assertIn('Ficam no banco as tabelas', done.stdout)
        self.assertEqual(arquivos.sha256(self.database.read_bytes()), db_bytes)
        self.assertEqual(code_tree(self.root), self.code_360)
        # A 3.6.0 de volta: sobe como no Reload, mostra os totais com o lançamento da 3.7.0 e grava.
        self.assertIsNone(self.startup())
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', CONFIG), totals_370)
        shown = run_code(WORK_360, self.root, self.root / 'data')
        assert_360_works(self, shown)
        # De novo a 3.7.0: base já migrada, nenhum backup novo da migração, e o que foi gravado com a 3.7.0 continua lá.
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['migracao']['base_ja_migrada'], receipt['migracao']['tabelas_criadas']),
                         ('instalado_aguardando_reload', True, []))
        self.assertEqual(trabalhos_backups(self.root), backups)
        self.assertEqual(receipt['migracao']['linhas_nas_tabelas_novas'], {'entry_details': 1, 'client_agreements': 1})
        self.assertTrue(any('nenhum backup (base já migrada)' in line for line in self.lines))

    def test_code_that_is_not_the_360_stops_before_any_change(self):
        (self.root / 'static' / 'display-mode.js').write_text('// mudado à mão\n')
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não é o do pacote 3.6.0.*static/display-mode.js'):
            self.install()
        self.assertEqual(tree(self.root), before)
        self.assertEqual(list(self.backups.glob('antes-3.7.0-*')), [])

    def test_base_outside_the_360_schema_stops(self):
        with sqlite3.connect(self.database) as db:
            db.execute(ENTRY_DETAILS)
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não está no esquema da 3.6.0.*pela metade'):
            self.install()
        self.assertEqual(tree(self.root), before)

    def test_installing_twice_changes_nothing(self):
        self.install()
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'já está instalada'):
            self.install()
        self.assertEqual(tree(self.root), before)

    def test_failure_on_the_real_base_puts_back_the_code_and_the_360_opens_the_migrated_base(self):
        real = instalar.run_startup

        def fails_after_migrating(python, code):
            result = real(python, code)
            return 'falha simulada depois da migração' if Path(code).resolve() == self.root.resolve() else result

        with patch.object(instalar, 'run_startup', fails_after_migrating):
            with self.assertRaises(instalar.InstallError) as stopped:
                self.install()
        message = str(stopped.exception)
        self.assertIn('O código anterior foi restaurado e conferido arquivo a arquivo.', message)
        self.assertIn('A base real já tinha sido migrada e ficou com as tabelas entry_details e client_agreements', message)
        self.assertEqual(code_tree(self.root), self.code_360)
        self.assertEqual(len(trabalhos_backups(self.root)), 1)
        self.assertIsNone(self.startup())  # a 3.6.0 sobe sobre a base migrada
        receipt = self.install()  # e a instalação seguinte reaproveita a migração
        self.assertEqual((receipt['status'], receipt['migracao']['base_ja_migrada']), ('instalado_aguardando_reload', True))
        self.assertEqual(len(trabalhos_backups(self.root)), 1)

    def test_install_killed_after_migrating_the_real_base_is_resumed(self):
        staging = self.staging()
        done = subprocess.run([sys.executable, '-I', '-c', DIE_AFTER_REAL_MIGRATION, str(staging / 'scripts'), str(self.archive),
                               str(self.root), str(self.backups)], capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, -signal.SIGTERM, done.stderr)
        backup = next(self.backups.glob('antes-3.7.0-*')).resolve()
        self.assertTrue((backup / instalar.INSTALL_MARKER).is_file())
        self.assertTrue(arquivos.migrated(arquivos.schema_summary(self.database)))  # a base real já foi migrada
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['conferencia_final_retomada'], receipt['backup']),
                         ('instalado_aguardando_reload', True, str(backup)))
        self.assertEqual(receipt['migracao']['tabelas_criadas'], list(arquivos.NEW_TABLES))
        self.assertEqual(len(trabalhos_backups(self.root)), 1)
        self.assertFalse((backup / instalar.INSTALL_MARKER).exists())

    def test_damaged_or_other_version_package_changes_nothing(self):
        before = tree(self.root)
        damaged = self.tmp / 'danificado.zip'
        damaged.write_bytes(self.archive_bytes[:-200])
        with self.assertRaises(instalar.InstallError):
            instalar.install(damaged, self.root, self.backups, out=self.lines.append)
        self.assertEqual(tree(self.root), before)
        self.assertEqual(list(self.backups.glob('antes-3.7.0-*')), [])


if __name__ == '__main__':
    unittest.main()
