"""Migração da área "Meus trabalhos e ganhos" (issue #29) sobre uma base criada pelo código publicado da 3.5.0.

A base fictícia é criada pelo próprio código da 3.5.0 (commit publicado, tests/versao_350.py): ``workplaces.category``,
``entry_terms`` e ``schema_clientes=1``. O código atual migra essa base (backup uma vez, só tabelas novas) e o código da
3.5.0 ainda abre, lê e grava na base migrada, como numa volta de versão sem script de reversão. Pasta temporária, dados
fictícios, sem rede.
"""
import copy
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import importlib.util

import clients
import earnings
import versao_350
from domain import Store

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('reverter_clientes_trabalhos', ROOT / 'scripts' / 'reverter_clientes.py')
reverter_clientes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reverter_clientes)
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa Fictícia', seed=[], schedule=[])
FINANCIAL = ('ledger', 'workplaces', 'entry_terms', 'entry_versions', 'job_dates', 'shifts', 'agenda', 'entry_notes', 'tickets', 'payment_checks')

BASE_350 = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
bar = store.add_workplace({"name": "Bar Fictício", "category": "freelance", "mode": "hourly", "amount": "30"})
project = store.add_workplace({"name": "Projeto Fictício", "category": "project", "mode": "hourly", "amount": "80"})
for payload in ({"kind": "payment", "income_category": "freelance", "workplace_id": bar, "source": "Bar Fictício", "label": "Turno", "hours": "4",
                 "amounts": ["120"], "date": "2026-12-05", "work_date": "2026-12-05"},
                {"kind": "pending", "income_category": "project", "workplace_id": project, "hours": "2:30", "amounts": ["200"],
                 "label": "Horas", "date": "2026-12-28"},
                {"kind": "payment", "income_category": "salary", "source": "Empresa Fictícia", "label": "Salário", "amounts": ["3000"], "date": "2026-12-05"}):
    store.apply(store.proposal(payload))
store.command({"entity": "agenda", "action": "create", "request_key": "agenda-ficticia", "state": "confirmed", "workplace_id": bar, "date": "2026-12-27"})
print("ok")
'''

# Volta de versão: o código da 3.5.0 abre a base migrada, lê, lança e desfaz um lançamento que criou cliente (com acordo salvo).
USE_350 = r'''
import copy, json, sys
from pathlib import Path
code, data, config, created = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3]), sys.argv[4]
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
state = store.snapshot("2026-12-20")
result = {k: state[k] for k in ("received_cents", "pending_cents", "mapped_cents", "gap_cents", "monthly_received_cents", "monthly_pending_cents")}
result["ledger"] = sorted([r["id"], r["source"], r["amount_cents"], r["status"], r.get("income_category")] for r in state["ledger"])
result["workplaces"] = sorted(p["name"] for p in state["workplaces"])
pid = store.proposal({"kind": "payment", "income_category": "freelance", "source": "Bar Fictício", "label": "Depois da volta", "amounts": ["90"],
                      "date": "2026-12-20", "work_date": "2026-12-20"})
store.apply(pid)
with store.connection() as db:
    event = db.execute("SELECT id FROM action_events WHERE request_key=?", (created,)).fetchone()["id"]
