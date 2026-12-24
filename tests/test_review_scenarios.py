"""Cenários de ponta a ponta apontados na revisão independente como sem cobertura."""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

from cloud_app import CloudApplication, SESSION_COOKIE
from domain import Store, TZ
from general_goals import GeneralGoalError

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 50000})
SUMMARY = ('goal_cents', 'goal_start', 'deadline', 'received_cents', 'pending_cents')


class Scenario(unittest.TestCase):
    config = CONFIG
    today = '2026-12-05'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(self.config))
        day = patch('domain.today', return_value=self.today)
        self.clock = day.start()
        self.addCleanup(day.stop)

    def propose(self, **payload):
        return self.store.apply(self.store.proposal(payload))

    def add(self, kind, amount, day, label='Exemplo', **extra):
        self.propose(kind=kind, source='Freela fictício', label=label, date=day, amounts=[amount], income_category='freelance', **extra)
        return self.entry(label)

    def entry(self, label):
        return next(r for r in self.store.snapshot()['ledger'] if r['label'] == label)

    def tables(self):
        return self.store.export()['tables']

    def general(self):
        return [(g['received_cents'], g['pending_cents']) for g in self.store.snapshot()['general_goals']]

    def monthly(self):
        return {c['month']: (c['received_cents'], c['pending_cents']) for c in self.store.snapshot()['monthly_cycles']}


class HttpScenario(Scenario):
    def setUp(self):
        super().setUp()
        root = Path(self.tmp.name)
        (root / 'config.json').write_text(json.dumps(self.config))
        password = 'senha-ficticia-apenas-teste'
        salt = bytes(range(16))
        (root / 'owner-auth.json').write_text(json.dumps({'salt': salt.hex(), 'iterations': 600000,
            'password_hash': hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600000).hex()}))
        self.app = CloudApplication(root, 'https://example.test')
        self.store = self.app.server.store
        self.cookie = ''
        login = self.http('/entrar', {'password': password})
        cookie = SimpleCookie()
        cookie.load(login['headers']['Set-Cookie'])
        self.cookie = SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value

    def http(self, path, payload=None):
        body = json.dumps(payload).encode() if payload is not None else b''
        result = {}
        env = {'PATH_INFO': path, 'REQUEST_METHOD': 'POST' if payload is not None else 'GET', 'HTTP_HOST': 'example.test',
               'wsgi.url_scheme': 'https', 'HTTP_COOKIE': self.cookie, 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
               'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': '127.0.0.1'}

        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))
        result['body'] = json.loads(b''.join(self.app(env, start)))
        return result

    def state(self):
        return self.http('/api/state')['body']


class TwoTabsEditingTheSameEntryTest(HttpScenario):
    """a) valor na primeira aba; data ou nota na segunda, ainda com a revisão antiga."""

    def test_second_tab_with_the_old_revision_is_refused_and_first_value_stays(self):
        self.add('pending', '100', '2026-12-10')
        first_tab = self.state()['ledger'][0]
        second_tab = self.state()['ledger'][0]
        self.assertEqual((first_tab['revision'], second_tab['revision']), (0, 0))
        saved = self.http('/api/action', {'action': 'edit', 'id': first_tab['id'], 'revision': first_tab['revision'],
                                          'amount': '250', 'request_key': 'aba-1-valor'})
        self.assertEqual(saved['status'], 200)
        before = self.tables()
        stale = {'id': second_tab['id'], 'revision': second_tab['revision']}
        attempts = [{'action': 'edit', 'amount': '100', 'date': '2026-12-20', 'request_key': 'aba-2-data'},
                    {'action': 'notes', 'notes': 'nota da segunda aba', 'request_key': 'aba-2-nota'},
                    {'action': 'edit', 'amount': '100', 'notes': 'nota junto com o valor antigo', 'request_key': 'aba-2-edicao'},
                    {'action': 'reschedule', 'date': '2026-12-20', 'request_key': 'aba-2-remarcar'}]
        for attempt in attempts:
            with self.subTest(attempt['request_key']):
                refused = self.http('/api/action', {**stale, **attempt})
                self.assertEqual(refused['status'], 400)
                self.assertIn('mudou em outra ação', refused['body']['error'])
                self.assertEqual(self.tables(), before)
        row = self.state()['ledger'][0]
        self.assertEqual((row['amount_cents'], row['due_on'], row['notes'], row['revision']), (25000, '2026-12-10', '', 1))
        # Depois de atualizar, a segunda aba grava a nota sem desfazer o valor da primeira.
        noted = self.http('/api/action', {'action': 'notes', 'id': row['id'], 'revision': row['revision'],
                                          'notes': 'nota da segunda aba', 'request_key': 'aba-2-nota-atualizada'})
        self.assertEqual(noted['status'], 200)
        row = noted['body']['state']['ledger'][0]
        self.assertEqual((row['amount_cents'], row['due_on'], row['notes']), (25000, '2026-12-10', 'nota da segunda aba'))


