"""Meta do mês batida (#88, bloco B do Rei; 3.14.0): quando o servidor comemora.

Pelas rotas de verdade (servidor da prévia numa porta livre, base temporária, dia fixo em 20/12/2026, dados fictícios):
- só a escrita que confirma um recebimento do mês e leva o recebido de abaixo da meta para a meta ou acima comemora;
- previsto nunca comemora; mês já batido antes (como logo depois do deploy) também não;
- uma vez por meta e mês: a marca ``rei_celebrated:AAAA-MM:<meta>`` em ``meta``, por INSERT OR IGNORE; desfazer não a apaga;
- meta do mês aumentada e batida de novo comemora outra vez (outra chave);
- duas confirmações ao mesmo tempo: exatamente uma comemora;
- nenhum lançamento muda além do confirmado, e a única chave nova em ``meta`` é a marca (fora as de pedido).
"""
import copy
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

import rei_events
import server
from acesso_ficticio import corpo, criar_usuario
from cloud_app import SESSION_COOKIE, CloudApplication
from domain import Store

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-11': 80000, '2026-12': 100000})
TODAY = '2026-12-20'
KEY = 'rei_celebrated:2026-12:100000'


class CelebrationCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for target in ('domain.today', 'server.today'):
            clock = patch(target, return_value=TODAY)
            clock.start()
            self.addCleanup(clock.stop)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in ('OPENAI_API_KEY', 'OPENAI_MODEL', 'META_AI_BACKEND'):
            os.environ.pop(name, None)
        with patch.object(server, 'CONFIG', copy.deepcopy(CONFIG)):
            self.app = server.build_server(self.tmp.name, 0, 'rules')
        self.store = self.app.store
        thread = threading.Thread(target=self.app.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)
        self.host = f'127.0.0.1:{self.app.server_port}'

    def post(self, path, payload):
        request = urllib.request.Request(f'http://{self.host}{path}', data=json.dumps(payload).encode(), method='POST',
                                         headers={'Content-Type': 'application/json', 'X-Meta-Request': '1', 'Host': self.host})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def launch(self, kind, cents, day, category='freelance', source='Clínica Sol'):
        """Lança pelo cartão (proposta + confirmação), como o chat e "Esperando você". Devolve (id do lançamento, resposta)."""
        payload = {'kind': kind, 'source': source, 'amounts': [f'{cents / 100:.2f}'], 'date': day, 'label': 'Plantão fictício',
                   'income_category': category, 'request_key': 'teste-' + uuid.uuid4().hex}
        status, made = self.post('/api/propose', payload)
        self.assertEqual(status, 200, made)
        status, body = self.post('/api/apply', {'id': made['id'], 'revision': 0})
        self.assertEqual(status, 200, body)
        return body['state']['ledger'][0]['id'], body

    def entry(self, ident):
        return next(r for r in self.store.snapshot(TODAY)['ledger'] if r['id'] == ident)

    def receive(self, ident, day=TODAY, amount=None):
        row = self.entry(ident)
        payload = {'entity': 'ledger', 'action': 'receive', 'id': ident, 'revision': row['revision'], 'date': day,
                   'request_key': 'receber-' + uuid.uuid4().hex, **({'amount': amount} if amount else {})}
        status, body = self.post('/api/action', payload)
        self.assertEqual(status, 200, body)
        return body

    def marks(self):
        with self.store.connection() as db:
            return {r['key']: json.loads(r['value']) for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'rei!_celebrated:%' ESCAPE '!'")}

    def meta_keys(self):
        with self.store.connection() as db:
            return {r['key'] for r in db.execute('SELECT key FROM meta')}


class CrossingTest(CelebrationCase):
    def test_receipt_that_crosses_the_monthly_goal_celebrates_once_with_official_numbers(self):
        self.launch('payment', 60000, '2026-12-05')
        pending, _ = self.launch('pending', 50000, '2026-12-22')
        before = self.store.snapshot(TODAY)
        self.assertEqual((before['monthly_received_cents'], before['monthly_pending_cents']), (60000, 50000))
        ledger_before = {r['id']: (r['amount_cents'], r['status'], r['received_on'], r['due_on']) for r in before['ledger']}
        keys_before = self.meta_keys()
        body = self.receive(pending)
        self.assertEqual(body['celebrate'], {'kind': 'month', 'month': '2026-12', 'target_cents': 100000, 'received_cents': 110000,
                                             'previous_target_cents': 80000, 'again': False})
        self.assertEqual(body['state']['monthly_received_cents'], 110000)
        self.assertEqual(self.marks()[KEY]['received_cents'], 110000)
        self.assertEqual(self.marks()[KEY]['target_cents'], 100000)
        # Só o lançamento confirmado mudou, e em meta só entraram a marca e o registro do pedido.
        after = {r['id']: (r['amount_cents'], r['status'], r['received_on'], r['due_on']) for r in self.store.snapshot(TODAY)['ledger']}
        self.assertEqual({k: v for k, v in after.items() if k != pending}, {k: v for k, v in ledger_before.items() if k != pending})
        self.assertEqual(after[pending][:3], (50000, 'received', TODAY))
        self.assertEqual({k for k in self.meta_keys() - keys_before if not k.startswith('action_request:')}, {KEY})
        # Segundo recebimento no mesmo mês, com a mesma meta: o mês já estava batido.
        other, _ = self.launch('pending', 10000, '2026-12-23')
        self.assertNotIn('celebrate', self.receive(other))
        self.assertEqual(list(self.marks()), [KEY])

    def test_chat_card_receipt_celebrates_and_a_new_receipt_card_does_too(self):
        self.launch('payment', 90000, '2026-12-03')
        pending, _ = self.launch('pending', 20000, '2026-12-28')
        status, made = self.post('/api/propose', {'kind': 'receive', 'entry_id': pending, 'date': TODAY, 'request_key': 'cartao-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, made)
        status, body = self.post('/api/apply', {'id': made['id'], 'revision': 0})
        self.assertEqual(status, 200, body)
        self.assertEqual((body['celebrate']['received_cents'], body['celebrate']['target_cents']), (110000, 100000))

    def test_new_received_entry_through_the_card_celebrates(self):
        self.launch('payment', 70000, '2026-12-02')
        _, body = self.launch('payment', 30000, TODAY)
        self.assertEqual(body['celebrate']['received_cents'], 100000)  # exatamente a meta já é meta batida

    def test_forecast_never_celebrates(self):
        self.launch('payment', 60000, '2026-12-05')
        for kind in ('pending', 'scheduled'):
            _, body = self.launch(kind, 80000, '2026-12-29')
            self.assertNotIn('celebrate', body)
        state = self.store.snapshot(TODAY)
        self.assertGreaterEqual(state['monthly_received_cents'] + state['monthly_pending_cents'], 100000)
        self.assertEqual(self.marks(), {})

    def test_receipt_that_does_not_reach_the_goal_does_not_celebrate(self):
        pending, _ = self.launch('pending', 50000, '2026-12-22')
        self.assertNotIn('celebrate', self.receive(pending))
        self.assertEqual(self.marks(), {})

    def test_month_already_won_before_the_write_never_celebrates(self):
        # Como logo depois do deploy: o mês já estava batido antes de qualquer escrita desta versão.
        self.launch('payment', 120000, '2026-12-01')
        self.store.snapshot(TODAY)
        with self.store.connection() as db:
            db.execute("DELETE FROM meta WHERE key LIKE 'rei!_celebrated:%' ESCAPE '!'")
        pending, _ = self.launch('pending', 10000, '2026-12-22')
        self.assertNotIn('celebrate', self.receive(pending))
        _, body = self.launch('payment', 5000, TODAY)
        self.assertNotIn('celebrate', body)
        self.assertEqual(self.marks(), {})

    def test_receipt_dated_in_the_previous_month_does_not_celebrate(self):
        self.launch('payment', 95000, '2026-12-01')
        pending, _ = self.launch('pending', 30000, '2026-11-28')
        self.assertNotIn('celebrate', self.receive(pending, day='2026-11-29'))
        self.assertEqual(self.store.snapshot(TODAY)['monthly_received_cents'], 95000)
        self.assertEqual(self.marks(), {})

    def test_salary_and_december_projects_do_not_count(self):
        self.launch('payment', 95000, '2026-12-01')
        for category in ('salary', 'project'):
            _, body = self.launch('payment', 30000, TODAY, category=category, source='Empresa fictícia ' + category)
            self.assertNotIn('celebrate', body)
        self.assertEqual(self.marks(), {})

    def test_without_a_monthly_goal_there_is_no_monthly_celebration(self):
        config = copy.deepcopy(CONFIG)
        config['monthly_goals'] = {}
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder, config)
            self.assertIsNone(store.snapshot(TODAY)['monthly_target_cents'])
            before = rei_events.watch(store, TODAY)
            proposal = store.proposal({'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['5000'], 'date': TODAY, 'label': 'x', 'income_category': 'freelance'})
            store.apply(proposal)
            self.assertIsNone(rei_events.celebrate(store, before, store.snapshot(TODAY), 'agora'))


class UndoAndCancelTest(CelebrationCase):
    def test_undo_keeps_the_mark_and_the_same_goal_does_not_celebrate_again(self):
        self.launch('payment', 60000, '2026-12-05')
        pending, _ = self.launch('pending', 50000, '2026-12-22')
        body = self.receive(pending)
        self.assertIn('celebrate', body)
        status, undone = self.post('/api/action', {'action': 'undo', 'event_id': body['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, undone)
        self.assertNotIn('celebrate', undone)
        self.assertEqual(undone['state']['monthly_received_cents'], 60000)
        self.assertIn(KEY, self.marks())  # desfazer não apaga a marca
        self.assertNotIn('celebrate', self.receive(pending))  # mesma meta, mesmo mês: já comemorada
        self.assertEqual(list(self.marks()), [KEY])

    def test_undoing_a_cancellation_that_brings_the_receipt_back_never_celebrates(self):
        self.launch('payment', 60000, '2026-12-05')
        received, _ = self.launch('payment', 50000, '2026-12-10')
        with self.store.connection() as db:
            db.execute("DELETE FROM meta WHERE key LIKE 'rei!_celebrated:%' ESCAPE '!'")
        row = self.entry(received)
        status, cancelled = self.post('/api/action', {'entity': 'ledger', 'action': 'cancel', 'id': received, 'revision': row['revision'],
                                                      'request_key': 'cancelar-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, cancelled)
        self.assertNotIn('celebrate', cancelled)
        self.assertEqual(cancelled['state']['monthly_received_cents'], 60000)
        status, undone = self.post('/api/action', {'action': 'undo', 'event_id': cancelled['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, undone)
        self.assertEqual(undone['state']['monthly_received_cents'], 110000)  # o recebido voltou e cruzou a meta
        self.assertNotIn('celebrate', undone)
        self.assertEqual(self.marks(), {})


class GoalChangeTest(CelebrationCase):
    def goal(self, cents, expected):
        result = self.store.manage_monthly_goal('update', '2026-12', f'{cents / 100:.2f}', 'meta-' + uuid.uuid4().hex, expected)
        self.assertNotIn('error', result)

    def test_raised_goal_beaten_again_celebrates_again_with_another_key(self):
        self.launch('payment', 60000, '2026-12-05')
        first, _ = self.launch('pending', 50000, '2026-12-22')
        self.assertIn('celebrate', self.receive(first))
        self.goal(150000, 100000)
        second, _ = self.launch('pending', 50000, '2026-12-23')
        body = self.receive(second)
        self.assertEqual(body['celebrate'], {'kind': 'month', 'month': '2026-12', 'target_cents': 150000, 'received_cents': 160000,
                                             'previous_target_cents': 80000, 'again': True})
        self.assertEqual(set(self.marks()), {KEY, 'rei_celebrated:2026-12:150000'})

    def test_lowered_goal_then_forecast_or_agenda_never_celebrates(self):
        self.launch('payment', 60000, '2026-12-05')
        self.goal(50000, 100000)  # o recebido passa a meta só porque ela baixou: não é uma escrita de recebimento
        _, body = self.launch('scheduled', 20000, '2026-12-30')
        self.assertNotIn('celebrate', body)
        status, agenda = self.post('/api/action', {'entity': 'agenda', 'action': 'create', 'date': '2026-12-27', 'place': 'Clínica Sol',
                                                   'time_note': 'manhã', 'request_key': 'agenda-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, agenda)
        self.assertNotIn('celebrate', agenda)
        self.assertEqual(self.marks(), {})


    def test_lowered_goal_after_undo_does_not_celebrate_the_same_month_again(self):
        # Revisão da 3.14.0: comemorou, desfez, a meta baixou e o mesmo recebimento foi confirmado de novo. Só a meta aumentada
        # comemora de novo; a baixada não comemora nem grava marca.
        self.launch('payment', 60000, '2026-12-05')
        first, _ = self.launch('pending', 50000, '2026-12-22')
        body = self.receive(first)
        self.assertIn('celebrate', body)
        status, undone = self.post('/api/action', {'action': 'undo', 'event_id': body['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, undone)
        self.goal(90000, 100000)
        again = self.receive(first)
        self.assertEqual((again['state']['monthly_received_cents'], again['state']['monthly_target_cents']), (110000, 90000))
        self.assertNotIn('celebrate', again)
        self.assertEqual(list(self.marks()), [KEY])
        # De volta à meta já comemorada (R$ 1.000,00): também não comemora.
        self.post('/api/action', {'action': 'undo', 'event_id': again['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})
        self.goal(100000, 90000)
        self.assertNotIn('celebrate', self.receive(first))
        self.assertEqual(list(self.marks()), [KEY])

    def test_lowered_goal_beaten_first_then_raised_goal_celebrates_again(self):
        # A meta menor batida primeiro comemora (é a primeira do mês); a maior, batida depois, comemora de novo.
        self.goal(90000, 100000)
        self.launch('payment', 60000, '2026-12-05')
        _, body = self.launch('payment', 30000, TODAY)
        self.assertEqual((body['celebrate']['target_cents'], body['celebrate']['again']), (90000, False))
        self.goal(100000, 90000)
        _, body = self.launch('payment', 10000, TODAY)
        self.assertEqual((body['celebrate']['target_cents'], body['celebrate']['again']), (100000, True))
        self.assertEqual(set(self.marks()), {KEY, 'rei_celebrated:2026-12:90000'})


class ConcurrencyTest(CelebrationCase):
    def test_two_simultaneous_crossings_celebrate_exactly_once(self):
        self.launch('payment', 90000, '2026-12-05')
        first, _ = self.launch('pending', 20000, '2026-12-22')
        second, _ = self.launch('pending', 30000, '2026-12-23')
        # As duas leituras de antes acontecem antes das duas escritas: as duas veem o mês abaixo da meta.
        barrier, original = threading.Barrier(2), rei_events.watch_action
        def watch_then_wait(store, payload, day):
            seen = original(store, payload, day)
            barrier.wait(timeout=20)
            return seen
        results = []
        with patch.object(rei_events, 'watch_action', watch_then_wait):
            threads = [threading.Thread(target=lambda i=i: results.append(self.receive(i))) for i in (first, second)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)
        self.assertEqual(len(results), 2)
        self.assertEqual(sum('celebrate' in r for r in results), 1)
        self.assertEqual(list(self.marks()), [KEY])

    def test_mark_is_insert_or_ignore_decided_by_rowcount(self):
        self.launch('payment', 90000, '2026-12-05')
        before = rei_events.watch(self.store, TODAY)
        proposal = self.store.proposal({'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['200'], 'date': TODAY, 'label': 'x', 'income_category': 'freelance'})
        self.store.apply(proposal)
        after = self.store.snapshot(TODAY)
        winners = [rei_events.celebrate(self.store, before, after, f'vez {i}') for i in range(3)]
        self.assertEqual(sum(w is not None for w in winners), 1)
        self.assertEqual(self.marks()[KEY]['at'], 'vez 0')  # a primeira gravação fica: nada é trocado

    def test_busy_database_keeps_the_write_and_only_skips_the_celebration(self):
        self.launch('payment', 90000, '2026-12-05')
        pending, _ = self.launch('pending', 20000, '2026-12-22')
        with patch.object(rei_events, 'celebrate', side_effect=sqlite3.OperationalError('database is locked')):
            body = self.receive(pending)
        self.assertNotIn('celebrate', body)
        self.assertEqual(self.entry(pending)['status'], 'received')


class RetryTest(CelebrationCase):
    """Revisão da 3.14.0: a resposta da primeira confirmação se perde e a pessoa repete o mesmo pedido."""
    def test_repeated_receive_with_the_same_request_key_gets_the_same_celebration(self):
        self.launch('payment', 60000, '2026-12-05')
        pending, _ = self.launch('pending', 50000, '2026-12-22')
        row = self.entry(pending)
        payload = {'entity': 'ledger', 'action': 'receive', 'id': pending, 'revision': row['revision'], 'date': TODAY,
                   'request_key': 'receber-' + uuid.uuid4().hex}
        status, first = self.post('/api/action', payload)
        self.assertEqual(status, 200, first)
        status, retry = self.post('/api/action', payload)
        self.assertEqual(status, 200, retry)
        self.assertEqual(retry.get('celebrate'), first['celebrate'])
        self.assertEqual(retry['state']['monthly_received_cents'], 110000)  # nada foi gravado duas vezes
        self.assertEqual(list(self.marks()), [KEY])
        # Outro pedido no mesmo mês, com a meta já batida, não herda a comemoração.
        other, _ = self.launch('pending', 10000, '2026-12-23')
        self.assertNotIn('celebrate', self.receive(other))
        # Desfeito o recebimento, a repetição do mesmo pedido não comemora (a meta deixou de estar batida).
        status, undone = self.post('/api/action', {'action': 'undo', 'event_id': first['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, undone)
        status, again = self.post('/api/action', payload)
        self.assertEqual(status, 200, again)
        self.assertLess(again['state']['monthly_received_cents'], 100000)
        self.assertNotIn('celebrate', again)

    def test_repeated_apply_of_the_same_proposal_gets_the_same_celebration(self):
        self.launch('payment', 60000, '2026-12-05')
        status, made = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['500.00'], 'date': TODAY,
                                                  'label': 'Plantão fictício', 'income_category': 'freelance', 'request_key': 'teste-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, made)
        status, first = self.post('/api/apply', {'id': made['id'], 'revision': 0})
        self.assertEqual(status, 200, first)
        status, retry = self.post('/api/apply', {'id': made['id'], 'revision': 0})
        self.assertEqual(status, 200, retry)
        self.assertEqual(first['celebrate']['received_cents'], 110000)
        self.assertEqual(retry.get('celebrate'), first['celebrate'])
        self.assertEqual(retry['state']['monthly_received_cents'], 110000)
        self.assertEqual(self.marks()[KEY]['request'], 'apply:' + made['id'])


    def test_repeated_apply_after_undo_and_another_receipt_does_not_celebrate(self):
        # Revisão da 3.14.0, duas abas: a aba A confirma o cartão X (comemora), desfaz e lança outro recebimento que leva o mês
        # de volta à meta; a aba B, ainda com o cartão X, toca em Confirmar. Nada é gravado e não há segunda comemoração.
        self.launch('payment', 60000, '2026-12-05')
        status, made = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['500.00'], 'date': TODAY,
                                                  'label': 'Plantão fictício', 'income_category': 'freelance', 'request_key': 'teste-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, made)
        status, first = self.post('/api/apply', {'id': made['id'], 'revision': 0})
        self.assertEqual(status, 200, first)
        self.assertIn('celebrate', first)
        status, undone = self.post('/api/action', {'action': 'undo', 'event_id': first['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})
        self.assertEqual((status, undone['state']['monthly_received_cents']), (200, 60000))
        _, other = self.launch('payment', 50000, TODAY)
        self.assertNotIn('celebrate', other)
        self.assertEqual(other['state']['monthly_received_cents'], 110000)
        status, repeat = self.post('/api/apply', {'id': made['id'], 'revision': 0})
        self.assertEqual(status, 200, repeat)
        self.assertEqual(repeat['state']['monthly_received_cents'], 110000)  # nada foi gravado de novo
        self.assertNotIn('celebrate', repeat)
        self.assertEqual(list(self.marks()), [KEY])

    def test_repeated_receive_after_undo_and_another_receipt_does_not_celebrate(self):
        self.launch('payment', 60000, '2026-12-05')
        pending, _ = self.launch('pending', 50000, '2026-12-22')
        row = self.entry(pending)
        payload = {'entity': 'ledger', 'action': 'receive', 'id': pending, 'revision': row['revision'], 'date': TODAY,
                   'request_key': 'receber-' + uuid.uuid4().hex}
        status, first = self.post('/api/action', payload)
        self.assertEqual(status, 200, first)
        self.assertIn('celebrate', first)
        self.post('/api/action', {'action': 'undo', 'event_id': first['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})
        _, other = self.launch('payment', 50000, TODAY)
        self.assertEqual(other['state']['monthly_received_cents'], 110000)
        status, repeat = self.post('/api/action', payload)
        self.assertEqual(status, 200, repeat)
        self.assertEqual(repeat['state']['monthly_received_cents'], 110000)
        self.assertNotIn('celebrate', repeat)
        self.assertEqual(list(self.marks()), [KEY])


class MidnightTest(CelebrationCase):
    """Revisão da 3.14.0: o dia vira entre a leitura de antes (server.today) e a escrita (domain.today), em Brasília."""
    def test_response_brings_the_new_day_and_the_new_month_goal_celebrates(self):
        self.launch('payment', 90000, '2026-12-05')
        pending, _ = self.launch('pending', 20000, '2026-12-18')
        self.store.config['monthly_goals']['2027-01'] = 20000
        row = self.entry(pending)
        with patch('domain.today', return_value='2027-01-01'):
            status, body = self.post('/api/action', {'entity': 'ledger', 'action': 'receive', 'id': pending, 'revision': row['revision'],
                                                     'request_key': 'receber-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, body)
        received = next(r for r in body['state']['ledger'] if r['id'] == pending)
        self.assertEqual(received['received_on'], '2027-01-01')
        self.assertEqual((body['state']['date'], body['state']['month']), ('2027-01-01', '2027-01'))
        self.assertEqual(body['state']['monthly_received_cents'], 20000)
        self.assertEqual(body['celebrate'], {'kind': 'month', 'month': '2027-01', 'target_cents': 20000, 'received_cents': 20000,
                                             'previous_target_cents': 100000, 'again': False})
        self.assertIn('rei_celebrated:2027-01:20000', self.marks())

    def test_apply_response_brings_the_new_day_and_a_won_month_does_not_celebrate(self):
        self.launch('payment', 30000, '2026-12-05')
        self.store.config['monthly_goals']['2027-01'] = 20000
        with patch('domain.today', return_value='2027-01-01'):
            self.launch('payment', 25000, '2027-01-01')  # janeiro já batido, lido no dia novo
            status, made = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['100.00'], 'date': '2027-01-01',
                                                      'label': 'Plantão fictício', 'income_category': 'freelance', 'request_key': 'teste-' + uuid.uuid4().hex})
            self.assertEqual(status, 200, made)
            status, body = self.post('/api/apply', {'id': made['id'], 'revision': 0})
        self.assertEqual(status, 200, body)
        self.assertEqual(body['state']['date'], '2027-01-01')
        self.assertEqual(body['state']['monthly_received_cents'], 35000)
        self.assertNotIn('celebrate', body)

    def test_recomputed_before_matches_the_official_number_on_the_same_day(self):
        self.launch('payment', 60000, '2026-12-05')
        self.launch('payment', 5000, '2026-12-03', category='salary')
        before = rei_events.watch(self.store, TODAY)
        state = self.store.snapshot(TODAY)
        moved = rei_events.Watch('2026-12-19', before.month, -1, before.rows, before.ledger)
        self.assertEqual(rei_events.received_before(moved, state), state['monthly_received_cents'])


class ServedFilesTest(unittest.TestCase):
    """Na hospedagem: a tela e a biblioteca do confete vão só para o painel; o visitante sem senha é mandado para /entrar."""
    FILES = {'/celebration.js': 'celebration.js', '/vendor/canvas-confetti-1.9.4.js': 'vendor/canvas-confetti-1.9.4.js',
             '/vendor/canvas-confetti-LICENSE.txt': 'vendor/canvas-confetti-LICENSE.txt'}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name)
        Store(folder, copy.deepcopy(CONFIG))
        (folder / 'config.json').write_text(json.dumps(CONFIG))
        salt = bytes(range(16))
        self.password = 'senha-apenas-ficticia-123'
        auth = {'salt': salt.hex(), 'iterations': 600000, 'password_hash': hashlib.pbkdf2_hmac('sha256', self.password.encode(), salt, 600000).hex()}
        (folder / 'owner-auth.json').write_text(json.dumps(auth))
        criar_usuario(folder, auth)
        self.app = CloudApplication(folder, 'https://example.test')

    def request(self, path, method='GET', payload=None, cookie=''):
        body = json.dumps(payload).encode() if payload is not None else b''
        env = {'PATH_INFO': path, 'REQUEST_METHOD': method, 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie,
               'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)), 'HTTP_ORIGIN': 'https://example.test',
               'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': '127.0.0.1'}
        result = {}

        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))
        result['body'] = b''.join(self.app(env, start))
        return result

    def test_panel_only(self):
        for path in self.FILES:
            with self.subTest(visitor=path):
                answer = self.request(path)
                self.assertEqual((answer['status'], answer['headers'].get('Location')), (303, '/entrar'))
        entered = self.request('/entrar', 'POST', corpo(self.password))
        self.assertEqual(entered['status'], 200)
        cookie = SimpleCookie()
        cookie.load(entered['headers']['Set-Cookie'])
        header = SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value
        for path, name in self.FILES.items():
            with self.subTest(owner=path):
                answer = self.request(path, cookie=header)
                self.assertEqual(answer['status'], 200)
                self.assertEqual(answer['body'], (ROOT / 'static' / name).read_bytes())
                self.assertRegex(answer['headers']['Content-Type'], r'^(text|application)/(javascript|plain)')
        panel = self.request('/', cookie=header)['body'].decode()
        self.assertIn('<script src="/celebration.js" defer></script>', panel)
        self.assertNotIn('canvas-confetti', panel)


class RuleUnitTest(unittest.TestCase):
    def state(self, received, target=100000, rows=()):
        return {'date': TODAY, 'month': '2026-12', 'monthly_target_cents': target, 'monthly_received_cents': received, 'ledger': list(rows)}

    def row(self, ident, status='received', day=TODAY, cents=1000, category='freelance', revision=0):
        return {'id': ident, 'status': status, 'received_on': day if status == 'received' else None, 'amount_cents': cents,
                'revision': revision, 'income_category': category}

    def test_needs_before_below_and_after_at_or_above(self):
        before = rei_events.Watch(TODAY, '2026-12', 99999, {})
        self.assertTrue(rei_events.crossed(before, self.state(100000, rows=[self.row('a')])))
        self.assertFalse(rei_events.crossed(rei_events.Watch(TODAY, '2026-12', 100000, {}), self.state(120000, rows=[self.row('a')])))
        self.assertFalse(rei_events.crossed(before, self.state(99999, rows=[self.row('a')])))

    def test_needs_a_receipt_touched_by_this_write(self):
        untouched = rei_events.Watch(TODAY, '2026-12', 50000, {'a': rei_events._signature(self.row('a'))})
        self.assertFalse(rei_events.crossed(untouched, self.state(100000, rows=[self.row('a')])))
        self.assertFalse(rei_events.crossed(rei_events.Watch(TODAY, '2026-12', 50000, {}), self.state(100000, rows=[self.row('a', status='pending')])))
        self.assertFalse(rei_events.crossed(rei_events.Watch(TODAY, '2026-12', 50000, {}), self.state(100000, rows=[self.row('a', day='2026-11-30')])))
        self.assertFalse(rei_events.crossed(rei_events.Watch(TODAY, '2026-12', 50000, {}), self.state(100000, rows=[self.row('a', category='salary')])))

    def test_without_target_or_with_another_day_nothing(self):
        before = rei_events.Watch(TODAY, '2026-12', 0, {})
        self.assertFalse(rei_events.crossed(before, self.state(100000, target=None, rows=[self.row('a')])))
        self.assertFalse(rei_events.crossed(before, self.state(100000, target=0, rows=[self.row('a')])))
        self.assertFalse(rei_events.crossed(rei_events.Watch('2026-12-19', '2026-12', 0, {}), self.state(100000, rows=[self.row('a')])))
        self.assertFalse(rei_events.crossed(None, self.state(100000, rows=[self.row('a')])))

    def test_key_has_month_and_target(self):
        self.assertEqual(rei_events.key('2026-12', 100000), KEY)

    def test_only_receipt_actions_are_watched(self):
        for action in ('undo', 'cancel', 'notes', 'reschedule', None):
            self.assertIsNone(rei_events.watch_action(None, {'action': action}, TODAY))


if __name__ == '__main__':
    unittest.main()
