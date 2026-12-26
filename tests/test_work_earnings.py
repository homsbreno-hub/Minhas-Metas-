"""Meus trabalhos e ganhos (issue #29): migração, serviço e duração, acordo por cliente, consulta e planilha.

Banco temporário e dados fictícios ("Bar Exemplo", "Buffet Exemplo", "Cliente Exemplo"). Nenhuma rede além do servidor
local em 127.0.0.1 dos testes de rota. A lista segue os testes mínimos da issue: local sem trabalhos; local com recebidos e
a receber; serviço com duração; projeto sem duração; turno com tempo zero ou inválido; trabalho cancelado; períodos
diferentes; mudança de acordo sem afetar antigos; conferência de totais e médias; abertura do XLSX; arquivo batendo com os
filtros. (A abertura do PDF e o celular e computador ficam em tests/browser/work-earnings.cjs.)
"""
import copy
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

import clients
import earnings
import server
import xlsx
from domain import Store
from public_server import ReadOnlyStore
from same_job_answer import answer

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 300000})
DAY = '2026-12-20'
MAIN = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
RELS = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
PACKAGE = '{http://schemas.openxmlformats.org/package/2006/relationships}'
TYPES = '{http://schemas.openxmlformats.org/package/2006/content-types}'


def read_xlsx(data):
    """Abre a planilha como um leitor de Excel abriria: zip íntegro, todo XML bem formado, cada parte declarada.

    Devolve {aba: [[valores da linha]]}, com texto como str e números como float.
    """
    archive = zipfile.ZipFile(io.BytesIO(data))
    assert archive.testzip() is None, 'zip corrompido'
    parts = {name: ElementTree.fromstring(archive.read(name)) for name in archive.namelist()}  # falha se algum XML for inválido
    declared = {item.get('PartName').lstrip('/') for item in parts['[Content_Types].xml'].iter(TYPES + 'Override')}
    assert declared == {n for n in archive.namelist() if not n.endswith('.rels') and n != '[Content_Types].xml'}, declared
    assert [r.get('Target') for r in parts['_rels/.rels'].iter(PACKAGE + 'Relationship')][0] == 'xl/workbook.xml'
    targets = {r.get('Id'): r.get('Target') for r in parts['xl/_rels/workbook.xml.rels'].iter(PACKAGE + 'Relationship')}
    sheets = {}
    for sheet in parts['xl/workbook.xml'].iter(MAIN + 'sheet'):
        root = parts['xl/' + targets[sheet.get(RELS + 'id')]]
        rows = []
        for row in root.iter(MAIN + 'row'):
            values = {}
            for cell in row.iter(MAIN + 'c'):
                column = ''.join(ch for ch in cell.get('r') if ch.isalpha())
                index = 0
                for ch in column:
                    index = index * 26 + ord(ch) - 64
                if cell.get('t') == 'inlineStr':
                    values[index - 1] = ''.join(t.text or '' for t in cell.iter(MAIN + 't'))
                else:
                    values[index - 1] = float(cell.find(MAIN + 'v').text)
            rows.append([values.get(i) for i in range(max(values) + 1)] if values else [])
        sheets[sheet.get('name')] = rows
    return sheets


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        clock = patch('domain.today', return_value=DAY)
        clock.start()
        self.addCleanup(clock.stop)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))

    def client(self, name, category, mode, amount):
        return self.store.add_workplace({'name': name, 'category': category, 'mode': mode, 'amount': amount})

    def launch(self, **payload):
        pid = self.store.proposal(payload)
        self.store.apply(pid)
        with self.store.connection() as db:
            return db.execute("SELECT entity_id FROM action_events WHERE request_key=?", (pid,)).fetchone()['entity_id']

    def report(self, **filters):
        return self.store.earnings_report(filters, DAY)

    def financial(self):
        tables = self.store.export()['tables']
        return {name: tables[name] for name in ('ledger', 'entry_terms', 'entry_versions', 'job_dates', 'shifts', 'agenda', 'entry_notes')}


class Scenario(Base):
    """Base fictícia de dezembro de 2026 com os casos mínimos da issue."""

    def setUp(self):
        super().setUp()
        self.bar = self.client('Bar Exemplo', 'freelance', 'hourly', '30')
        self.buffet = self.client('Buffet Exemplo', 'freelance', 'fixed', '250')
        self.project = self.client('Cliente Exemplo', 'project', 'hourly', '80')
        self.empty = self.client('Local Sem Trabalhos', 'freelance', 'fixed', '0')
        # Serviço com duração (horas do cliente por hora): 5h × R$ 30 = R$ 150, recebido.
        self.e_bar = self.launch(kind='payment', income_category='freelance', workplace_id=self.bar, source='Bar Exemplo', label='Turno', hours='5',
                                 amounts=['150'], date='2026-12-06', work_date='2026-12-05', service='Garçom')
        # Valor fixo com duração informada (6h), recebido; e outro a receber sem duração.
        self.e_buffet = self.launch(kind='payment', income_category='freelance', workplace_id=self.buffet, source='Buffet Exemplo', label='Casamento',
                                    amounts=['250'], date='2026-12-10', work_date='2026-12-09', service='Garçom', duration='6')
        self.e_buffet_due = self.launch(kind='pending', income_category='freelance', workplace_id=self.buffet, source='Buffet Exemplo', label='Formatura',
                                        amounts=['250'], date='2026-12-28', work_date='2026-12-19', service='Copa')
        # Projeto por hora a receber (3h30 × R$ 80 = R$ 280) e projeto sem duração, recebido.
        self.e_project = self.launch(kind='pending', income_category='project', workplace_id=self.project, source='Cliente Exemplo', label='Suporte',
                                     hours='3:30', amounts=['280'], date='2026-12-30', service='Site da loja')
        self.e_old_project = self.launch(kind='payment', income_category='project', source='Projeto Antigo', label='Entrega', amounts=['1200'], date='2026-12-03')
        # Mês anterior, com duração.
        self.e_nov = self.launch(kind='payment', income_category='freelance', workplace_id=self.bar, source='Bar Exemplo', label='Novembro', hours='4',
                                 amounts=['120'], date='2026-11-20', work_date='2026-11-19', service='Garçom')
        # Cancelado: fora dos totais, preservado na lista.
        self.e_cancelled = self.launch(kind='pending', income_category='freelance', workplace_id=self.bar, source='Bar Exemplo', label='Cancelado',
                                       amounts=['90'], date='2026-12-15', work_date='2026-12-14')
        row = next(r for r in self.store.snapshot(DAY)['ledger'] if r['id'] == self.e_cancelled)
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': 'cancela-1'})
        # Turnos antigos com tempo zero e com fim antes do início, gravados direto (o contador de hoje recusa os dois).
        with self.store.connection() as db:
            for ident, start, end, amount in (('zero', '2026-12-11T18:00:00-03:00', '2026-12-11T18:00:00-03:00', 5000),
                                              ('invertido', '2026-12-12T18:00:00-03:00', '2026-12-12T17:00:00-03:00', 6000)):
                db.execute("INSERT INTO shifts(id,started_at,ended_at,status,workplace_id,source,rate_cents,fixed_cents,commission_divisor) VALUES(?,?,?,'closed',?,?,0,?,NULL)",
                           (ident, start, end, self.bar, 'Bar Exemplo', amount))
                db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)', ('turno-' + ident, 'Bar Exemplo', 'Turno antigo', amount, 'received', start[:10], None,
                                                                              ident, start, 'antigo-' + ident))