class RescheduleAcrossGeneralGoalsTest(Scenario):
    """b) previsão remarcada do fim de uma meta geral para o início da seguinte, e desfeita."""
    today = '2026-12-23'

    def test_undo_returns_the_amount_once_to_the_original_period(self):
        self.store.manage_general_goal('create', amount='60000', start='2027-01-01', months=3, request_key='proxima-meta',
                                       monthly={'2027-01': '800'})
        row = self.add('pending', '700', '2026-12-30')
        self.assertEqual(self.general(), [(0, 70000), (0, 0)])
        self.assertEqual(self.monthly(), {'2026-12': (0, 70000), '2027-01': (0, 0)})
        moved = self.store.command({'action': 'reschedule', 'id': row['id'], 'revision': row['revision'],
                                    'date': '2027-01-02', 'request_key': 'remarcar'})
        self.assertEqual(self.general(), [(0, 0), (0, 70000)])
        self.assertEqual(self.monthly(), {'2026-12': (0, 0), '2027-01': (0, 70000)})
        state = self.store.snapshot()
        self.assertEqual((state['goal_id'], state['pending_cents'], state['mapped_cents']), ('base', 0, 0))
        self.assertEqual(self.store.command({'action': 'undo', 'event_id': moved['event_id'], 'request_key': 'desfazer'}), {'undone': True})
        restored = self.tables()
        for attempt in ('desfazer', 'desfazer-outra-aba'):
            with self.subTest(attempt):
                self.assertTrue(self.store.command({'action': 'undo', 'event_id': moved['event_id'], 'request_key': attempt})['repeated'])
                self.assertEqual(self.general(), [(0, 70000), (0, 0)])
                self.assertEqual(self.monthly(), {'2026-12': (0, 70000), '2027-01': (0, 0)})
        self.assertEqual(self.tables()['ledger'], restored['ledger'])
        state = self.store.snapshot()
        self.assertEqual(len(state['ledger']), 1)
        self.assertEqual((state['ledger'][0]['due_on'], state['ledger'][0]['amount_cents'], state['ledger'][0]['status']),
                         ('2026-12-30', 70000, 'pending'))
        self.assertEqual((state['pending_cents'], state['mapped_cents']), (70000, 70000))
        self.assertEqual(sum(g['pending_cents'] for g in state['general_goals']), 70000)


class TicketBatchTest(Scenario):
    """c) lote com duas comandas válidas e uma referência que já existe no turno."""

    def setUp(self):
        super().setUp()
        self.day = (datetime.now(TZ).date() - timedelta(days=2)).isoformat()
        self.propose(kind='start', date=self.day, start_time='10:00', workplace_id='rt166')

    def tickets(self):
        with self.store.connection() as db:
            return [tuple(r) for r in db.execute('SELECT * FROM tickets ORDER BY created_at,id')]

    def test_open_shift_batch_with_a_known_reference_records_nothing(self):
        self.propose(kind='tickets', amounts=['330'], ticket_refs=['A1'])
        before, tickets = self.tables(), self.tickets()
        total = self.store.snapshot()['active_shift']['sales_cents']
        self.assertEqual((len(tickets), total), (1, 33000))
        for name, refs in (('já no turno', ['B1', 'B2', 'A1']), ('repetida no lote', ['C1', 'C2', 'C1'])):
            with self.subTest(name):
                batch = self.store.proposal({'kind': 'tickets', 'amounts': ['110', '220', '440'], 'ticket_refs': refs})
                pending = self.tables()
                with self.assertRaisesRegex(ValueError, 'já está nesse turno'):
                    self.store.apply(batch)
                self.assertEqual(self.tickets(), tickets)
                self.assertEqual(self.tables(), pending)
                self.assertEqual(self.store.snapshot()['active_shift']['sales_cents'], total)
                self.store.discard(batch)
        self.assertEqual(self.tables()['ledger'], before['ledger'])

    def test_closed_shift_batch_with_a_known_reference_keeps_the_amount_to_receive(self):
        self.propose(kind='close', date=self.day, end_time='15:00')
        shift = self.store.snapshot()['ledger'][0]['shift_id']
        self.propose(kind='tickets', shift_id=shift, amounts=['330'], ticket_refs=['A1'], ticket_times=['12:30'])
        tickets = self.tickets()
        row = self.store.snapshot()['ledger'][0]
        batch = self.store.proposal({'kind': 'tickets', 'shift_id': shift, 'amounts': ['110', '220', '440'],
                                     'ticket_refs': ['B1', 'B2', 'A1'], 'ticket_times': ['13:00', '13:30', '14:00']})
        before = self.tables()
        with self.assertRaisesRegex(ValueError, 'A comanda A1 já está nesse turno'):
            self.store.apply(batch)
        self.assertEqual(self.tickets(), tickets)
        self.assertEqual(self.tables(), before)
        after = self.store.snapshot()['ledger'][0]
        self.assertEqual((after['amount_cents'], after['revision']), (row['amount_cents'], row['revision']))
        self.assertEqual(after['shift_detail']['sales_cents'], 33000)


