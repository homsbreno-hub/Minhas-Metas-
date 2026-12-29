"""Rei 2 (3.15.0, fatia S4): comemoração da meta do mês nas rotas que podem mudar o recebido (docs/rei2/contratos.md, seção 3).

``rei_events.watch_route`` leva a regra da 3.14.0 (``tests/test_rei_celebration.py``) a ``/api/action``, ``/api/apply``,
``/api/proposal-edit``, ``/api/workplace-edit`` e ``/api/client-agreement``:
- comemora só quando a escrita leva o recebido do mês de abaixo da meta para a meta ou acima e algum lançamento recebido no mês
  mudou; previsto, salário, mês anterior e mês já batido nunca comemoram;
- uma vez por meta e mês (marca ``rei_celebrated:``), de novo só com a meta aumentada; repetição do mesmo pedido devolve a
  mesma comemoração, desfeita não;
- no código da 3.14.0, editar cartão, forma de pagamento ou acordo do cliente não muda nenhum lançamento: essas rotas nunca
  comemoram sozinhas. "Cruzar a meta" nelas é simulado com uma escrita de recebimento dentro do mesmo ``with`` (o que uma versão
  futura da rota faria);
- a leitura de antes e a marca nunca transformam uma escrita confirmada em erro.

Dados fictícios, dia fixo em 20/12/2026. ``RoutesOverHttpTest`` roda pelas rotas de verdade quando ``server.py`` já usa
``watch_route`` (trecho da S4 aplicado pela S2 na integração); antes disso, fica pulado com o motivo.
"""
import copy
import inspect
import json
import sqlite3
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import rei_events
import server
from domain import Store
from test_rei_celebration import CelebrationCase

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-11': 80000, '2026-12': 100000})
TODAY = '2026-12-20'
KEY = 'rei_celebrated:2026-12:100000'
NEW_ROUTES = ('/api/proposal-edit', '/api/workplace-edit', '/api/client-agreement')