class MigrationTest(unittest.TestCase):
    """Base no formato anterior (issue #34 já aplicada, sem as tabelas da #29): backup, nada muda, uma vez só."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / 'dados'
        self.db_path = self.folder / 'metas.sqlite3'
        with patch('domain.today', return_value=DAY):
            store = Store(self.folder, copy.deepcopy(CONFIG))
            bar = store.add_workplace({'name': 'Bar Exemplo', 'category': 'freelance', 'mode': 'hourly', 'amount': '30'})
            for payload in (dict(kind='payment', income_category='freelance', workplace_id=bar, source='Bar Exemplo', label='Turno', hours='4', amounts=['120'], date='2026-12-05', work_date='2026-12-05'),
                            dict(kind='pending', income_category='project', source='Projeto Antigo', label='Entrega', amounts=['900'], date='2026-12-28'),
                            dict(kind='payment', income_category='salary', source='Empresa Exemplo', label='Salário', amounts=['3000'], date='2026-12-05')):
                store.apply(store.proposal(payload))
            store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'ag-1', 'state': 'confirmed', 'workplace_id': bar, 'date': '2026-12-27'})
        db = sqlite3.connect(self.db_path)
        db.execute('DROP TABLE entry_details')
        db.execute('DROP TABLE client_agreements')
        db.execute("DELETE FROM meta WHERE key='schema_trabalhos'")
        db.commit()
        db.close()
        for old in (self.folder / 'backups').glob('*'):
            old.unlink()

    def dump(self, path=None):
        db = sqlite3.connect(path or self.db_path)
        try:
            names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            return {name: sorted(map(repr, db.execute(f'SELECT * FROM "{name}"'))) for name in names}
        finally:
            db.close()

    def backups(self):
        return sorted((self.folder / 'backups').glob(earnings.BACKUP_PREFIX + '*.sqlite3')) if (self.folder / 'backups').is_dir() else []

    def totals(self, state):
        keys = ('received_cents', 'pending_cents', 'mapped_cents', 'gap_cents', 'monthly_received_cents', 'monthly_pending_cents', 'monthly_gap_cents')
        return {k: state[k] for k in keys}, sorted((r['id'], r['amount_cents'], r['status'], r['income_category'], r['received_on'], r['due_on']) for r in state['ledger'])

    def test_backup_first_and_no_financial_row_changes(self):
        before = self.dump()
        before_totals = self.totals(ReadOnlyStore(self.folder, copy.deepcopy(CONFIG)).snapshot(DAY))  # leitura sem migrar
        store = Store(self.folder, copy.deepcopy(CONFIG))
        backups = self.backups()
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.dump(backups[0]), before, 'o backup é a base de antes, completa')
        after = self.dump()
        self.assertEqual(sorted(set(after) - set(before)), ['client_agreements', 'entry_details'])
        self.assertEqual(after['entry_details'], [], 'lançamentos antigos não ganham serviço nem duração')
        self.assertEqual(after['client_agreements'], [])
        added = sorted(set(after['meta']) - set(before['meta']))
        self.assertEqual(added, [repr(('schema_trabalhos', '1'))])
        for name in before:
            if name != 'meta':
                self.assertEqual(after[name], before[name], f'{name} mudou')
        self.assertEqual(self.totals(store.snapshot(DAY)), before_totals, 'recebido, a receber e metas iguais')
        # Segunda abertura: nada a fazer, nenhum backup novo.
        Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(self.dump(), after)

    def test_failed_backup_blocks_the_start_and_leaves_the_database_as_it_was(self):
        before = self.dump()
        if (self.folder / 'backups').exists():
            (self.folder / 'backups').rmdir()
        (self.folder / 'backups').write_text('não é uma pasta')
        with self.assertRaises(earnings.WorkMigrationError) as raised:
            Store(self.folder, copy.deepcopy(CONFIG))
        self.assertIn('trabalhos e ganhos', str(raised.exception))
        self.assertEqual(self.dump(), before)
        (self.folder / 'backups').unlink()
        Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(len(self.backups()), 1)

    def test_backup_that_does_not_match_is_refused_and_removed(self):
        before = self.dump()
        with patch('clients.backup_matches', return_value=False):
            with self.assertRaises(earnings.WorkMigrationError):
                Store(self.folder, copy.deepcopy(CONFIG))
        self.assertEqual(self.backups(), [])
        self.assertEqual(self.dump(), before)

    def test_several_processes_opening_together_migrate_once(self):
        before = self.dump()
        config = Path(self.tmp.name) / 'config.json'
        config.write_text(json.dumps(CONFIG))
        code = 'import json,sys;from domain import Store;Store(sys.argv[1],json.loads(open(sys.argv[2]).read()));print("ok")'
        env = {**os.environ, 'PYTHONPATH': str(ROOT)}
        workers = [subprocess.Popen([sys.executable, '-c', code, str(self.folder), str(config)], cwd=ROOT, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(5)]
        results = [worker.communicate(timeout=60) for worker in workers]
        self.assertEqual([worker.returncode for worker in workers], [0] * 5, [err for _, err in results])
        self.assertEqual(len(self.backups()), 1, 'só um processo faz o backup e a mudança')
        after = self.dump()
        for name in before:
            if name != 'meta':
                self.assertEqual(after[name], before[name])

    def test_public_read_of_a_database_not_yet_migrated_works(self):
        state = ReadOnlyStore(self.folder, copy.deepcopy(CONFIG)).snapshot(DAY)
        self.assertEqual({r['service'] for r in state['ledger']}, {None})
        self.assertEqual(sorted(r['duration_minutes'] for r in state['ledger'] if r['duration_minutes']), [240], 'horas da #34 contam como duração')
        self.assertEqual({p['payment_days'] for p in state['workplaces']}, {None})
        self.assertFalse(clients.table_exists(sqlite3.connect(self.db_path), 'entry_details'), 'a leitura pública não migra')

    def test_details_table_without_the_previous_column_gains_it_and_undo_works(self):
        # Revisão do PR #53: base aberta por um commit anterior desta branch (entry_details sem "previous") não ganhava a
        # coluna, e o desfazer quebrava com erro 500.
        Store(self.folder, copy.deepcopy(CONFIG))
        db = sqlite3.connect(self.db_path)
        db.execute('DROP TABLE entry_details')
        db.execute("CREATE TABLE entry_details(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),service TEXT,minutes INTEGER,request_key TEXT,created_at TEXT NOT NULL)")
        entry = db.execute("SELECT id FROM ledger WHERE label='Entrega'").fetchone()[0]
        db.execute("INSERT INTO entry_details VALUES(?,?,?,?,?)", (entry, 'Site', 60, 'antiga', '2026-12-01T10:00:00-03:00'))
        db.commit()
        db.close()
        before = len(self.backups())
        with patch('domain.today', return_value=DAY):
            store = Store(self.folder, copy.deepcopy(CONFIG))
            db = sqlite3.connect(self.db_path)
            self.assertIn('previous', [row[1] for row in db.execute('PRAGMA table_info(entry_details)')])
            self.assertEqual(db.execute('SELECT service,minutes FROM entry_details WHERE entry_id=?', (entry,)).fetchone(), ('Site', 60))
            db.close()
            self.assertEqual(len(self.backups()), before + 1, 'backup antes de mudar o esquema')
            pid = store.proposal({'kind': 'payment', 'income_category': 'freelance', 'source': 'Bar Exemplo', 'label': 'Novo', 'amounts': ['50'],
                                  'date': '2026-12-06', 'work_date': '2026-12-06', 'service': 'Garçom', 'duration': '2'})
            store.apply(pid)
            with store.connection() as conn:
                event = conn.execute('SELECT id FROM action_events WHERE request_key=?', (pid,)).fetchone()['id']
            self.assertTrue(store.command({'action': 'undo', 'event_id': event, 'request_key': 'desfaz-novo'})['undone'])
            Store(self.folder, copy.deepcopy(CONFIG))
            self.assertEqual(len(self.backups()), before + 1, 'com a coluna, nada mais a fazer')

    def test_new_database_needs_no_backup(self):
        Store(Path(self.tmp.name) / 'nova', copy.deepcopy(CONFIG))
        self.assertFalse((Path(self.tmp.name) / 'nova' / 'backups').exists())


class DetailsTest(Base):
    def details(self, entry_id):
        with self.store.connection() as db:
            row = db.execute('SELECT service,minutes FROM entry_details WHERE entry_id=?', (entry_id,)).fetchone()
        return tuple(row) if row else None

    def test_service_and_duration_are_optional_and_saved_only_on_new_entries(self):
        plain = self.launch(kind='payment', income_category='salary', source='Empresa Exemplo', label='Salário', amounts=['3000'], date='2026-12-05')
        self.assertIsNone(self.details(plain), 'sem serviço nem duração, nada é gravado')
        done = self.launch(kind='payment', income_category='freelance', source='Evento Exemplo', label='Evento', amounts=['200'], date='2026-12-05',
                           work_date='2026-12-05', service='  Garçom   em evento ', duration='3,5')
        self.assertEqual(self.details(done), ('Garçom em evento', 210))
        row = next(r for r in self.store.snapshot(DAY)['ledger'] if r['id'] == done)
        self.assertEqual((row['service'], row['duration_minutes'], row['duration_source']), ('Garçom em evento', 210, 'informed'))
        old = next(r for r in self.store.snapshot(DAY)['ledger'] if r['id'] == plain)
        self.assertEqual((old['service'], old['duration_minutes']), (None, None))

    def test_invalid_details_are_refused_and_nothing_is_written(self):
        before = self.financial()
        bar = self.client('Bar Exemplo', 'freelance', 'hourly', '30')
        cases = ((dict(duration='abc'), 'Escreva a duração como 3:30 ou 3,5.'), (dict(duration='25'), 'entre 1 minuto e 24 horas'),
                 (dict(duration='0'), 'entre 1 minuto e 24 horas'), (dict(service='x' * 101), 'até 100 caracteres'),
                 (dict(service=12), 'como texto'), (dict(workplace_id=bar, source='Bar Exemplo', hours='2', duration='2'), 'tempo uma vez só'))
        for extra, message in cases:
            with self.subTest(extra=extra):
                payload = {**dict(kind='pending', income_category='freelance', source='Evento Exemplo', label='x', amounts=['60'], date='2026-12-25',
                                  work_date='2026-12-19'), **extra}
                with self.assertRaisesRegex(ValueError, message):
                    self.store.proposal(payload)
        with self.assertRaisesRegex(ValueError, 'lançamento de valor'):
            self.store.proposal({'kind': 'close', 'date': DAY, 'end_time': '10:00', 'service': 'Garçom'})
        self.assertEqual(self.financial(), before)

    def test_hours_of_an_hourly_client_are_the_duration(self):
        bar = self.client('Bar Exemplo', 'freelance', 'hourly', '30')
        entry = self.launch(kind='payment', income_category='freelance', workplace_id=bar, source='Bar Exemplo', label='Turno', hours='2:30',
                            amounts=['75'], date='2026-12-05', work_date='2026-12-05')
        row = next(r for r in self.store.snapshot(DAY)['ledger'] if r['id'] == entry)
        self.assertEqual((row['duration_minutes'], row['duration_source'], row['client_id']), (150, 'hours', bar))

    def test_card_edit_accepts_service_and_duration(self):
        pid = self.store.proposal(dict(kind='pending', income_category='freelance', source='Evento Exemplo', label='x', amounts=['60'], date='2026-12-25', work_date='2026-12-19'))
        with self.assertRaisesRegex(ValueError, 'duração'):
            self.store.edit_proposal(pid, {'duration': 'muito'}, 0)
        self.store.edit_proposal(pid, {'service': 'Copa', 'duration': '2'}, 0)
        self.store.apply(pid, None, 1)
        row = self.store.snapshot(DAY)['ledger'][0]
        self.assertEqual((row['service'], row['duration_minutes']), ('Copa', 120))

    def test_agenda_completion_records_the_worked_time_and_undo_removes_it(self):
        bar = self.client('Bar Exemplo', 'freelance', 'hourly', '30')
        buffet = self.client('Buffet Exemplo', 'freelance', 'fixed', '250')
        made = [self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': f'ag-{n}', 'state': 'confirmed', 'workplace_id': place, 'date': '2026-12-18'})
                for n, place in ((1, bar), (2, buffet))]
        jobs = {job['workplace_id']: job for job in self.store.snapshot(DAY)['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'complete', 'request_key': 'fim-1', 'id': jobs[bar]['id'], 'revision': jobs[bar]['revision'],
                            'start_time': '18:00', 'end_time': '23:30', 'date': '2026-12-26', 'service': 'Garçom', 'duration': '9'})
        result = self.store.command({'entity': 'agenda', 'action': 'complete', 'request_key': 'fim-2', 'id': jobs[buffet]['id'], 'revision': jobs[buffet]['revision'],
                                     'amount': '250', 'date': '2026-12-26', 'duration': '7'})
        rows = {r['source']: r for r in self.store.snapshot(DAY)['ledger']}
        self.assertEqual((rows['Bar Exemplo']['duration_minutes'], rows['Bar Exemplo']['service'], rows['Bar Exemplo']['amount_cents']), (330, 'Garçom', 16500),
                         'por hora vale a chegada até a saída, não a duração digitada')
        self.assertEqual((rows['Buffet Exemplo']['duration_minutes'], rows['Buffet Exemplo']['service']), (420, None))
        self.store.command({'action': 'undo', 'event_id': result['event_id'], 'request_key': 'desfaz-2'})
        rows = {r['source']: r for r in self.store.snapshot(DAY)['ledger']}
        self.assertEqual(rows['Buffet Exemplo']['duration_minutes'], None, 'o desfazer tira a duração gravada pela ação')
        with self.assertRaisesRegex(ValueError, '24 horas'):
            job = next(j for j in self.store.snapshot(DAY)['schedule'] if j['workplace_id'] == buffet)
            self.store.command({'entity': 'agenda', 'action': 'complete', 'request_key': 'fim-3', 'id': job['id'], 'revision': job['revision'], 'amount': '250',
                                'date': '2026-12-26', 'duration': '30'})
        self.assertTrue(made)


class DetailsUndoTest(Base):
    def test_undoing_an_agenda_completion_restores_the_details_the_entry_already_had(self):
        # Revisão da #29: a conclusão da agenda sobre um lançamento agendado que já tinha serviço sobrescrevia a linha, e o
        # desfazer (que apagava só linhas com a chave da ação) deixava o serviço e a duração da ação desfeita.
        buffet = self.client('Buffet Exemplo', 'freelance', 'fixed', '250')
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'ag-x', 'state': 'confirmed', 'workplace_id': buffet,
                            'date': '2026-12-18', 'amount': '250', 'payment_date': '2026-12-19'})
        job = next(j for j in self.store.snapshot(DAY)['schedule'] if j['workplace_id'] == buffet)
        entry = job['entry_id']
        self.assertTrue(entry, 'agenda com valor cria o lançamento agendado')
        with self.store.connection() as db:
            earnings.record_details(db, entry, 'Garçom', None, 'lancamento-antes')
        row = lambda: next(r for r in self.store.snapshot(DAY)['ledger'] if r['id'] == entry)
        result = self.store.command({'entity': 'agenda', 'action': 'complete', 'request_key': 'fim-x', 'id': job['id'], 'revision': job['revision'],
                                     'amount': '250', 'date': '2026-12-26', 'service': 'Copeiro', 'duration': '3'})
        self.assertEqual((row()['status'], row()['service'], row()['duration_minutes']), ('pending', 'Copeiro', 180))
        self.store.command({'action': 'undo', 'event_id': result['event_id'], 'request_key': 'desfaz-x'})
        self.assertEqual((row()['status'], row()['service'], row()['duration_minutes']), ('scheduled', 'Garçom', None),
                         'o desfazer volta ao serviço de antes e tira a duração da ação desfeita')
        with self.store.connection() as db:
            earnings.forget_details(db, 'lancamento-antes')
        self.assertEqual(row()['service'], None, 'o desfazer da ação que criou a linha ainda a remove')


class RealShiftTimeTest(Base):
    """Revisão do PR #53: a duração estimada no lançamento não pode prevalecer sobre o tempo real do contador. Com a 3.6.0, o turno é
    só de trabalho por hora (#45) e o encerramento pergunta "É o mesmo trabalho?" (#58): com "Sim", o lançado maior que o turno fica
    com o próprio valor (decisões 3 e 5) e o tempo real do turno vira a duração dele."""

    def close_on(self, place, start, end):
        self.store.apply(self.store.proposal({'kind': 'start', 'workplace_id': place, 'date': '2026-12-18', 'start_time': start}))
        pid = self.store.proposal({'kind': 'close', 'date': '2026-12-18', 'end_time': end})
        answer(self.store, pid, same_job=True)
        return pid

    def entry(self, label=None):
        rows = [r for r in self.store.snapshot(DAY)['ledger'] if r['status'] != 'cancelled']
        return rows[0] if label is None else next(r for r in rows if r['label'] == label)

    def receive(self, row):
        self.store.command({'entity': 'ledger', 'action': 'receive', 'request_key': 'recebe-' + row['id'], 'id': row['id'],
                            'revision': row['revision'], 'date': '2026-12-19'})

    def test_freelance_shift_reusing_a_scheduled_entry_uses_the_real_time(self):
        # Bar Exemplo (R$ 30/h): R$ 300 agendados com 8h estimadas; turno das 19h às 23h (4h × 30 = 120), "Sim": o lançado maior fica
        # com os 300 e passa a a receber; a duração vira as 4h reais.
        bar = self.client('Bar Exemplo', 'freelance', 'hourly', '30')
        self.launch(kind='scheduled', income_category='freelance', workplace_id=bar, source='Bar Exemplo', label='Evento',
                    amounts=['300'], date='2026-12-28', work_date='2026-12-18', duration='8')
        pid = self.close_on(bar, '19:00', '23:00')
        row = self.entry()
        self.assertEqual((row['status'], row['amount_cents'], row['duration_minutes']), ('pending', 30000, 240), 'o turno real teve 4h, não as 8h estimadas')
        # Desfazer o fechamento volta à duração estimada; o fechamento de novo volta ao tempo real.
        with self.store.connection() as db:
            event = db.execute("SELECT id FROM action_events WHERE entity='shift' AND request_key=?", (pid,)).fetchone()['id']
        self.store.command({'action': 'undo', 'event_id': event, 'request_key': 'desfaz-fechamento'})
        self.assertEqual((self.entry()['status'], self.entry()['duration_minutes']), ('scheduled', 480))
        with self.store.connection() as db:
            earnings.record_details(db, row['id'], None, 240, 'refeito')
        self.receive(self.entry())
        t = self.report()['totals']
        # À mão: R$ 300,00 recebidos em 4 horas = R$ 75,00 por hora.
        self.assertEqual((t['minutes'], t['received_minutes'], t['hourly_cents']), (240, 240, 7500))

    def test_hourly_project_counter_reusing_a_scheduled_entry_uses_the_real_time(self):
        # Projeto por hora (R$ 100/h): R$ 800 agendados com 8h estimadas; contador das 9h às 11h (2h = 200), "Sim": o lançado maior fica
        # com os 800 (decisão 5) e a duração vira as 2h reais.
        project = self.client('Cliente Exemplo', 'project', 'hourly', '100')
        self.launch(kind='scheduled', income_category='project', workplace_id=project, source='Cliente Exemplo', label='Sprint',
                    amounts=['800'], date='2026-12-28', work_date='2026-12-18', duration='8')
        self.close_on(project, '09:00', '11:00')
        row = self.entry()
        self.assertEqual((row['amount_cents'], row['duration_minutes']), (80000, 120))
        self.receive(row)
        t = self.report()['totals']
        # À mão: R$ 800,00 recebidos em 2 horas = R$ 400,00 por hora.
        self.assertEqual((t['minutes'], t['hourly_cents']), (120, 40000))

    def test_prepaid_work_closed_by_the_counter_uses_the_real_time(self):
        # Bar Exemplo (R$ 30/h): R$ 300 pagos antes do trabalho, com 10h estimadas; turno das 18h às 23h (5h = 150), "Sim": um
        # lançamento só, os 300 recebidos (lançado maior), com as 5h reais.
        bar = self.client('Bar Exemplo', 'freelance', 'hourly', '30')
        self.launch(kind='payment', income_category='freelance', workplace_id=bar, source='Bar Exemplo', label='Pago antes',
                    amounts=['300'], date='2026-12-17', work_date='2026-12-18', duration='10')
        self.close_on(bar, '18:00', '23:00')
        rows = [r for r in self.store.snapshot(DAY)['ledger'] if r['status'] != 'cancelled']
        self.assertEqual([(r['status'], r['amount_cents'], r['duration_minutes']) for r in rows], [('received', 30000, 300)],
                         'pago antes: um lançamento só, com as 5h reais')
        t = self.report()['totals']
        self.assertEqual((t['minutes'], t['hourly_cents']), (300, 6000))


class ReportTest(Scenario):
    def test_totals_and_averages_of_the_current_month(self):
        r = self.report()
        t = r['totals']
        self.assertEqual(r['labels']['period'], 'Dezembro de 2026')
        self.assertEqual((r['filters']['from'], r['filters']['to']), ('2026-12-01', '2026-12-31'))
        # Recebido em dezembro: 150 + 250 + 1200 + turnos antigos 50 + 60. A receber: 250 + 280. Cancelado fora.
        self.assertEqual((t['received_cents'], t['pending_cents'], t['scheduled_cents'], t['to_receive_cents'], t['total_cents']),
                         (171000, 53000, 0, 53000, 224000))
        self.assertEqual((t['count'], t['cancelled_count'], t['cancelled_cents']), (7, 1, 9000))
        # Duração conhecida: 5h (horas), 6h (informada), 3h30 (projeto). Sem tempo: projeto antigo, formatura e os dois turnos inválidos.
        self.assertEqual((t['minutes'], t['timed_count'], t['untimed_count']), (870, 3, 4))
        # Média = recebido com tempo (150 + 250) ÷ horas desses (11h) = R$ 36,36/h. Projeção inclui os R$ 280 a receber em 3h30.
        self.assertEqual((t['received_timed_cents'], t['received_minutes'], t['hourly_cents']), (40000, 660, 3636))
        self.assertEqual((t['projected_timed_cents'], t['projected_hourly_cents']), (68000, 4690))
        ids = [row['id'] for row in r['rows']]
        self.assertIn(self.e_cancelled, ids, 'cancelado continua na lista')
        self.assertNotIn(self.e_nov, ids)

    def test_shift_with_zero_or_inconsistent_time_has_no_duration(self):
        rows = {row['id']: row for row in self.report()['rows']}
        self.assertEqual((rows['turno-zero']['duration_minutes'], rows['turno-invertido']['duration_minutes']), (None, None))

    def test_by_client_and_by_service(self):
        r = self.report()
        clients_ = {item['name']: item for item in r['by_client']}
        self.assertEqual((clients_['Bar Exemplo']['received_cents'], clients_['Bar Exemplo']['cancelled_count'], clients_['Bar Exemplo']['hourly_cents']), (26000, 1, 3000))
        self.assertEqual((clients_['Buffet Exemplo']['received_cents'], clients_['Buffet Exemplo']['to_receive_cents'], clients_['Buffet Exemplo']['hourly_cents']),
                         (25000, 25000, 4167))
        self.assertEqual((clients_['Cliente Exemplo']['received_cents'], clients_['Cliente Exemplo']['hourly_cents'], clients_['Cliente Exemplo']['projected_hourly_cents']),
                         (0, None, 8000), 'só a receber: sem média, com projeção')
        services = {item['name']: item for item in r['by_service']}
        self.assertEqual(services['Garçom']['hourly_cents'], 3636)
        self.assertTrue(services['Sem classificação']['unclassified'])
        self.assertEqual(services['Sem classificação']['count'], 3, 'antigos e sem serviço: nada é classificado por suposição')
        agreements = {c['name']: c for c in r['clients']}
        self.assertEqual((agreements['Local Sem Trabalhos']['count'], agreements['Local Sem Trabalhos']['received_cents']), (0, 0))

    def test_client_without_work_and_filters(self):
        empty = self.report(source='Local Sem Trabalhos')
        self.assertEqual((empty['rows'], empty['totals']['total_cents'], empty['totals']['hourly_cents'], empty['by_client']), ([], 0, None, []))
        project = self.report(source='Projeto Antigo')
        self.assertEqual((project['totals']['received_cents'], project['totals']['untimed_count'], project['totals']['hourly_cents']), (120000, 1, None))
        self.assertEqual([r['id'] for r in self.report(service=earnings.NO_SERVICE, income_category='project')['rows']], [self.e_old_project])
        self.assertEqual({r['id'] for r in self.report(service='Garçom')['rows']}, {self.e_bar, self.e_buffet})
        self.assertEqual([r['id'] for r in self.report(status='cancelled')['rows']], [self.e_cancelled])
        self.assertEqual(self.report(status='cancelled')['totals']['total_cents'], 0)
        self.assertEqual({r['id'] for r in self.report(status='pending')['rows']}, {self.e_buffet_due, self.e_project})
        # Revisão do PR #53: cliente ou serviço que sumiu (lançamento desfeito) é consulta vazia, não erro.
        for gone in ({'source': 'Ninguém'}, {'service': 'Inexistente'}):
            with self.subTest(gone=gone):
                empty = self.report(**gone)
                self.assertEqual((empty['rows'], empty['totals']['total_cents'], empty['totals']['count']), ([], 0, 0))
        for bad, message in (({'period': 'semana'}, 'período válido'), ({'period': 'range', 'from': '2026-12-10', 'to': '2026-12-01'}, 'anterior ou igual'),
                             ({'period': 'range', 'from': '', 'to': '2026-12-01'}, 'data inicial'), ({'status': 'pago'}, 'opção válida'),
                             ({'income_category': 'outro'}, 'tipo de renda')):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, message):
                self.report(**bad)

    def test_different_periods(self):
        previous = self.report(period='previous')
        self.assertEqual((previous['labels']['period'], [r['id'] for r in previous['rows']]), ('Novembro de 2026', [self.e_nov]))
        self.assertEqual(previous['totals']['hourly_cents'], 3000)
        window = self.report(period='range', **{'from': '2026-12-05', 'to': '2026-12-10'})
        self.assertEqual(window['labels']['period'], '05/12/2026 a 10/12/2026')
        self.assertEqual({r['id'] for r in window['rows']}, {self.e_bar, self.e_buffet})
        history = self.report(period='all')
        self.assertEqual(len(history['rows']), 9)
        self.assertEqual(history['totals']['received_cents'], 183000)
        # Auditoria (issue #59): pela data do trabalho, os dois projetos sem dia trabalhado entram pelo mês conhecido deles
        # (dezembro: o recebido em 03/12 e o previsto para 30/12), não em qualquer período. À mão: 1.200,00 + 280,00.
        by_work = self.report(basis='work')
        self.assertEqual((by_work['undated'], by_work['outside']['count']), ({'count': 2, 'cents': 148000}, 0))
        self.assertEqual(sum(r['amount_cents'] for r in by_work['rows'] if r['status'] != 'cancelled'), by_work['totals']['total_cents'])
        self.assertEqual(self.report(basis='work', include_undated=False)['outside'], {'count': 2, 'cents': 148000})
        november_work = self.report(basis='work', period='previous')
        self.assertEqual(([r['id'] for r in november_work['rows']], november_work['undated']['count'], november_work['outside']['count']),
                         ([self.e_nov], 0, 0), 'mês de outro período: nem conta nem avisa')
        january = self.store.earnings_report({'period': 'previous'}, '2027-01-15')
        self.assertEqual(january['labels']['period'], 'Dezembro de 2026')

    def test_changing_an_agreement_or_the_way_of_paying_does_not_touch_old_entries(self):
        before = self.financial()
        expected = {'payment_days': None, 'notes': ''}
        self.assertEqual(self.store.edit_agreement({'id': self.buffet, 'payment_days': '15', 'notes': ' Pix; nota até o dia 5 ', 'expected': expected, 'request_key': 'a1'}),
                         {'changed': True})
        self.assertEqual(self.store.edit_agreement({'id': self.buffet, 'payment_days': '15', 'notes': ' Pix; nota até o dia 5 ', 'expected': expected, 'request_key': 'a1'}),
                         {'changed': False, 'repeated': True})
        with self.assertRaisesRegex(ValueError, 'mudou em outra ação'):
            self.store.edit_agreement({'id': self.buffet, 'payment_days': '30', 'notes': '', 'expected': expected, 'request_key': 'a2'})
        with self.assertRaisesRegex(ValueError, 'já foi usada com outros dados'):
            self.store.edit_agreement({'id': self.buffet, 'payment_days': '20', 'notes': '', 'expected': expected, 'request_key': 'a1'})
        for days in ('-1', '366', 'quinze', 1.5, True):
            with self.subTest(days=days), self.assertRaisesRegex(ValueError, 'de 0 a 365'):
                self.store.edit_agreement({'id': self.buffet, 'payment_days': days, 'expected': {'payment_days': 15, 'notes': 'Pix; nota até o dia 5'}, 'request_key': 'x' + str(days)})
        with self.assertRaisesRegex(ValueError, '1.000 caracteres'):
            self.store.edit_agreement({'id': self.buffet, 'notes': 'x' * 1001, 'expected': {'payment_days': 15, 'notes': 'Pix; nota até o dia 5'}, 'request_key': 'a3'})
        self.store.edit_workplace({'id': self.buffet, 'mode': 'fixed', 'amount': '300', 'expected': {'mode': 'fixed', 'amount_cents': 25000}, 'request_key': 'w1'})
        place = next(p for p in self.store.snapshot(DAY)['workplaces'] if p['id'] == self.buffet)
        self.assertEqual((place['payment_days'], place['agreement_notes'], place['amount_cents']), (15, 'Pix; nota até o dia 5', 30000))
        self.assertEqual(self.financial(), before, 'nenhum lançamento, condição ou agenda mudou')
        with self.assertRaisesRegex(ValueError, 'não pode ser desfeita'):
            with self.store.connection() as db:
                event = db.execute("SELECT id FROM action_events WHERE entity='agreement'").fetchone()['id']
            self.store.command({'action': 'undo', 'event_id': event, 'request_key': 'desfaz-acordo'})

    def test_spreadsheet_opens_and_matches_the_filters(self):
        filters = {'period': 'month', 'source': 'Buffet Exemplo'}
        name, data, report = self.store.earnings_spreadsheet(filters, DAY)
        self.assertEqual(name, 'meus-trabalhos-e-ganhos-2026-12.xlsx')
        self.assertEqual(report, {**self.store.earnings_report(filters, DAY), 'generated_at': report['generated_at']})
        book = read_xlsx(data)
        self.assertEqual(list(book), ['Resumo', 'Por cliente', 'Por serviço ou projeto', 'Lançamentos'])
        summary = {row[0]: row[1:] for row in book['Resumo'] if row}
        self.assertEqual(summary['Período'], ['Dezembro de 2026'])
        self.assertEqual(summary['Cliente ou local'], ['Buffet Exemplo'])
        self.assertEqual(summary['Pessoa'], ['Pessoa fictícia'])
        self.assertEqual(summary['Recebido'], [250.0])
        self.assertEqual(summary['A receber'], [250.0])
        self.assertEqual(summary['Total (recebido + a receber + agendado)'], [500.0, 2.0])
        self.assertEqual(summary['Horas informadas'], [6.0, 1.0])
        self.assertEqual(summary['Média por hora do recebido'], [41.67])
        entries = book['Lançamentos']
        self.assertEqual(entries[0][:3], ['Data', 'Cliente ou local', 'Serviço ou projeto'])
        self.assertEqual(len(entries) - 1, len(report['rows']))
        self.assertEqual({row[1] for row in entries[1:]}, {'Buffet Exemplo'})
        self.assertEqual(sorted(row[6] for row in entries[1:]), [250.0, 250.0])
        self.assertEqual([row[0] for row in book['Por cliente'][1:]], ['Buffet Exemplo'])
        self.assertEqual(sorted(row[0] for row in book['Por serviço ou projeto'][1:]), ['Copa', 'Garçom'])
        # Período inteiro, com cancelado e sem tempo: a planilha diz o mesmo que a tela.
        _, data, report = self.store.earnings_spreadsheet({'period': 'all'}, DAY)
        book = read_xlsx(data)
        self.assertEqual(len(book['Lançamentos']) - 1, len(report['rows']))
        self.assertIn('Cancelado', [row[5] for row in book['Lançamentos'][1:]])
        self.assertIn('Tempo não informado', [row[8] for row in book['Lançamentos'][1:]])
        with self.assertRaisesRegex(ValueError, 'dia mudou'):
            self.store.earnings_spreadsheet({'period': 'month', 'expected_date': '2026-11-30'}, DAY)
        # Mesmo mês, outro dia: o período é o mesmo da tela e a planilha sai.
        self.store.earnings_spreadsheet({'period': 'month', 'expected_date': '2026-12-19'}, DAY)

    def test_spreadsheet_text_is_never_a_formula_and_bad_characters_are_dropped(self):
        self.launch(kind='payment', income_category='freelance', source='=HYPERLINK("x")', label='Ação\x07 & <teste>', amounts=['10'], date='2026-12-05', work_date='2026-12-05')
        _, data, _ = self.store.earnings_spreadsheet({'period': 'all'}, DAY)
        sheet = zipfile.ZipFile(io.BytesIO(data)).read('xl/worksheets/sheet4.xml').decode()
        self.assertNotIn('<f>', sheet)
        self.assertIn('t="inlineStr"', sheet)
        rows = read_xlsx(data)['Lançamentos']
        self.assertIn('=HYPERLINK("x")', [row[1] for row in rows])
        self.assertIn('Ação & <teste>', [row[3] for row in rows])

    def test_export_has_the_new_tables(self):
        self.store.edit_agreement({'id': self.bar, 'payment_days': '7', 'expected': {'payment_days': None, 'notes': ''}, 'request_key': 'e1'})
        tables = self.store.export()['tables']
        self.assertEqual(len(tables['client_agreements']), 1)
        self.assertEqual(len(tables['entry_details']), 5)


class ImportedAndSalaryTest(Base):
    """Recebido importado sem dia exato (só o mês) e salário: achados da revisão independente."""

    def setUp(self):
        super().setUp()
        seed = [{'source': 'Empresa Importada', 'label': 'Lote importado', 'amount_cents': 50000, 'status': 'received',
                 'received_on': '2026-12-01', 'due_on': None}]
        self.store = Store(Path(self.tmp.name) / 'importada', {**copy.deepcopy(CONFIG), 'seed': seed})
        self.seed = self.store.snapshot(DAY)['ledger'][0]['id']

    def test_imported_received_without_day_counts_by_month_as_the_old_records_tab_did(self):
        current = self.report()
        self.assertEqual((current['totals']['received_cents'], current['undated'], current['outside']), (50000, {'count': 1, 'cents': 50000}, {'count': 0, 'cents': 0}),
                         'padrão igual ao antigo: "Incluir valores sem data exata" marcado')
        self.assertEqual(current['filters']['include_undated'], True)
        self.assertEqual([r['id'] for r in current['rows']], [self.seed])
        window = self.report(period='range', **{'from': '2026-12-10', 'to': '2026-12-15'})
        self.assertEqual(window['totals']['received_cents'], 50000, 'o mês do recebimento encosta no período')
        previous = self.report(period='previous')
        self.assertEqual((previous['totals']['received_cents'], previous['undated']['count'], previous['outside']['count']), (0, 0, 0), 'outro mês: nem conta nem avisa')
        left_out = self.report(include_undated=False)
        self.assertEqual((left_out['totals']['received_cents'], left_out['outside'], left_out['rows']), (0, {'count': 1, 'cents': 50000}, []))
        self.assertTrue(earnings.caption(left_out).endswith(' · Valores sem data exata fora do total'))
        self.assertTrue(earnings.caption(self.report(basis='work', include_undated=False)).endswith(' · Valores sem data exata fora do total'))
        self.assertEqual(earnings.caption(self.report(period='all', include_undated=False)).count('sem data exata'), 0, 'sem efeito, sem legenda')
        self.assertEqual(self.report(period='all')['totals']['received_cents'], 50000)
        with self.assertRaisesRegex(ValueError, 'opção válida'):
            self.report(include_undated='sim')
        _, data, _ = self.store.earnings_spreadsheet({}, DAY)
        book = read_xlsx(data)
        summary = {row[0]: row[1:] for row in book['Resumo'] if row}
        self.assertEqual(summary['Valores sem data exata'], ['Incluídos pelo mês conhecido'])
        self.assertEqual(summary['Valores sem data exata, incluídos pelo mês conhecido'], [500.0, 1.0])
        self.assertEqual(summary['Recebido'], [500.0])
        self.assertEqual(book['Lançamentos'][1][0], '12/2026 (sem dia)')
        self.assertEqual(book['Lançamentos'][0][10], 'Recebido em')
        self.assertEqual(book['Lançamentos'][1][10], '12/2026 (sem dia)', 'revisão: "Recebido em" não inventa o dia 01')
        _, data, _ = self.store.earnings_spreadsheet({'include_undated': False}, DAY)
        self.assertEqual({row[0]: row[1:] for row in read_xlsx(data)['Resumo'] if row}['Valores sem data exata'], ['Fora do total'])

    def test_salary_is_not_a_work_without_time(self):
        self.launch(kind='payment', income_category='salary', source='Empresa Exemplo', label='Salário', amounts=['3000'], date='2026-12-05')
        self.launch(kind='payment', income_category='salary', source='Empresa Exemplo', label='Salário com horas', amounts=['1000'], date='2026-12-06', duration='8')
        self.launch(kind='payment', income_category='freelance', source='Evento Exemplo', label='Sem tempo', amounts=['200'], date='2026-12-07', work_date='2026-12-07')
        self.launch(kind='payment', income_category='freelance', source='Evento Exemplo', label='Com tempo', amounts=['300'], date='2026-12-08', work_date='2026-12-08', duration='3')
        t = self.report()['totals']
        # Salário entra no recebido (4.000 + 500 + importado 500), mas não no tempo, na contagem "sem tempo" nem na média.
        self.assertEqual((t['received_cents'], t['count']), (500000, 5))
        self.assertEqual((t['timed_count'], t['untimed_count'], t['minutes'], t['hourly_cents']), (1, 2, 180, 10000),
                         'sem tempo: o freelance e o importado; o salário fica fora')
        salary = self.report(income_category='salary')['totals']
        self.assertEqual((salary['received_cents'], salary['timed_count'], salary['untimed_count'], salary['hourly_cents']), (400000, 0, 0, None))

    def test_public_consult_does_not_load_the_owner_area(self):
        import public_server
        app = public_server.build_public_server(self.store.folder, 0)
        thread = threading.Thread(target=app.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        with urllib.request.urlopen(f'http://127.0.0.1:{app.server_port}/', timeout=10) as response:
            html = response.read().decode()
        self.assertIn('class="public-access"', html)
        for asset in ('/earnings.js', '/earnings.css'):
            self.assertNotIn(asset, html, 'a área do dono não é pedida pela consulta pública (nem dá 404)')
        self.assertIn('/app.js', html)


class UndatedData(Base):
    """Lançamentos importados sem dia exato (dez, nov, out) e lançamentos com data, para conferir somas e planilha."""

    def setUp(self):
        super().setUp()
        seed = [{'source': 'Importada A', 'label': 'Lote dezembro', 'amount_cents': 50000, 'status': 'received', 'received_on': '2026-12-01', 'due_on': None},
                {'source': 'Importada B', 'label': 'Lote dezembro 2', 'amount_cents': 12050, 'status': 'received', 'received_on': '2026-12-01', 'due_on': None},
                {'source': 'Importada A', 'label': 'Lote novembro', 'amount_cents': 30000, 'status': 'received', 'received_on': '2026-11-01', 'due_on': None},
                {'source': 'Importada B', 'label': 'Lote outubro', 'amount_cents': 8000, 'status': 'received', 'received_on': '2026-10-01', 'due_on': None}]
        self.store = Store(Path(self.tmp.name) / 'soma', {**copy.deepcopy(CONFIG), 'seed': seed})
        self.launch(kind='payment', income_category='freelance', source='Evento Exemplo', label='Dez exato', amounts=['200'], date='2026-12-05', work_date='2026-12-05')
        self.launch(kind='payment', income_category='freelance', source='Evento Exemplo', label='Nov exato', amounts=['150'], date='2026-11-10', work_date='2026-11-10')
        self.launch(kind='pending', income_category='freelance', source='Evento Exemplo', label='Dez a receber', amounts=['400'], date='2026-12-28', work_date='2026-12-18')

    def sheet(self, filters):
        _, data, _ = self.store.earnings_spreadsheet(filters, DAY)
        book = read_xlsx(data)
        summary = {row[0]: row[1:] for row in book['Resumo'] if row}
        rows = book['Lançamentos'][1:]
        return summary, rows



class UndatedManualSumTest(UndatedData):
    """Decisão do dono (24/12/2026): valores sem data exata entram em "Mês atual", "Mês anterior" e "Período" por padrão,
    com a opção "Incluir valores sem data exata" para tirá-los; a planilha segue a mesma escolha. Conferido com soma manual."""

    def test_totals_match_a_manual_sum_on_screen_and_in_the_spreadsheet(self):
        # (filtros, recebido esperado, a receber esperado, sem data exata incluídos, fora do total), somados à mão.
        cases = [
            ({}, 50000 + 12050 + 20000, 40000, (2, 62050), (0, 0)),
            ({'include_undated': False}, 20000, 40000, (0, 0), (2, 62050)),
            ({'period': 'previous'}, 30000 + 15000, 0, (1, 30000), (0, 0)),
            ({'period': 'previous', 'include_undated': False}, 15000, 0, (0, 0), (1, 30000)),
            ({'period': 'range', 'from': '2026-10-15', 'to': '2026-11-05'}, 8000 + 30000, 0, (2, 38000), (0, 0)),
            ({'period': 'range', 'from': '2026-10-15', 'to': '2026-11-05', 'include_undated': False}, 0, 0, (0, 0), (2, 38000)),
            ({'period': 'all'}, 50000 + 12050 + 30000 + 8000 + 20000 + 15000, 40000, (0, 0), (0, 0)),
        ]
        for filters, received, to_receive, included, outside in cases:
            with self.subTest(filters=filters):
                report = self.report(**filters)
                t = report['totals']
                self.assertEqual((t['received_cents'], t['to_receive_cents'], t['total_cents']), (received, to_receive, received + to_receive))
                self.assertEqual((report['undated']['count'], report['undated']['cents']), included)
                self.assertEqual((report['outside']['count'], report['outside']['cents']), outside)
                # A lista é a soma: o total da tela é exatamente a soma das linhas mostradas.
                self.assertEqual(sum(r['amount_cents'] for r in report['rows']), received + to_receive)
                summary, rows = self.sheet(filters)
                self.assertEqual(round(summary['Recebido'][0] * 100), received)
                self.assertEqual(round((summary['A receber'][0] + summary['Agendado'][0]) * 100), to_receive)
                self.assertEqual(round(sum(row[6] for row in rows) * 100), received + to_receive, 'planilha: linhas somam o total')
                limited = filters.get('period') != 'all'
                self.assertEqual(summary['Valores sem data exata'][0], ('Incluídos pelo mês conhecido' if filters.get('include_undated', True) else 'Fora do total') if limited else 'Não se aplica')
                if included[0]:
                    self.assertEqual(summary['Valores sem data exata, incluídos pelo mês conhecido'], [included[1] / 100, float(included[0])])
                else:
                    self.assertNotIn('Valores sem data exata, incluídos pelo mês conhecido', summary)

    def test_client_name_with_extra_space_can_be_filtered(self):
        # Revisão: o filtro tirava os espaços do nome escolhido e não achava o cliente antigo gravado com espaço sobrando.
        seed = [{'source': 'Bar Velho ', 'label': 'Antigo', 'amount_cents': 7000, 'status': 'received', 'received_on': '2026-12-01', 'due_on': None}]
        self.store = Store(Path(self.tmp.name) / 'espaco', {**copy.deepcopy(CONFIG), 'seed': seed})
        self.assertIn('Bar Velho ', self.report()['options']['sources'])
        report = self.report(source='Bar Velho ')
        self.assertEqual((report['totals']['received_cents'], [r['source'] for r in report['rows']]), (7000, ['Bar Velho ']))
        with self.assertRaisesRegex(ValueError, 'Cliente não encontrado'):
            self.report(source=['Bar Velho'])

    def test_default_is_to_include(self):
        self.assertTrue(self.report()['filters']['include_undated'])
        self.assertEqual(self.report()['totals']['received_cents'], self.report(include_undated=True)['totals']['received_cents'])


class XlsxTest(unittest.TestCase):
    def test_columns_names_and_reproducible_bytes(self):
        self.assertEqual([xlsx.column_letter(i) for i in (0, 25, 26, 51, 52, 701, 702)], ['A', 'Z', 'AA', 'AZ', 'BA', 'ZZ', 'AAA'])
        sheets = [('Aba: um/dois', [[xlsx.Title('Título'), None, xlsx.Money(12345), xlsx.Hours(90), 7, True]], (10,), 0)]
        first, second = xlsx.workbook(sheets), xlsx.workbook(sheets)
        self.assertEqual(first, second)
        self.assertEqual(read_xlsx(first), {'Aba  um dois': [['Título', None, 123.45, 1.5, 7.0, 'Sim']]})
        with self.assertRaisesRegex(ValueError, 'repetido'):
            xlsx.workbook([('A', [], (), 0), ('A', [], (), 0)])


class SpreadsheetDatesTest(UndatedData):
    """Revisão do PR #53: datas da planilha eram texto, e ordenar ou filtrar por data no Excel dava ordem errada."""

    def test_dates_are_excel_serials_with_date_format(self):
        _, data, report = self.store.earnings_spreadsheet({'period': 'all'}, DAY)
        sheet = zipfile.ZipFile(io.BytesIO(data)).read('xl/worksheets/sheet4.xml').decode()
        styles = zipfile.ZipFile(io.BytesIO(data)).read('xl/styles.xml').decode()
        self.assertIn('formatCode="dd/mm/yyyy"', styles)
        # 05/12/2026 é o dia 46361 do Excel (contado a partir de 30/12/1899).
        self.assertEqual(xlsx.Date('2026-12-05').serial, 46361)
        self.assertIn(f'<c r="A{2 + [r["label"] for r in report["rows"]].index("Dez exato")}" s="{xlsx.STYLE["date"]}"><v>46361</v></c>', sheet)
        rows = {row[3]: row for row in read_xlsx(data)['Lançamentos'][1:]}
        self.assertEqual(rows['Dez exato'][0], 46361.0)
        self.assertEqual(rows['Dez exato'][9], 46361.0, 'dia do trabalho também é data')
        self.assertEqual(rows['Dez exato'][10], 46361.0, 'recebido em também é data')
        self.assertEqual(rows['Dez a receber'][11], float(xlsx.Date('2026-12-28').serial), 'previsão também é data')
        self.assertEqual(rows['Lote dezembro'][10], '12/2026 (sem dia)', 'sem dia exato continua texto')

    def test_a_date_outside_the_pattern_does_not_block_the_spreadsheet(self):
        # Code-review do PR #53: uma data fora do padrão numa importação antiga derrubava a exportação inteira.
        seed = [{'source': 'Importada C', 'label': 'Data fora do padrão', 'amount_cents': 4000, 'status': 'pending', 'received_on': None, 'due_on': '03/2025'}]
        self.store = Store(Path(self.tmp.name) / 'data-estranha', {**copy.deepcopy(CONFIG), 'seed': seed})
        _, data, _ = self.store.earnings_spreadsheet({'period': 'all'}, DAY)
        rows = {row[3]: row for row in read_xlsx(data)['Lançamentos'][1:]}
        self.assertEqual((rows['Data fora do padrão'][0], rows['Data fora do padrão'][11]), ('03/2025', '03/2025'))

    @unittest.skipUnless(__import__('importlib').util.find_spec('openpyxl'), 'openpyxl não instalado')
    def test_excel_reads_the_dates_as_dates(self):
        import openpyxl
        from datetime import datetime
        _, data, _ = self.store.earnings_spreadsheet({'period': 'all'}, DAY)
        sheet = openpyxl.load_workbook(io.BytesIO(data))['Lançamentos']
        rows = {row[3].value: row for row in sheet.iter_rows(min_row=2)}
        cell = rows['Dez exato'][0]
        self.assertTrue(cell.is_date)
        self.assertEqual((cell.value, cell.number_format), (datetime(2026, 12, 5), 'dd/mm/yyyy'))
        self.assertEqual(rows['Nov exato'][9].value, datetime(2026, 11, 10))
        self.assertEqual(rows['Dez a receber'][11].value, datetime(2026, 12, 28))
        self.assertFalse(rows['Lote dezembro'][10].is_date)
        dates = sorted(row[0].value for row in rows.values() if row[0].is_date)
        self.assertEqual(dates, [datetime(2026, 11, 10), datetime(2026, 12, 5), datetime(2026, 12, 28)])


class RouteTest(Scenario):
    def setUp(self):
        super().setUp()
        self.app = server.build_server(self.tmp.name + '/http', 0, 'rules')
        self.app.store = self.store
        thread = threading.Thread(target=self.app.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)
        self.host = f'127.0.0.1:{self.app.server_port}'

    def post(self, path, payload):
        request = urllib.request.Request(f'http://{self.host}{path}', data=json.dumps(payload).encode(), method='POST',
                                         headers={'Content-Type': 'application/json', 'X-Meta-Request': '1', 'Host': self.host})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), error.read()

    def test_preview_server_accepts_the_page_burst_of_requests(self):
        # A página pede uns 20 arquivos de uma vez; com a fila padrão (5), a máquina ocupada recusava conexões no navegador.
        self.assertGreaterEqual(self.app.request_queue_size, 32)
        errors = []

        def fetch(name):
            try:
                with urllib.request.urlopen(f'http://{self.host}/{name}', timeout=20) as response:
                    response.read()
            except Exception as error:  # noqa: BLE001 - qualquer falha conta
                errors.append(f'{name}: {error}')
        names = ['app.js', 'earnings.js', 'earnings.css', 'presentation.js', 'central.js', 'style.css', 'tokens.css'] * 6
        workers = [threading.Thread(target=fetch, args=(name,)) for name in names]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(errors, [])

    def test_report_spreadsheet_and_agreement_routes(self):
        with patch('domain.today', return_value=DAY):
            status, _, body = self.post('/api/earnings', {'period': 'month', 'service': 'Garçom'})
            self.assertEqual(status, 200)
            report = json.loads(body)
            self.assertEqual(report['totals']['hourly_cents'], 3636)
            status, headers, body = self.post('/api/earnings/xlsx', {**report['filters'], 'expected_date': report['date']})
            self.assertEqual(status, 200)
            self.assertEqual(headers['Content-Type'], xlsx.MIME)
            self.assertEqual(headers['Content-Disposition'], 'attachment; filename="meus-trabalhos-e-ganhos-2026-12.xlsx"')
            book = read_xlsx(body)
            self.assertEqual(len(book['Lançamentos']) - 1, len(report['rows']))
            self.assertEqual(dict((row[0], row[1:]) for row in book['Resumo'] if row)['Serviço ou projeto'], ['Garçom'])
            status, _, body = self.post('/api/earnings/xlsx', {'period': 'month', 'expected_date': '2026-11-30'})
            self.assertEqual((status, json.loads(body)['error']), (400, 'O dia mudou desde a consulta na tela. Atualize a consulta antes de exportar.'))
            # Revisão: o dia virou, mas o mês é o mesmo: o período não mudou e a planilha sai.
            for period, shown in (('month', '2026-12-19'), ('previous', '2026-12-01')):
                status, _, _ = self.post('/api/earnings/xlsx', {'period': period, 'expected_date': shown})
                self.assertEqual(status, 200, (period, shown))
            status, _, body = self.post('/api/earnings/xlsx', {'period': 'previous', 'expected_date': '2026-11-30'})
            self.assertEqual(status, 400)
            status, _, body = self.post('/api/earnings/xlsx', {'period': 'month', 'expected_date': 'ontem'})
            self.assertEqual(status, 400)
            status, _, body = self.post('/api/earnings', {'period': 'range', 'from': 'ontem', 'to': '2026-12-01'})
            self.assertEqual((status, json.loads(body)['error']), (400, 'Informe a data inicial do período.'))
            status, _, body = self.post('/api/client-agreement', {'id': self.bar, 'payment_days': '10', 'notes': 'Pix',
                                                                 'expected': {'payment_days': None, 'notes': ''}, 'request_key': str(uuid.uuid4())})
            result = json.loads(body)
            self.assertEqual((status, result['changed']), (200, True))
            self.assertEqual([(p['payment_days'], p['agreement_notes']) for p in result['state']['workplaces'] if p['id'] == self.bar], [(10, 'Pix')])
            status, _, body = self.post('/api/client-agreement', {'id': ['x'], 'expected': {}, 'request_key': 'k'})
            self.assertEqual((status, json.loads(body)['error']), (400, 'Cliente não encontrado. Atualize a página.'))


if __name__ == '__main__':
    unittest.main()
