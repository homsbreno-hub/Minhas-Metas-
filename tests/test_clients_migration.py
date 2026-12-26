"""Migração do cadastro de clientes (issue #34): backup antes, idempotente, segura com vários processos.

A base de teste é montada no formato da main (e no da cópia mais antiga recuperada), com dados fictícios:
locais gravados com INSERT posicional, freelances, projeto pela regra de nome, salário, turno fechado com comandas,
agenda e histórico. Nenhum lançamento existente pode mudar.
"""
import copy
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from same_job_answer import answer
from pathlib import Path

import clients
from domain import Store
from public_server import ReadOnlyStore, public_state

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 300000})
DAY = '2026-12-10'

# Esquema da main antes desta issue (domain.Store.__init__ e Operations.init_operations), sem a coluna category.
MAIN_SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE ledger(
  id TEXT PRIMARY KEY, source TEXT NOT NULL, label TEXT NOT NULL,
  amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
  status TEXT NOT NULL CHECK(status IN ('scheduled','pending','received')),
  received_on TEXT, due_on TEXT, shift_id TEXT UNIQUE,
  created_at TEXT NOT NULL, request_key TEXT UNIQUE NOT NULL
);
CREATE TABLE shifts(
  id TEXT PRIMARY KEY, started_at TEXT NOT NULL, ended_at TEXT,
  status TEXT NOT NULL CHECK(status IN ('open','closed')),
  workplace_id TEXT NOT NULL DEFAULT 'rt166', source TEXT NOT NULL DEFAULT 'RT166',
  rate_cents INTEGER NOT NULL DEFAULT 2200, fixed_cents INTEGER NOT NULL DEFAULT 0,
  commission_divisor INTEGER, expected_end_at TEXT
);
CREATE TABLE workplaces(
  id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  mode TEXT NOT NULL CHECK(mode IN ('hourly','fixed')),
  amount_cents INTEGER NOT NULL CHECK(amount_cents>=0), commission_divisor INTEGER
);
CREATE UNIQUE INDEX one_open_shift ON shifts(status) WHERE status='open';
CREATE TABLE tickets(
  id TEXT PRIMARY KEY, shift_id TEXT NOT NULL REFERENCES shifts(id),
  total_cents INTEGER NOT NULL CHECK(total_cents>0), ticket_ref TEXT,
  photo_ids TEXT NOT NULL, created_at TEXT NOT NULL,
  UNIQUE(shift_id,ticket_ref)
);
CREATE TABLE photos(id TEXT PRIMARY KEY, sha256 TEXT UNIQUE NOT NULL, filename TEXT NOT NULL, mime TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE proposals(id TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL);
CREATE TABLE messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, text TEXT NOT NULL,
  photo_ids TEXT NOT NULL, proposal_id TEXT, created_at TEXT NOT NULL, request_key TEXT UNIQUE
);
CREATE TABLE payment_checks(id TEXT PRIMARY KEY, entry_id TEXT NOT NULL REFERENCES ledger(id), checked_on TEXT NOT NULL, received INTEGER NOT NULL CHECK(received IN (0,1)));
CREATE TABLE job_dates(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),work_on TEXT NOT NULL);
CREATE TABLE entry_versions(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),revision INTEGER NOT NULL DEFAULT 0,exact_date INTEGER,status_override TEXT CHECK(status_override IS NULL OR status_override='cancelled'));
CREATE TABLE agenda(id TEXT PRIMARY KEY,payload TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 0);
CREATE TABLE action_events(id TEXT PRIMARY KEY,request_key TEXT UNIQUE NOT NULL,entity TEXT NOT NULL,entity_id TEXT NOT NULL,before_json TEXT,after_json TEXT NOT NULL,revision INTEGER NOT NULL,created_at TEXT NOT NULL,undo_until TEXT NOT NULL,undone INTEGER NOT NULL DEFAULT 0);
CREATE TABLE shift_settlements(shift_id TEXT PRIMARY KEY REFERENCES shifts(id),total_cents INTEGER NOT NULL CHECK(total_cents>=0),confirmed_at TEXT NOT NULL,request_key TEXT UNIQUE NOT NULL);
CREATE TABLE shift_agenda(shift_id TEXT PRIMARY KEY REFERENCES shifts(id),agenda_id TEXT NOT NULL REFERENCES agenda(id));
CREATE TABLE proposal_versions(proposal_id TEXT PRIMARY KEY REFERENCES proposals(id),revision INTEGER NOT NULL);
CREATE TABLE entry_notes(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),notes TEXT NOT NULL);
CREATE TABLE ticket_cancellations(ticket_id TEXT PRIMARY KEY REFERENCES tickets(id),cancelled_at TEXT NOT NULL,request_key TEXT UNIQUE NOT NULL);
"""
FINANCIAL = ('ledger', 'shifts', 'tickets', 'entry_versions', 'entry_notes', 'job_dates', 'agenda', 'payment_checks', 'shift_settlements',
             'shift_agenda', 'ticket_cancellations', 'action_events', 'proposals', 'messages', 'proposal_versions', 'photos')


def build_main_database(folder, oldest=False):
    """Base fictícia no formato atual. ``oldest``: como a primeira cópia recuperada, ainda sem ticket_cancellations."""
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / 'metas.sqlite3')
    schema = MAIN_SCHEMA if not oldest else MAIN_SCHEMA.replace(
        "CREATE TABLE ticket_cancellations(ticket_id TEXT PRIMARY KEY REFERENCES tickets(id),cancelled_at TEXT NOT NULL,request_key TEXT UNIQUE NOT NULL);", '')
    db.executescript(schema)
    run = db.execute
    # Locais gravados como a main grava: INSERT posicional de 5 valores.
    run("INSERT INTO workplaces VALUES('rt166','RT166','hourly',2200,11)")
    run("INSERT INTO workplaces VALUES('aplus','A+ Gastronomia','fixed',0,NULL)")
    run("INSERT INTO workplaces VALUES('bar-teste','Bar Teste','hourly',3000,NULL)")
    rows = [
        ('e-recebido', 'Bar Teste', 'Turno fictício', 24000, 'received', '2026-12-05', None, None, '2026-12-05T10:00:00-03:00', 'k1'),
        ('e-projeto', 'NetEasy', 'Parcela fictícia', 150000, 'pending', None, '2026-12-20', None, '2026-12-01T10:00:00-03:00', 'k2'),
        ('e-projeto-2', 'Cliente Exemplo', 'Entrega fictícia', 80000, 'received', '2026-12-08', None, None, '2026-12-08T10:00:00-03:00', 'k3'),
        ('e-salario', 'Felhen', 'Salário fictício', 500000, 'scheduled', None, '2026-12-30', None, '2026-12-01T09:00:00-03:00', 'k4'),
        ('e-turno', 'RT166', 'Turno de 03/12 — 5h00', 13000, 'pending', None, '2026-12-12', 'turno-1', '2026-12-04T02:00:00-03:00', 'k5'),
        ('e-agenda', 'A+ Gastronomia', 'Trabalho agendado de 2026-12-15', 20000, 'scheduled', None, '2026-12-16', None, '2026-12-02T10:00:00-03:00', 'k6'),
        ('e-cancelado', 'Bar Teste', 'Cancelado fictício', 9000, 'pending', None, '2026-12-11', None, '2026-12-03T10:00:00-03:00', 'k7'),
        ('e-importado', 'Bar Teste', 'Primeiro lote', 70000, 'received', '2026-11-30', None, None, 'fixture', 'seed:0'),
    ]
    db.executemany('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)', rows)
    run("INSERT INTO meta VALUES('seeded','1')")
    run("INSERT INTO meta VALUES('income_category:e-projeto-2','project')")
    run("INSERT INTO meta VALUES('income_category:e-recebido','freelance')")
    run("INSERT INTO meta VALUES('monthly_goal:2026-12','300000')")
    run("INSERT INTO shifts VALUES('turno-1','2026-12-03T21:00:00-03:00','2026-12-04T02:00:00-03:00','closed','rt166','RT166',2200,0,33,NULL)")
    run("INSERT INTO tickets VALUES('c1','turno-1',11000,'15','[]','2026-12-03T22:00:00-03:00')")
    run("INSERT INTO tickets VALUES('c2','turno-1',22000,'16','[]','2026-12-03T23:00:00-03:00')")
    run("INSERT INTO shift_settlements VALUES('turno-1',33000,'2026-12-04T02:00:00-03:00','fecha-1')")
    if not oldest:
        run("INSERT INTO ticket_cancellations VALUES('c2','2026-12-04T01:00:00-03:00','cancela-c2')")
    run("INSERT INTO entry_versions VALUES('e-cancelado',1,NULL,'cancelled')")
    run("INSERT INTO entry_versions VALUES('e-importado',0,0,NULL)")
    run("INSERT INTO entry_notes VALUES('e-recebido','NF fictícia 123')")
    run("INSERT INTO job_dates VALUES('e-agenda','2026-12-15')")
    run("INSERT INTO job_dates VALUES('e-recebido','2026-12-04')")
    agenda = {'date': '2026-12-15', 'place': 'A+ Gastronomia', 'workplace_id': 'aplus', 'state': 'confirmed', 'status': 'Confirmado por você',
              'time_note': 'Horário a reconfirmar', 'agreed_cents': 20000, 'due_on': '2026-12-16', 'entry_id': 'e-agenda'}
    run('INSERT INTO agenda VALUES(?,?,2)', ('agenda-1', json.dumps(agenda)))
    run("INSERT INTO payment_checks VALUES('pc1','e-recebido','2026-12-05',1)")
    run("INSERT INTO action_events VALUES('ev1','k7-cancel','ledger','e-cancelado',NULL,'{}',1,'2026-12-03T10:00:00-03:00','2026-12-03T10:00:10-03:00',0)")
    run("INSERT INTO proposals VALUES('p1','{\"kind\":\"payment\"}','applied','2026-12-05T10:00:00-03:00')")
    run("INSERT INTO messages(role,text,photo_ids,proposal_id,created_at,request_key) VALUES('user','mensagem fictícia','[]',NULL,'2026-12-05T10:00:00-03:00','m1')")
    db.commit()
    db.close()


def dump(path, tables=FINANCIAL):
    """Todas as linhas das tabelas pedidas, em ordem estável, lidas direto do arquivo."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        out = {}
        for name in tables:
            if clients.table_exists(db, name):
                out[name] = sorted((tuple(dict(r).items()) for r in db.execute(f'SELECT * FROM "{name}"')), key=repr)
        out['meta'] = sorted(tuple(r) for r in db.execute('SELECT key,value FROM meta'))
        out['workplaces'] = sorted(tuple(r) for r in db.execute('SELECT id,name,mode,amount_cents,commission_divisor FROM workplaces'))
        return out
    finally:
        db.close()