result["undo"] = store.command({"action": "undo", "event_id": event, "request_key": "desfaz-na-350"})
result["after_undo"] = sorted(p["name"] for p in store.snapshot("2026-12-20")["workplaces"])
print(json.dumps(result))
'''


def run(script, *args):
    done = subprocess.run([sys.executable, '-I', '-c', script, *map(str, args)], cwd=str(args[0]), capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise AssertionError('o código da 3.5.0 falhou: ' + done.stderr.strip()[-800:])
    return done.stdout.strip().splitlines()[-1]


def dump(path):
    db = sqlite3.connect(path)
    try:
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {name: sorted(map(repr, db.execute(f'SELECT * FROM "{name}"'))) for name in names}
    finally:
        db.close()


class Migration350Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.code = Path(cls.tmp.name) / 'codigo-350'
        cls.code.mkdir()
        for name in versao_350.names():
            if '/' not in name and name.endswith('.py'):
                (cls.code / name).write_bytes(versao_350.read(name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.data = Path(tempfile.mkdtemp(dir=self.tmp.name)) / 'dados'
        self.db_path = self.data / 'metas.sqlite3'
        self.assertEqual(run(BASE_350, self.code, self.data, json.dumps(CONFIG)), 'ok')

    def backups(self):
        folder = self.data / 'backups'
        return sorted(folder.glob(earnings.BACKUP_PREFIX + '*.sqlite3')) if folder.is_dir() else []

    def test_base_from_350_migrates_once_without_touching_financial_tables_and_350_still_opens_it(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        self.assertIn('category', [r[1] for r in db.execute('PRAGMA table_info(workplaces)')], 'base no formato da 3.5.0')
        self.assertEqual(db.execute("SELECT value FROM meta WHERE key='schema_clientes'").fetchone()[0], '1')
        self.assertEqual(db.execute('SELECT COUNT(*) FROM entry_terms').fetchone()[0], 2)
        self.assertFalse(clients.table_exists(db, 'entry_details'))
        db.close()
        before = dump(self.db_path)

        # 1. Código novo: backup conferido uma vez, só as duas tabelas novas e a marca em meta.
        store = Store(self.data, copy.deepcopy(CONFIG))
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(dump(self.backups()[0]), before, 'o backup é a base da 3.5.0, completa')
        after = dump(self.db_path)
        self.assertEqual(sorted(set(after) - set(before)), ['client_agreements', 'entry_details'])
        self.assertEqual(sorted(set(after['meta']) - set(before['meta'])), [repr(('schema_trabalhos', '1'))])
        for name in before:
            if name != 'meta':
                self.assertEqual(after[name], before[name], f'{name} mudou na migração')
        for name in FINANCIAL:
            self.assertIn(name, before)
        Store(self.data, copy.deepcopy(CONFIG))
        self.assertEqual(len(self.backups()), 1, 'segunda abertura não faz outro backup')

        # 2. Uso com o código novo: cliente novo com serviço e duração, acordo salvo para ele.
        created = store.proposal({'kind': 'pending', 'income_category': 'project', 'source': 'Cliente Novo Fictício', 'label': 'Entrega',
                                  'amounts': ['500'], 'date': '2026-12-30', 'new_workplace': {'mode': 'fixed', 'amount': '500'},
                                  'service': 'Site', 'duration': '6'})
        store.apply(created)
        place = next(p for p in store.snapshot('2026-12-20')['workplaces'] if p['name'] == 'Cliente Novo Fictício')
        store.edit_agreement({'id': place['id'], 'payment_days': '10', 'notes': 'Pix', 'expected': {'payment_days': None, 'notes': ''}, 'request_key': 'acordo-1'})
        state = store.snapshot('2026-12-20')
        expected = {k: state[k] for k in ('received_cents', 'pending_cents', 'mapped_cents', 'gap_cents', 'monthly_received_cents', 'monthly_pending_cents')}
        ledger = sorted([r['id'], r['source'], r['amount_cents'], r['status'], r.get('income_category')] for r in state['ledger'])

        # 3. Volta para a 3.5.0 só com o código: abre, mostra os mesmos totais, lança e desfaz o lançamento que criou o cliente.
        result = json.loads(run(USE_350, self.code, self.data, json.dumps(CONFIG), created))
        self.assertEqual({k: result[k] for k in expected}, expected, 'a 3.5.0 lê os mesmos totais da base migrada')
        self.assertEqual(result['ledger'], json.loads(json.dumps(ledger)))
        self.assertIn('Cliente Novo Fictício', result['workplaces'])
        self.assertEqual(result['undo'].get('removed_workplace'), 'Cliente Novo Fictício',
                         'o acordo salvo não impede a 3.5.0 de tirar o cliente criado junto com o lançamento desfeito')
        self.assertNotIn('Cliente Novo Fictício', result['after_undo'])

        # 4. Código novo de novo: abre sem migrar outra vez; o que a 3.5.0 lançou está lá e o acordo órfão não aparece.
        again = Store(self.data, copy.deepcopy(CONFIG)).snapshot('2026-12-20')
        self.assertEqual(len(self.backups()), 1)
        self.assertTrue(any(r['label'] == 'Depois da volta' for r in again['ledger']))
        self.assertNotIn('Cliente Novo Fictício', [p['name'] for p in again['workplaces']])
        report = Store(self.data, copy.deepcopy(CONFIG)).earnings_report({'period': 'all'}, '2026-12-20')
        self.assertEqual(report['totals']['total_cents'], sum(r['amount_cents'] for r in again['ledger'] if r['status'] != 'cancelled'))


    def test_issue_34_revert_script_still_works_with_the_new_tables(self):
        store = Store(self.data, copy.deepcopy(CONFIG))
        place = next(p for p in store.snapshot('2026-12-20')['workplaces'] if p['name'] == 'Bar Fictício')
        store.edit_agreement({'id': place['id'], 'payment_days': '5', 'notes': '', 'expected': {'payment_days': None, 'notes': ''}, 'request_key': 'acordo-2'})
        store.apply(store.proposal({'kind': 'payment', 'income_category': 'freelance', 'source': 'Bar Fictício', 'label': 'Com serviço',
                                    'amounts': ['50'], 'date': '2026-12-06', 'work_date': '2026-12-06', 'service': 'Garçom', 'duration': '2'}))
        before = dump(self.db_path)
        result = reverter_clientes.revert(self.data, confirm=True)
        self.assertTrue(result['done'], result['message'])
        after = dump(self.db_path)
        for name in ('entry_details', 'client_agreements', 'ledger'):
            self.assertEqual(after[name], before[name], f'{name} mudou na reversão da #34')
        db = sqlite3.connect(self.db_path)
        self.assertEqual((db.execute('PRAGMA integrity_check').fetchone()[0], db.execute('PRAGMA foreign_key_check').fetchall()), ('ok', []))
        db.close()


if __name__ == '__main__':
    unittest.main()