class StaleGeneralCloseSummaryTest(HttpScenario):
    """d) resumo de encerramento mostrado antes de um recebimento ser confirmado."""
    today = '2026-12-31'

    def test_receipt_confirmed_after_the_summary_blocks_the_close(self):
        row = self.add('pending', '300', '2026-12-30')
        shown = {k: self.state()['general_goals'][0][k] for k in SUMMARY}
        self.assertEqual((shown['received_cents'], shown['pending_cents']), (0, 30000))
        received = self.http('/api/action', {'action': 'receive', 'id': row['id'], 'revision': row['revision'],
                                             'date': '2026-12-31', 'request_key': 'recebimento'})
        self.assertEqual(received['status'], 200)
        before = self.tables()
        refused = self.http('/api/general-goal', {'action': 'close', 'id': 'base', 'request_key': 'encerrar', 'expected': shown})
        self.assertEqual(refused['status'], 400)
        self.assertIn('Atualize e confira o resumo', refused['body']['error'])
        self.assertEqual(self.tables(), before)
        goal = self.state()['general_goals'][0]
        self.assertIsNone(goal['closed'])
        self.assertTrue(goal['can_close'])
        self.assertEqual(list((Path(self.tmp.name) / 'backups').glob('antes-meta-geral-*')) if (Path(self.tmp.name) / 'backups').exists() else [], [])
        with self.assertRaisesRegex(GeneralGoalError, 'valores mudaram'):
            self.store.manage_general_goal('close', 'base', request_key='encerrar-direto', expected=shown)
        fresh = {k: goal[k] for k in SUMMARY}
        self.assertEqual((fresh['received_cents'], fresh['pending_cents']), (30000, 0))
        closed = self.http('/api/general-goal', {'action': 'close', 'id': 'base', 'request_key': 'encerrar', 'expected': fresh})
        self.assertEqual(closed['status'], 200)
        self.assertEqual(closed['body']['state']['general_goals'][0]['closed']['received_cents'], 30000)


class ShiftAcrossMonthEndTest(Scenario):
    """e) turno das 23h às 2h no último dia do mês, com pagamento previsto no mês seguinte."""
    config = {**CONFIG, 'goal_deadline': '2026-11-30', 'monthly_goals': {'2026-11': 40000}}
    today = '2026-11-30'

    def run_shift(self, close_date):
        self.store.manage_general_goal('create', amount='20000', start='2026-12-01', months=1, request_key='meta-dezembro',
                                       monthly={'2026-12': '500'})
        self.propose(kind='start', date='2026-11-30', start_time='23:00', workplace_id='rt166')
        self.propose(kind='tickets', amounts=['330'])
        self.propose(kind='close', date=close_date, end_time='02:00', payment_date='2026-12-05')
        return self.store.snapshot()

    def check(self, close_date):
        state = self.run_shift(close_date)
        self.assertEqual(len(state['ledger']), 1)
        row = state['ledger'][0]
        detail = row['shift_detail']
        self.assertEqual(detail['minutes'], 180)
        self.assertEqual((detail['started_at'][:16], detail['ended_at'][:16]), ('2026-11-30T23:00', '2026-12-01T02:00'))
        self.assertEqual((detail['hourly_cents'], detail['commission_cents'], detail['total_cents']), (6600, 1000, 7600))
        self.assertEqual((row['work_on'], row['due_on'], row['status'], row['amount_cents']), ('2026-11-30', '2026-12-05', 'pending', 7600))
        self.assertIn('30/11', row['label'])
        self.assertIn('3h00', row['label'])
        # A previsão conta na meta do pagamento (dezembro), não na do dia trabalhado (novembro).
        self.assertEqual((state['goal_id'], state['pending_cents'], state['monthly_pending_cents']), ('base', 0, 0))
        self.assertEqual(self.general(), [(0, 0), (0, 7600)])
        self.assertEqual(self.monthly(), {'2026-11': (0, 0), '2026-12': (0, 7600)})
        self.clock.return_value = '2026-12-05'
        self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'date': '2026-12-05', 'request_key': 'receber-turno'})
        state = self.store.snapshot()
        self.assertEqual(len(state['ledger']), 1)
        row = state['ledger'][0]
        self.assertEqual((row['work_on'], row['due_on'], row['received_on'], row['status'], row['amount_cents']),
                         ('2026-11-30', '2026-12-05', '2026-12-05', 'received', 7600))
        self.assertEqual(row['shift_detail']['minutes'], 180)
        self.assertEqual(self.general(), [(0, 0), (7600, 0)])
        self.assertEqual(self.monthly(), {'2026-11': (0, 0), '2026-12': (7600, 0)})
        self.assertEqual((state['received_cents'], state['monthly_received_cents'], state['mapped_cents']), (7600, 7600, 7600))
        worked = self.store.report({'from': '2026-11-01', 'to': '2026-11-30', 'basis': 'work'})
        paid_november = self.store.report({'from': '2026-11-01', 'to': '2026-11-30', 'basis': 'payment'})
        paid_december = self.store.report({'from': '2026-12-01', 'to': '2026-12-31', 'basis': 'payment'})
        self.assertEqual((worked['totals']['count'], worked['totals']['received_cents']), (1, 7600))
        self.assertEqual(paid_november['totals']['count'], 0)
        self.assertEqual((paid_december['totals']['count'], paid_december['totals']['received_cents']), (1, 7600))

    def test_close_informed_with_the_next_day(self):
        self.check('2026-12-01')

    def test_close_informed_with_the_day_the_shift_started(self):
        self.check('2026-11-30')