class StoreCase(unittest.TestCase):
    """Base fictícia num Store real, sem servidor: cada rota é a mesma chamada de domínio que o servidor faz, dentro do
    ``watch_route``."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        clock = patch('domain.today', return_value=TODAY)
        clock.start()
        self.addCleanup(clock.stop)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))

    def ids(self):
        return {r['id'] for r in self.store.snapshot(TODAY)['ledger']}

    def card(self, kind, cents, day, category='freelance', source='Clínica Sol'):
        return self.store.proposal({'kind': kind, 'source': source, 'amounts': [f'{cents / 100:.2f}'], 'date': day,
                                    'label': 'Plantão fictício', 'income_category': category})

    def launch(self, kind, cents, day, category='freelance', source='Clínica Sol'):
        before = self.ids()
        self.store.apply(self.card(kind, cents, day, category, source))
        (made,) = self.ids() - before
        return made

    def entry(self, ident):
        return next(r for r in self.store.snapshot(TODAY)['ledger'] if r['id'] == ident)

    def receive_payload(self, ident, day=TODAY):
        return {'entity': 'ledger', 'action': 'receive', 'id': ident, 'revision': self.entry(ident)['revision'], 'date': day,
                'request_key': 'receber-' + uuid.uuid4().hex}

    def receive(self, ident, day=TODAY):
        return self.store.command(self.receive_payload(ident, day))

    def through(self, route, write, payload=None, request=None):
        """A rota inteira: leitura de antes, escrita, estado oficial de depois e marca. Devolve (resultado da escrita, comemoração)."""
        with rei_events.watch_route(self.store, route, payload, TODAY) as w:
            result = write()
            state = self.store.snapshot()
            w.settle(self.store, state, request, 'agora (fictício)')
        return result, w.result

    def marks(self):
        with self.store.connection() as db:
            return {r['key']: json.loads(r['value']) for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'rei!_celebrated:%' ESCAPE '!'")}

    def totals(self):
        state = self.store.snapshot(TODAY)
        ledger = {r['id']: (r['amount_cents'], r['status'], r['received_on'], r['due_on'], r['income_category']) for r in state['ledger']}
        return ledger, state['monthly_received_cents'], state['monthly_pending_cents'], state['received_cents']

    def workplace(self, mode='hourly', amount='100.00'):
        return self.store.add_workplace({'name': 'Clínica Sol', 'mode': mode, 'amount': amount, 'category': 'freelance'})

    def edit_workplace(self, ident):
        return {'id': ident, 'mode': 'fixed', 'amount': '500.00', 'expected': {'mode': 'hourly', 'amount_cents': 10000},
                'request_key': 'forma-' + uuid.uuid4().hex}

    def edit_agreement(self, ident):
        return {'id': ident, 'payment_days': 30, 'notes': 'Paga no fim do mês (fictício).', 'expected': {'payment_days': None, 'notes': ''},
                'request_key': 'acordo-' + uuid.uuid4().hex}

    def real_write(self, route):
        """A escrita de verdade de cada rota nova, no código da 3.14.0. Devolve (payload, função da escrita)."""
        if route == '/api/proposal-edit':
            ident = self.card('payment', 10000, TODAY)
            payload = {'id': ident, 'changes': {'amounts': ['5000.00']}, 'revision': 0}
            return payload, lambda: self.store.edit_proposal(payload['id'], payload['changes'], payload['revision'])
        place = self.workplace()
        if route == '/api/workplace-edit':
            payload = self.edit_workplace(place)
            return payload, lambda: self.store.edit_workplace(payload)
        payload = self.edit_agreement(place)
        return payload, lambda: self.store.edit_agreement(payload)


class EachRouteTest(StoreCase):
    """Os casos do plano, um por rota: cruzar → 1; editar sem mudar o recebido → 0; recebido em mês anterior → 0; previsto → 0."""
    def test_action_receipt_that_crosses_celebrates_once_with_official_numbers(self):
        self.launch('payment', 60000, '2026-12-05')
        pending = self.launch('pending', 50000, '2026-12-22')
        payload = self.receive_payload(pending)
        _, found = self.through('/api/action', lambda: self.store.command(payload), payload)
        self.assertEqual(found, {'kind': 'month', 'month': '2026-12', 'target_cents': 100000, 'received_cents': 110000,
                                 'previous_target_cents': 80000, 'again': False})
        self.assertEqual(self.marks()[KEY]['request'], 'action:' + payload['request_key'])  # o pedido vem do payload
        self.assertEqual(self.marks()[KEY]['at'], 'agora (fictício)')

    def test_apply_card_that_crosses_celebrates(self):
        self.launch('payment', 70000, '2026-12-02')
        ident = self.card('payment', 30000, TODAY)
        _, found = self.through('/api/apply', lambda: self.store.apply(ident), {'id': ident})
        self.assertEqual((found['received_cents'], found['target_cents']), (100000, 100000))
        self.assertEqual(self.marks()[KEY]['request'], 'apply:' + ident)

    def test_new_routes_cross_only_when_the_write_changes_the_month_receipt(self):
        # "client-agreement que muda o recebido do mês e cruza → 1": simulado com o recebimento dentro do mesmo with.
        for route in NEW_ROUTES:
            with self.subTest(route=route):
                self.setUp()
                self.launch('payment', 90000, '2026-12-05')
                pending = self.launch('pending', 20000, '2026-12-22')
                payload, write = self.real_write(route)
                _, found = self.through(route, lambda: (write(), self.receive(pending)), payload)
                self.assertEqual((found['month'], found['target_cents'], found['received_cents']), ('2026-12', 100000, 110000))
                self.assertEqual(list(self.marks()), [KEY])
                self.assertIsNone(self.marks()[KEY]['request'])  # essas rotas não repetem comemoração

    def test_real_writes_of_the_new_routes_change_no_entry_and_never_celebrate(self):
        # Mês a R$ 1,00 da meta: qualquer recebimento comemoraria. Editar cartão, forma de pagamento e acordo não muda nada.
        for route in NEW_ROUTES:
            with self.subTest(route=route):
                self.setUp()
                self.launch('payment', 99900, '2026-12-05')
                self.launch('pending', 50000, '2026-12-22')
                payload, write = self.real_write(route)
                before = self.totals()
                result, found = self.through(route, write, payload)
                self.assertIsNone(found)
                self.assertEqual(self.totals(), before)
                self.assertEqual(self.marks(), {})
                self.assertNotIn('error', result)

    def test_edited_card_counts_only_when_confirmed(self):
        # Cartão pending editado para um valor que bateria a meta: o recebido não muda; a comemoração vem na confirmação.
        self.launch('payment', 60000, '2026-12-05')
        ident = self.card('payment', 10000, TODAY)
        payload = {'id': ident, 'changes': {'amounts': ['500.00']}, 'revision': 0}
        _, found = self.through('/api/proposal-edit', lambda: self.store.edit_proposal(ident, payload['changes'], 0), payload)
        self.assertIsNone(found)
        self.assertEqual(self.store.snapshot(TODAY)['monthly_received_cents'], 60000)
        _, found = self.through('/api/apply', lambda: self.store.apply(ident, None, 1), {'id': ident})
        self.assertEqual(found['received_cents'], 110000)

    def test_receipt_dated_in_the_previous_month_never_celebrates_in_any_route(self):
        for route in rei_events.ROUTES:
            with self.subTest(route=route):
                self.setUp()
                self.launch('payment', 95000, '2026-12-01')
                old = self.launch('pending', 30000, '2026-11-28')
                payload = self.receive_payload(old, day='2026-11-29') if route == '/api/action' else {'id': 'x'}
                _, found = self.through(route, lambda: self.store.command(self.receive_payload(old, day='2026-11-29')), payload)
                self.assertIsNone(found)
                self.assertEqual(self.store.snapshot(TODAY)['monthly_received_cents'], 95000)
                self.assertEqual(self.marks(), {})

    def test_general_received_with_previous_months_is_not_the_month_receipt(self):
        # Novembro recebido (R$ 900,00) leva o recebido geral a passar a meta do mês; dezembro continua abaixo dela.
        self.launch('payment', 90000, '2026-11-10')
        pending = self.launch('pending', 10000, '2026-12-22')
        for route in rei_events.ROUTES:
            with self.subTest(route=route):
                payload = self.receive_payload(pending) if route == '/api/action' else {'id': 'x'}
                _, found = self.through(route, lambda: None, payload)
                self.assertIsNone(found)
        payload = self.receive_payload(pending)
        _, found = self.through('/api/action', lambda: self.store.command(payload), payload)
        state = self.store.snapshot(TODAY)
        self.assertEqual((state['monthly_received_cents'], state['received_cents']), (10000, 100000))
        self.assertIsNone(found)
        self.assertEqual(self.marks(), {})

    def test_forecast_never_celebrates_in_any_route(self):
        for route in rei_events.ROUTES:
            with self.subTest(route=route):
                self.setUp()
                self.launch('payment', 60000, '2026-12-05')
                payload = {'entity': 'ledger', 'action': 'create'} if route == '/api/action' else {'id': 'x'}
                _, found = self.through(route, lambda: [self.launch(kind, 80000, '2026-12-29') for kind in ('pending', 'scheduled')], payload)
                self.assertIsNone(found)
                state = self.store.snapshot(TODAY)
                self.assertGreaterEqual(state['monthly_received_cents'] + state['monthly_pending_cents'], 100000)
                self.assertEqual(self.marks(), {})

    def test_small_receipt_next_to_a_big_forecast_does_not_celebrate(self):
        # Recebido R$ 700,00 + previsto R$ 500,00 passa a meta de R$ 1.000,00, mas previsto nunca conta.
        for route in rei_events.ROUTES:
            with self.subTest(route=route):
                self.setUp()
                self.launch('payment', 60000, '2026-12-05')
                self.launch('pending', 50000, '2026-12-28')
                small = self.launch('pending', 10000, '2026-12-22')
                payload = self.receive_payload(small) if route == '/api/action' else {'id': 'x'}
                _, found = self.through(route, lambda: self.receive(small), payload)
                state = self.store.snapshot(TODAY)
                self.assertEqual((state['monthly_received_cents'], state['monthly_pending_cents']), (70000, 50000))
                self.assertIsNone(found)
                self.assertEqual(self.marks(), {})

    def test_salary_and_december_projects_never_celebrate(self):
        self.launch('payment', 95000, '2026-12-01')
        for category in ('salary', 'project'):
            ident = self.card('payment', 30000, TODAY, category=category, source='Empresa fictícia ' + category)
            _, found = self.through('/api/apply', lambda: self.store.apply(ident), {'id': ident})
            self.assertIsNone(found)
        self.assertEqual(self.marks(), {})

    def test_month_already_won_before_the_write_never_celebrates(self):
        self.launch('payment', 120000, '2026-12-01')
        pending = self.launch('pending', 10000, '2026-12-22')
        for route in rei_events.ROUTES:
            with self.subTest(route=route):
                payload = self.receive_payload(pending) if route == '/api/action' else {'id': 'x'}
                _, found = self.through(route, lambda: None, payload)
                self.assertIsNone(found)
        payload = self.receive_payload(pending)
        self.assertIsNone(self.through('/api/action', lambda: self.store.command(payload), payload)[1])
        self.assertEqual(self.marks(), {})


class WhichWritesAreWatchedTest(StoreCase):
    def test_undo_cancel_notes_and_reschedule_are_not_watched_in_action(self):
        # Desfazer um cancelamento devolve o recebido e cruza a meta: não é conquista nova (regra da 3.14.0).
        self.launch('payment', 60000, '2026-12-05')
        received = self.launch('payment', 50000, '2026-12-10')
        with self.store.connection() as db:
            db.execute("DELETE FROM meta WHERE key LIKE 'rei!_celebrated:%' ESCAPE '!'")
        cancel = {'entity': 'ledger', 'action': 'cancel', 'id': received, 'revision': self.entry(received)['revision'],
                  'request_key': 'cancelar-' + uuid.uuid4().hex}
        cancelled, found = self.through('/api/action', lambda: self.store.command(cancel), cancel)
        self.assertIsNone(found)
        undo = {'action': 'undo', 'event_id': cancelled['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex}
        _, found = self.through('/api/action', lambda: self.store.command(undo), undo)
        self.assertEqual(self.store.snapshot(TODAY)['monthly_received_cents'], 110000)
        self.assertIsNone(found)
        self.assertEqual(self.marks(), {})
        for action in ('undo', 'cancel', 'notes', 'reschedule', None):
            with rei_events.watch_route(self.store, '/api/action', {'action': action}, TODAY) as w:
                pass
            self.assertIsNone(w.before, action)

    def test_routes_outside_the_list_never_celebrate(self):
        self.launch('payment', 90000, '2026-12-05')
        pending = self.launch('pending', 20000, '2026-12-22')
        for route in ('/api/monthly-goal', '/api/general-goal', '/api/chat', '/api/earnings', '/api/discard', None):
            with rei_events.watch_route(self.store, route, {}, TODAY) as w:
                pass
            self.assertIsNone(w.before, route)
        _, found = self.through('/api/chat', lambda: self.receive(pending), {})
        self.assertIsNone(found)
        self.assertEqual(self.marks(), {})

    def test_request_of_matches_the_314_format(self):
        self.assertEqual(rei_events.request_of('/api/action', {'request_key': 'abc'}), 'action:abc')
        self.assertEqual(rei_events.request_of('/api/apply', {'id': 'p1'}), 'apply:p1')
        for route in NEW_ROUTES + ('/api/action', '/api/apply'):
            self.assertIsNone(rei_events.request_of(route, {}))
            self.assertIsNone(rei_events.request_of(route, None))
        self.assertIsNone(rei_events.request_of('/api/workplace-edit', {'request_key': 'abc', 'id': 'p1'}))


class RulesOf314KeptTest(StoreCase):
    """Uma vez por mês, meta maior, desfazer e repetição continuam valendo pelo gancho novo."""
    def goal(self, cents, expected):
        result = self.store.manage_monthly_goal('update', '2026-12', f'{cents / 100:.2f}', 'meta-' + uuid.uuid4().hex, expected)
        self.assertNotIn('error', result)

    def test_once_per_month_across_routes_and_again_only_with_a_raised_goal(self):
        self.launch('payment', 60000, '2026-12-05')
        first = self.launch('pending', 50000, '2026-12-22')
        payload, write = self.real_write('/api/client-agreement')
        (_, receipt), found = self.through('/api/client-agreement', lambda: (write(), self.receive(first)), payload)
        self.assertEqual(found['again'], False)
        self.store.command({'action': 'undo', 'event_id': receipt['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})
        self.assertIn(KEY, self.marks())  # desfazer não apaga a marca
        self.assertEqual(self.store.snapshot(TODAY)['monthly_received_cents'], 60000)
        payload = self.receive_payload(first)
        received, found = self.through('/api/action', lambda: self.store.command(payload), payload)
        self.assertIsNone(found)  # mesma meta, mesmo mês: já comemorada
        self.store.command({'action': 'undo', 'event_id': received['event_id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})
        self.goal(90000, 100000)
        _, found = self.through('/api/proposal-edit', lambda: self.receive(first), {'id': 'x'})
        self.assertEqual(self.store.snapshot(TODAY)['monthly_received_cents'], 110000)
        self.assertIsNone(found)  # meta baixada e batida: não comemora nem grava marca
        self.goal(150000, 90000)
        ident = self.card('payment', 50000, TODAY)
        _, found = self.through('/api/apply', lambda: self.store.apply(ident), {'id': ident})
        self.assertEqual((found['target_cents'], found['received_cents'], found['again']), (150000, 160000, True))
        self.assertEqual(set(self.marks()), {KEY, 'rei_celebrated:2026-12:150000'})

    def test_repeated_apply_through_the_hook_gets_the_same_celebration_and_not_after_undo(self):
        self.launch('payment', 60000, '2026-12-05')
        ident = self.card('payment', 50000, TODAY)
        _, first = self.through('/api/apply', lambda: self.store.apply(ident), {'id': ident})
        self.assertEqual(first['received_cents'], 110000)
        _, retry = self.through('/api/apply', lambda: self.store.apply(ident), {'id': ident})  # resposta perdida, mesmo cartão
        self.assertEqual(retry, first)
        self.assertEqual(self.store.snapshot(TODAY)['monthly_received_cents'], 110000)
        with self.store.connection() as db:
            event = db.execute('SELECT id FROM action_events WHERE request_key=?', (ident,)).fetchone()['id']
        self.store.command({'action': 'undo', 'event_id': event, 'request_key': 'desfazer-' + uuid.uuid4().hex})
        self.launch('payment', 50000, TODAY)  # outro recebimento leva o mês de volta à meta
        _, again = self.through('/api/apply', lambda: self.store.apply(ident), {'id': ident})
        self.assertIsNone(again)
        self.assertEqual(list(self.marks()), [KEY])

    def test_repeated_receive_through_the_hook_gets_the_same_celebration(self):
        self.launch('payment', 60000, '2026-12-05')
        pending = self.launch('pending', 50000, '2026-12-22')
        payload = self.receive_payload(pending)
        _, first = self.through('/api/action', lambda: self.store.command(payload), payload)
        _, retry = self.through('/api/action', lambda: self.store.command(payload), payload)
        self.assertIsNotNone(first)
        self.assertEqual(retry, first)
        other = self.launch('pending', 10000, '2026-12-23')
        other_payload = self.receive_payload(other)
        self.assertIsNone(self.through('/api/action', lambda: self.store.command(other_payload), other_payload)[1])


class FailureTest(StoreCase):
    def test_busy_database_on_the_mark_keeps_the_write_without_celebration(self):
        self.launch('payment', 90000, '2026-12-05')
        pending = self.launch('pending', 20000, '2026-12-22')
        payload = self.receive_payload(pending)
        with patch.object(rei_events, 'celebrate', side_effect=sqlite3.OperationalError('database is locked')):
            _, found = self.through('/api/action', lambda: self.store.command(payload), payload)
        self.assertIsNone(found)
        self.assertEqual(self.entry(pending)['status'], 'received')

    def test_busy_database_on_the_before_read_never_blocks_the_write(self):
        self.launch('payment', 90000, '2026-12-05')
        pending = self.launch('pending', 20000, '2026-12-22')
        for route in rei_events.ROUTES:
            with self.subTest(route=route):
                with patch.object(rei_events, 'watch', side_effect=sqlite3.OperationalError('database is locked')), \
                        patch.object(rei_events, 'watch_action', side_effect=sqlite3.OperationalError('database is locked')):
                    with rei_events.watch_route(self.store, route, {'action': 'receive'}, TODAY) as w:
                        pass
                self.assertIsNone(w.before)
        payload = self.receive_payload(pending)
        with patch.object(rei_events, 'watch_action', side_effect=sqlite3.OperationalError('database is locked')):
            result, found = self.through('/api/action', lambda: self.store.command(payload), payload)
        self.assertIsNone(found)
        self.assertEqual(self.entry(pending)['status'], 'received')
        self.assertEqual(self.marks(), {})  # sem leitura de antes não há transição provada: não comemora
        self.assertNotIn('error', result)

    def test_without_the_before_read_a_retry_gets_nothing_as_in_314(self):
        # Na 3.14.0, sem leitura de antes a resposta nunca trazia comemoração, nem a repetida. Continua assim.
        self.launch('payment', 60000, '2026-12-05')
        ident = self.card('payment', 50000, TODAY)
        _, first = self.through('/api/apply', lambda: self.store.apply(ident), {'id': ident})
        self.assertIsNotNone(first)
        with patch.object(rei_events, 'watch', side_effect=sqlite3.OperationalError('database is locked')):
            _, retry = self.through('/api/apply', lambda: self.store.apply(ident), {'id': ident})
        self.assertIsNone(retry)

    def test_error_in_the_write_leaves_the_with_as_it_came_and_without_result(self):
        self.launch('payment', 90000, '2026-12-05')
        with self.assertRaises(ValueError):
            with rei_events.watch_route(self.store, '/api/proposal-edit', {'id': 'nao-existe'}, TODAY) as w:
                self.store.edit_proposal('nao-existe', {'amounts': ['10.00']}, 0)
        self.assertIsNone(w.result)
        self.assertEqual(self.marks(), {})

    def test_settle_without_before_or_state_is_none(self):
        watch = rei_events.RouteWatch('/api/apply')
        self.assertIsNone(watch.settle(self.store, self.store.snapshot(TODAY)))
        self.assertIsNone(rei_events.RouteWatch('/api/apply', before=rei_events.watch(self.store, TODAY)).settle(self.store, None))

    def test_settle_without_moment_uses_now_in_sao_paulo(self):
        self.launch('payment', 90000, '2026-12-05')
        ident = self.card('payment', 20000, TODAY)
        with rei_events.watch_route(self.store, '/api/apply', {'id': ident}, TODAY) as w:
            self.store.apply(ident)
            w.settle(self.store, self.store.snapshot())
        self.assertIsNotNone(w.result)
        self.assertRegex(self.marks()[KEY]['at'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+-03:00$')


class ConcurrencyTest(StoreCase):
    def settle_together(self, watches):
        barrier, results = threading.Barrier(len(watches)), []
        def run(w, state):
            barrier.wait(timeout=20)
            results.append(w.settle(self.store, state, None, 'agora (fictício)'))
        threads = [threading.Thread(target=run, args=pair) for pair in watches]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        self.assertEqual(len(results), len(watches))
        return results

    def test_two_routes_crossing_at_the_same_time_celebrate_exactly_once(self):
        self.launch('payment', 90000, '2026-12-05')
        first = self.launch('pending', 20000, '2026-12-22')
        ident = self.card('payment', 30000, TODAY)
        payload = self.receive_payload(first)
        with rei_events.watch_route(self.store, '/api/action', payload, TODAY) as a, \
                rei_events.watch_route(self.store, '/api/apply', {'id': ident}, TODAY) as b:
            self.assertEqual((a.before.received_cents, b.before.received_cents), (90000, 90000))  # os dois leram abaixo da meta
            self.store.command(payload)
            self.store.apply(ident)
            state = self.store.snapshot()
        results = self.settle_together([(a, state), (b, state)])
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(list(self.marks()), [KEY])

    def test_agreement_edited_while_another_tab_crosses_gives_one_celebration(self):
        self.launch('payment', 90000, '2026-12-05')
        pending = self.launch('pending', 20000, '2026-12-22')
        receive = self.receive_payload(pending)
        agreement, write = self.real_write('/api/client-agreement')
        with rei_events.watch_route(self.store, '/api/action', receive, TODAY) as a, \
                rei_events.watch_route(self.store, '/api/client-agreement', agreement, TODAY) as b:
            self.store.command(receive)
            write()
            state = self.store.snapshot()
        results = self.settle_together([(a, state), (b, state)])
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(list(self.marks()), [KEY])


def _server_uses_watch_route():
    source = inspect.getsource(server.Handler.route_post)
    return source.count('rei_events.watch_route(') >= len(rei_events.ROUTES)


@unittest.skipUnless(_server_uses_watch_route(), 'server.py ainda não usa rei_events.watch_route nas 5 rotas (trecho da S4, aplicado pela S2 na integração)')
class RoutesOverHttpTest(CelebrationCase):
    """Pelas rotas de verdade: a resposta traz ``state`` e, só quando cruza, ``celebrate``."""
    def place(self):
        status, body = self.post('/api/workplaces', {'name': 'Clínica Sol', 'mode': 'hourly', 'amount': '100.00', 'category': 'freelance'})
        self.assertEqual(status, 200, body)
        return body['id']

    def test_new_routes_answer_with_state_and_without_celebration(self):
        self.launch('payment', 99900, '2026-12-05')
        place = self.place()
        status, made = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['100.00'], 'date': TODAY,
                                                  'label': 'Plantão fictício', 'income_category': 'freelance', 'request_key': 'c-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, made)
        calls = [('/api/proposal-edit', {'id': made['id'], 'changes': {'amounts': ['5000.00']}, 'revision': 0}),
                 ('/api/workplace-edit', {'id': place, 'mode': 'fixed', 'amount': '500.00', 'expected': {'mode': 'hourly', 'amount_cents': 10000},
                                          'request_key': 'forma-' + uuid.uuid4().hex}),
                 ('/api/client-agreement', {'id': place, 'payment_days': 30, 'notes': 'Fictício.', 'expected': {'payment_days': None, 'notes': ''},
                                            'request_key': 'acordo-' + uuid.uuid4().hex})]
        before = self.store.snapshot(TODAY)
        for path, payload in calls:
            with self.subTest(path=path):
                status, body = self.post(path, payload)
                self.assertEqual(status, 200, body)
                self.assertNotIn('celebrate', body)
                self.assertEqual(body['state']['monthly_received_cents'], 99900)
        after = self.store.snapshot(TODAY)
        self.assertEqual([(r['id'], r['amount_cents'], r['status']) for r in after['ledger']],
                         [(r['id'], r['amount_cents'], r['status']) for r in before['ledger']])
        self.assertEqual(self.marks(), {})
        # O cartão editado, confirmado, cruza a meta pela rota de confirmação.
        status, body = self.post('/api/apply', {'id': made['id'], 'revision': 1})
        self.assertEqual(status, 200, body)
        self.assertEqual(body['celebrate']['received_cents'], 599900)

    def test_receipt_and_agreement_at_the_same_time_celebrate_exactly_once(self):
        self.launch('payment', 90000, '2026-12-05')
        pending, _ = self.launch('pending', 20000, '2026-12-22')
        place = self.place()
        barrier, original = threading.Barrier(2), rei_events._before_route
        def read_then_wait(store, route, payload, day):
            seen = original(store, route, payload, day)
            barrier.wait(timeout=20)
            return seen
        calls = [('/api/action', {'entity': 'ledger', 'action': 'receive', 'id': pending, 'revision': self.entry(pending)['revision'],
                                  'date': TODAY, 'request_key': 'receber-' + uuid.uuid4().hex}),
                 ('/api/client-agreement', {'id': place, 'payment_days': 15, 'notes': '', 'expected': {'payment_days': None, 'notes': ''},
                                            'request_key': 'acordo-' + uuid.uuid4().hex})]
        results = []
        with patch.object(rei_events, '_before_route', read_then_wait):
            threads = [threading.Thread(target=lambda c=c: results.append(self.post(*c))) for c in calls]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(status == 200 for status, _ in results), results)
        self.assertEqual(sum('celebrate' in body for _, body in results), 1)
        self.assertEqual(list(self.marks()), [KEY])


if __name__ == '__main__':
    unittest.main()