def totals(state):
    keys = ('received_cents', 'pending_cents', 'mapped_cents', 'gap_cents', 'cash_gap_cents', 'monthly_received_cents', 'monthly_pending_cents',
            'monthly_gap_cents')
    return {key: state[key] for key in keys} | {'ledger': sorted((r['id'], r['amount_cents'], r['status'], r['income_category'], r['received_on'], r['due_on'])
                                                              for r in state['ledger'])}


def schema_of(path):
    db = sqlite3.connect(path)
    try:
        return clients.column_names(db, 'workplaces'), clients.table_exists(db, 'entry_terms')
    finally:
        db.close()


class ClientsMigrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / 'dados'
        self.db_path = self.folder / 'metas.sqlite3'

    def backups(self):
        return sorted((self.folder / 'backups').glob(clients.BACKUP_PREFIX + '*.sqlite3')) if (self.folder / 'backups').is_dir() else []

    def test_existing_records_are_identical_after_migration_with_a_verified_backup_first(self):
        build_main_database(self.folder)
        before = dump(self.db_path)
        before_totals = totals(ReadOnlyStore(self.folder, copy.deepcopy(CONFIG)).snapshot(DAY))  # leitura sem migrar
        self.assertEqual(schema_of(self.db_path), ({'id', 'name', 'mode', 'amount_cents', 'commission_divisor'}, False))

        store = Store(self.folder, copy.deepcopy(CONFIG))

        backups = self.backups()
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)
        copy_db = sqlite3.connect(backups[0])
        self.assertEqual(copy_db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        copy_db.close()
        self.assertEqual(dump(backups[0]), before, 'o backup é a base de antes, completa')
        self.assertEqual(schema_of(backups[0])[0], {'id', 'name', 'mode', 'amount_cents', 'commission_divisor'})

        after = dump(self.db_path)
        added = sorted(set(after.pop('meta')) - set(before['meta']))
        # A migração da issue #29 (earnings.migrate) roda na mesma abertura e deixa a marca dela também.
        self.assertEqual(added, [('schema_clientes', '1'), ('schema_trabalhos', '1')], 'só as marcas das migrações entram em meta')
        self.assertEqual(after, {k: v for k, v in before.items() if k != 'meta'}, 'nenhuma linha financeira mudou')
        self.assertEqual(schema_of(self.db_path), ({'id', 'name', 'mode', 'amount_cents', 'commission_divisor', 'category'}, True))
        with store.connection() as db:
            self.assertEqual({r['id']: r['category'] for r in db.execute('SELECT id,category FROM workplaces')},
                             {'rt166': 'freelance', 'aplus': 'freelance', 'bar-teste': 'freelance'})
            self.assertEqual(db.execute('SELECT COUNT(*) FROM entry_terms').fetchone()[0], 0, 'lançamentos antigos não ganham condições')
        self.assertEqual(totals(store.snapshot(DAY)), before_totals, 'recebido, a receber e metas iguais')
        self.assertEqual(totals(ReadOnlyStore(self.folder, copy.deepcopy(CONFIG)).snapshot(DAY)), before_totals)
        self.assertEqual({r['id']: r['income_category'] for r in store.snapshot(DAY)['ledger']}['e-projeto'], 'project')
        self.assertIn('entry_terms', store.export()['tables'])

        # Segunda abertura (outro deploy, outro processo): nada a fazer, nenhum backup novo.
        Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(len(self.backups()), 1)
        again = dump(self.db_path)
        again.pop('meta')
        self.assertEqual(again, {k: v for k, v in before.items() if k != 'meta'})

    def test_oldest_recovered_database_also_migrates(self):
        build_main_database(self.folder, oldest=True)
        before = dump(self.db_path)
        store = Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(len(self.backups()), 1)
        after = dump(self.db_path)
        for name in ('ledger', 'shifts', 'tickets', 'entry_versions', 'job_dates', 'agenda', 'workplaces'):
            self.assertEqual(after[name], before[name])
        self.assertEqual(store.snapshot(DAY)['workplaces'][0]['category'], 'freelance')

    def test_failed_backup_blocks_the_start_and_leaves_the_database_as_it_was(self):
        build_main_database(self.folder)
        before = dump(self.db_path)
        (self.folder / 'backups').write_text('não é uma pasta')  # a cópia não tem onde ser gravada
        with self.assertRaises(clients.ClientMigrationError):
            Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(schema_of(self.db_path), ({'id', 'name', 'mode', 'amount_cents', 'commission_divisor'}, False))
        self.assertEqual(dump(self.db_path), before)
        # Corrigido o problema, a próxima subida migra normalmente.
        (self.folder / 'backups').unlink()
        Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(len(self.backups()), 1)
        self.assertTrue(schema_of(self.db_path)[1])

    def test_backup_that_does_not_match_is_refused_and_removed(self):
        build_main_database(self.folder)
        before = dump(self.db_path)
        from unittest.mock import patch
        with patch('clients.backup_matches', return_value=False):  # cópia com uma linha a menos, por exemplo
            with self.assertRaises(clients.ClientMigrationError):
                Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(self.backups(), [], 'cópia que não confere não fica como backup')
        self.assertEqual(dump(self.db_path), before)
        self.assertFalse(schema_of(self.db_path)[1])

    def test_several_processes_opening_together_migrate_once(self):
        build_main_database(self.folder)
        before = dump(self.db_path)
        config = Path(self.tmp.name) / 'config.json'
        config.write_text(json.dumps(CONFIG))
        code = ('import json,sys;from domain import Store;'
                'Store(sys.argv[1],json.loads(open(sys.argv[2]).read()));print("ok")')
        env = {**os.environ, 'PYTHONPATH': str(ROOT)}
        workers = [subprocess.Popen([sys.executable, '-c', code, str(self.folder), str(config)], cwd=ROOT, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(5)]
        results = [worker.communicate(timeout=60) for worker in workers]
        self.assertEqual([worker.returncode for worker in workers], [0] * 5, [err for _, err in results])
        self.assertEqual(len(self.backups()), 1, 'só um processo faz o backup e a mudança')
        after = dump(self.db_path)
        after.pop('meta')
        self.assertEqual(after, {k: v for k, v in before.items() if k != 'meta'})
        self.assertEqual(schema_of(self.db_path)[0] >= {'category'}, True)

    def test_new_database_needs_no_backup(self):
        store = Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(self.backups(), [])
        self.assertEqual(schema_of(self.db_path), ({'id', 'name', 'mode', 'amount_cents', 'commission_divisor', 'category'}, True))
        self.assertEqual({p['id']: p['category'] for p in store.snapshot(DAY)['workplaces']}, {'rt166': 'freelance', 'aplus': 'freelance'})

    def test_public_read_of_a_database_not_yet_migrated_works(self):
        build_main_database(self.folder)
        state = ReadOnlyStore(self.folder, copy.deepcopy(CONFIG)).snapshot(DAY)
        self.assertEqual({p['category'] for p in state['workplaces']}, {'freelance'})
        public = public_state(ReadOnlyStore(self.folder, copy.deepcopy(CONFIG)))
        self.assertEqual({p['name'] for p in public['workplaces']}, {'RT166', 'A+ Gastronomia', 'Bar Teste'})
        self.assertEqual(schema_of(self.db_path)[1], False, 'a leitura pública não migra')



def load_revert_script():
    spec = importlib.util.spec_from_file_location('reverter_clientes', ROOT / 'scripts' / 'reverter_clientes.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RevertClientsSchemaTest(unittest.TestCase):
    """Revisão: depois da migração, o código anterior (INSERT de 5 valores em workplaces) não subia. A reversão documentada
    restaurava só o código; restaurar o backup antes-clientes perderia os lançamentos posteriores."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / 'dados'
        self.db_path = self.folder / 'metas.sqlite3'
        self.revert = load_revert_script()

    def use_new_code(self):
        """Base no formato da main, aberta pelo código novo (migra) e com lançamentos feitos depois da publicação."""
        build_main_database(self.folder)
        store = Store(self.folder, copy.deepcopy(CONFIG))
        project = store.add_workplace({'name': 'Cliente Alfa', 'category': 'project', 'mode': 'hourly', 'amount': '80'})
        store.apply(store.proposal({'kind': 'pending', 'income_category': 'project', 'workplace_id': project, 'hours': '3:30', 'date': DAY, 'label': 'Horas'}))
        store.apply(store.proposal({'kind': 'start', 'date': DAY, 'start_time': '08:00', 'workplace_id': project}))
        store.apply(store.proposal({'kind': 'close', 'date': DAY, 'end_time': '10:00'}))
        store.apply(store.proposal({'kind': 'payment', 'income_category': 'freelance', 'source': 'Bar Novo', 'amounts': ['90'], 'date': DAY, 'label': 'x',
                                    'new_workplace': {'mode': 'fixed', 'amount': '90'}}))
        return store

    def test_revert_keeps_every_entry_and_lets_the_old_code_insert_places_again(self):
        store = self.use_new_code()
        before = dump(self.db_path)
        before_totals = totals(store.snapshot(DAY))
        with store.connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM entry_terms').fetchone()[0], 3)
        # Sem --confirmar, nada muda.
        dry = self.revert.revert(self.folder)
        self.assertEqual((dry['done'], dry['project_clients'], dry['terms_rows']), (False, ['Cliente Alfa'], 3))
        self.assertEqual(dump(self.db_path), before)

        done = self.revert.revert(self.folder, confirm=True)
        self.assertTrue(done['done'])
        backup = Path(done['backup'])
        self.assertEqual((backup.parent, backup.stat().st_mode & 0o777), (self.folder / 'backups', 0o600))
        self.assertEqual(dump(backup), before, 'o backup é a base de antes da reversão')
        self.assertEqual(schema_of(self.db_path), ({'id', 'name', 'mode', 'amount_cents', 'commission_divisor'}, False))
        after = dump(self.db_path)
        self.assertEqual(sorted(set(before['meta']) - set(after['meta'])), [('schema_clientes', '1')], 'só a marca da migração sai de meta')
        self.assertEqual({k: v for k, v in after.items() if k != 'meta'}, {k: v for k, v in before.items() if k != 'meta'},
                         'lançamentos, turnos, comandas, agenda e locais (5 colunas) iguais')
        self.assertEqual(totals(ReadOnlyStore(self.folder, copy.deepcopy(CONFIG)).snapshot(DAY)), before_totals, 'recebido, a receber e metas iguais')
        db = sqlite3.connect(self.db_path)
        try:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            # O código anterior grava assim; antes da reversão: "table workplaces has 6 columns but 5 values were supplied".
            db.execute("INSERT OR IGNORE INTO workplaces VALUES('rt166','RT166','hourly',2200,11)")
            db.execute("INSERT INTO workplaces VALUES('novo','Local Novo','fixed',0,NULL)")
            db.rollback()
        finally:
            db.close()
        # Repetir não faz nada; o código novo, se subir de novo, migra outra vez com outro backup.
        self.assertFalse(self.revert.revert(self.folder, confirm=True)['done'])
        Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(schema_of(self.db_path)[1], True)
        self.assertEqual(len(list((self.folder / 'backups').glob(clients.BACKUP_PREFIX + '*.sqlite3'))), 2)

    def test_open_project_counter_or_failed_backup_change_nothing(self):
        store = self.use_new_code()
        project = next(p['id'] for p in store.snapshot(DAY)['workplaces'] if p['name'] == 'Cliente Alfa')
        store.apply(store.proposal({'kind': 'start', 'date': DAY, 'start_time': '11:00', 'workplace_id': project}))
        before = dump(self.db_path)
        with self.assertRaisesRegex(self.revert.RevertError, 'contador aberto do projeto Cliente Alfa'):
            self.revert.revert(self.folder, confirm=True)
        self.assertEqual(dump(self.db_path), before)
        answer(store, store.proposal({'kind': 'close', 'date': DAY, 'end_time': '12:00'}), same_job=False)  # outro trabalho do dia (issue #58)
        before = dump(self.db_path)
        from unittest.mock import patch
        with patch.object(self.revert, 'backup', side_effect=self.revert.RevertError('Não foi possível fazer o backup antes de reverter. Nada foi alterado.')):
            with self.assertRaisesRegex(self.revert.RevertError, 'backup'):
                self.revert.revert(self.folder, confirm=True)
        self.assertEqual(dump(self.db_path), before)
        self.assertEqual(schema_of(self.db_path)[1], True)

    def test_command_line(self):
        self.use_new_code()
        script = str(ROOT / 'scripts' / 'reverter_clientes.py')
        shown = subprocess.run([sys.executable, '-I', script, str(self.folder)], capture_output=True, text=True, timeout=60)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn('Nada foi alterado. Para reverter, rode de novo com --confirmar.', shown.stdout)
        done = subprocess.run([sys.executable, '-I', script, str(self.folder), '--confirmar'], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('Esquema revertido.', done.stdout)
        self.assertIn('Clientes de projeto que passam a aparecer como locais no código anterior: Cliente Alfa', done.stdout)
        self.assertEqual(schema_of(self.db_path)[0], {'id', 'name', 'mode', 'amount_cents', 'commission_divisor'})


if __name__ == '__main__':
    unittest.main()