class ProposalKeyAfterUncertainResponseTest(HttpScenario):
    """f) a resposta da proposta se perdeu e a mesma chave volta com campos alterados."""

    def test_changed_fields_are_refused_and_the_original_is_registered_once(self):
        original = {'kind': 'pending', 'source': 'Freela fictício', 'label': 'Exemplo', 'date': '2026-12-10', 'work_date': '2026-12-03',
                    'amounts': ['100'], 'income_category': 'freelance', 'notes': 'combinado por mensagem', 'request_key': 'proposta-incerta'}
        lost = self.http('/api/propose', original)
        self.assertEqual(lost['status'], 200)
        before = self.tables()
        variations = {'valor': {**original, 'amounts': ['150']},
                      'data': {**original, 'date': '2026-12-11'},
                      'origem': {**original, 'source': 'Outra origem fictícia'},
                      'tipo': {**original, 'kind': 'payment', 'date': '2026-12-04'},
                      'campo novo': {**original, 'fixed_amount': '10'},
                      'sem data de trabalho': {k: v for k, v in original.items() if k != 'work_date'},
                      'sem nota': {k: v for k, v in original.items() if k != 'notes'}}
        for name, payload in variations.items():
            with self.subTest(name):
                refused = self.http('/api/propose', payload)
                self.assertEqual(refused['status'], 400)
                self.assertIn('outros dados', refused['body']['error'])
                self.assertEqual(self.tables(), before)
        pending = self.state()['pending_proposals']
        self.assertEqual(len(pending), 1)
        self.assertEqual((pending[0]['amounts'], pending[0]['date'], pending[0]['source']), (['100'], '2026-12-10', 'Freela fictício'))
        retried = self.http('/api/propose', original)
        self.assertEqual((retried['status'], retried['body']['id']), (200, lost['body']['id']))
        self.assertEqual(self.tables(), before)
        applied = self.http('/api/apply', {'id': retried['body']['id'], 'revision': 0})
        self.assertEqual(applied['status'], 200)
        again = self.http('/api/apply', {'id': retried['body']['id'], 'revision': 0})
        self.assertEqual(again['status'], 200)
        self.assertIn('já foi registrado', again['body']['message'])
        self.assertEqual(self.http('/api/propose', variations['valor'])['status'], 400)
        self.assertEqual(self.http('/api/propose', original)['body']['id'], lost['body']['id'])
        ledger = self.state()['ledger']
        self.assertEqual(len(ledger), 1)
        self.assertEqual((ledger[0]['amount_cents'], ledger[0]['due_on'], ledger[0]['work_on'], ledger[0]['notes'], ledger[0]['status']),
                         (10000, '2026-12-10', '2026-12-03', 'combinado por mensagem', 'pending'))
        self.assertEqual(self.state()['pending_cents'], 10000)


if __name__ == '__main__':
    unittest.main()
