"""Rei 3 (3.16.0, fatias S4 e S5): rota dos pagamentos do dia. Contrato em docs/rei3/contratos.md, seções 4, 5.1, 7.2, 7.3 e 10.

Pelas rotas de verdade, com o relógio fixado pelo teste. As regras dos itens, dos horários e do texto são da S5 e entram aqui
pelas funções reais (na S4 eram versões de referência de ``test_rei3_dados.Rei3Case``); o que se confere é o servidor: quando grava, o que grava, a trava, o
estado (``rei.payday``, selo, ``next_expiry_at``) e o primeiro acesso a partir das 19h (D7).
"""
import json
import sys
import threading
import unittest
import uuid
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_rei3_dados import DAY, Rei3Case  # noqa: E402

import chat_rules  # noqa: E402
import rei_messages  # noqa: E402
import rei_state  # noqa: E402

YESTERDAY = '2027-01-11'


class PaydayCase(Rei3Case):
    def setUp(self):
        super().setUp()
        self.at(7, 0)
        self.item = self.launch('pending', 20000, day=DAY)  # a receber com data de hoje

    def open(self, hour, minute=0):
        self.at(hour, minute)
        return self.ok('/api/day-open', {})

    def payday(self):
        return self.ok('/api/rei-payday', {'request_key': uuid.uuid4().hex})

    def marks(self):
        return {k[len(rei_state.PAYDAY_PREFIX):]: json.loads(v) for k, v in self.meta().items() if k.startswith(rei_state.PAYDAY_PREFIX)}

    def payday_messages(self):
        with self.store.connection() as db:
            return [tuple(r) for r in db.execute("SELECT id,request_key FROM messages WHERE request_key LIKE 'payday:%' ORDER BY id")]


class SlotsTest(PaydayCase):
    def test_0859_does_not_create_and_0900_creates_one(self):
        """Mutações "payday sem trava de horário" e "payday no GET"."""
        self.open(8, 0)
        state = self.state()
        self.assertEqual((state['rei']['payday']['due'], state['rei']['payday']['next_slot']), (False, '09'))
        self.assertEqual(state['rei']['next_expiry_at'], f'{DAY}T09:00:00-03:00')
        self.at(8, 59)
        early = self.payday()
        self.assertEqual({k: v for k, v in early.items() if k != 'state'}, {'created': False})
        self.assertEqual((self.marks(), self.payday_messages()), ({}, []))
        self.at(9, 0)
        first = self.state()
        self.assertEqual((first['rei']['payday']['slot'], first['rei']['payday']['due'], first['rei']['payday']['items']), ('09', True, [self.item]))
        self.assertEqual(self.state()['version'], first['version'])  # GET não grava nada
        self.assertEqual((self.marks(), self.payday_messages()), ({}, []))
        body = self.payday()
        self.assertTrue(body['created'])
        marks = self.marks()
        self.assertEqual(set(marks), {DAY + ':09'})
        self.assertEqual({k: marks[DAY + ':09'][k] for k in ('message_id', 'entry_ids', 'seen_at', 'user')},
                         {'message_id': body['message_id'], 'entry_ids': [self.item], 'seen_at': None, 'user': None})
        self.assertEqual(self.payday_messages(), [(body['message_id'], f'payday:{DAY}:09')])
        state = body['state']
        self.assertEqual(state['messages'][-1]['id'], body['message_id'])
        # Os botões da mensagem e, depois, os do bom dia, que era a última mensagem (carry, 4.4).
        self.assertEqual([o['label'] for o in state['chat_options']], ['Já recebi', 'Ainda não', 'Fazer um registro',
                                                                       'Só vim conferir', 'Quanto falta?'])
        self.assertEqual((state['rei']['payday']['due'], state['rei']['payday']['message_id'], state['rei']['payday']['next_slot']),
                         (False, body['message_id'], '13'))
        self.assertIn({'kind': 'payday', 'message_id': body['message_id']}, state['rei']['waiting']['items'])
        self.assertEqual(state['rei']['next_expiry_at'], f'{DAY}T13:00:00-03:00')
        self.assertFalse(self.payday()['created'])  # uma mensagem por horário
        self.assertEqual(len(self.payday_messages()), 1)

    def test_opening_at_ten_waits_for_one_pm(self):
        self.open(10, 0)
        self.at(10, 1)
        self.assertFalse(self.payday()['created'])
        self.assertEqual(self.state()['rei']['payday']['next_slot'], '13')
        self.at(13, 0)
        self.assertTrue(self.payday()['created'])
        self.assertEqual(set(self.marks()), {DAY + ':13'})

    def test_app_closed_only_the_last_slot(self):
        self.open(8, 0)
        self.at(20, 0)
        self.assertTrue(self.payday()['created'])
        self.assertEqual(set(self.marks()), {DAY + ':19'})
        self.assertFalse(self.payday()['created'])
        self.assertIsNone(self.state()['rei']['payday']['next_slot'])

    def test_without_opening_item_or_reminders_nothing_is_created(self):
        self.at(9, 30)
        self.assertFalse(self.payday()['created'])  # sem bom dia hoje
        self.open(8, 0)
        self.ok('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex})
        self.at(9, 30)
        self.assertFalse(self.state()['rei']['payday']['due'])
        self.assertFalse(self.payday()['created'])
        self.ok('/api/rei-reminders', {'reminders': 'all', 'request_key': uuid.uuid4().hex})
        self.ok('/api/action', {'action': 'receive', 'id': self.item, 'revision': 0, 'date': DAY, 'request_key': uuid.uuid4().hex})
        self.assertEqual(self.state()['rei']['payday']['items'], [])
        self.assertFalse(self.payday()['created'])
        self.assertEqual(self.marks(), {})

    def test_two_calls_at_the_same_time_create_one(self):
        self.open(8, 0)
        self.at(9, 1)
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.post('/api/rei-payday', {'request_key': uuid.uuid4().hex})))
                   for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(body['created'] for _, body in results), [False, False, False, True])
        self.assertEqual(len(self.payday_messages()), 1)
        self.assertEqual(set(self.marks()), {DAY + ':09'})

    def test_request_key_is_required(self):
        for payload in ({}, {'request_key': ''}, {'request_key': 'x' * 101}):
            with self.subTest(payload=payload):
                status, body = self.post('/api/rei-payday', payload)
                self.assertEqual(status, 400, body)


class QuietTest(PaydayCase):
    def test_live_draft_card_and_recent_message_wait(self):
        """Mutação "payday interrompe o passo a passo"."""
        self.open(8, 0)
        self.at(9, 5)
        asked = self.store.message('assistant', 'Recebido ou a receber?')
        self.store.set_chat_draft({'v': chat_rules.DRAFT_VERSION, 'day': DAY, 'turns': 1, 'amount': 20000, 'asked_message_id': asked})
        body = self.payday()
        self.assertEqual((body['created'], body['retry_at']), (False, (self.clock + timedelta(minutes=2)).isoformat()))
        self.assertEqual(self.marks(), {})
        self.store.drop_chat_draft()
        self.at(9, 10)
        self.store.message('user', 'oi')
        self.assertIn('retry_at', self.payday())
        self.at(9, 12)
        ident = self.store.proposal({'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['5'], 'date': DAY, 'label': 'x', 'income_category': 'freelance'})
        self.store.message('assistant', 'Confira.', proposal_id=ident)
        self.assertIn('retry_at', self.payday())
        self.ok('/api/discard', {'id': ident})
        self.assertTrue(self.payday()['created'])


class OpeningAfterSevenTest(PaydayCase):
    def test_after_seven_pm_comes_right_after_the_opening_with_its_buttons(self):
        overdue = self.launch('pending', 15000, day=YESTERDAY)
        opened = self.open(19, 30)
        self.assertTrue(opened['first'])
        self.assertTrue(any(o['label'] == 'Já recebi' for o in opened['options']), opened['options'])
        payday = opened['payday']
        values = [o['value'] for o in payday['options']]
        self.assertIn(rei_messages.received_value({'amount_cents': 20000, 'source': 'Clínica Sol', 'due_on': DAY}, DAY), values)
        for option in opened['options']:  # os botões do bom dia vão junto (carry), sem repetir
            self.assertIn(option['value'], values)
        self.assertEqual(len(values), len(set(values)))
        self.assertEqual(set(self.marks()), {DAY + ':19'})
        self.assertEqual(self.marks()[DAY + ':19']['entry_ids'], [self.item])
        state = opened['state']
        self.assertEqual([m['request_key'] for m in state['messages'][-2:]], ['day-open:' + DAY, f'payday:{DAY}:19'])
        self.assertEqual(state['chat_options'], payday['options'])
        self.assertNotIn(overdue, state['rei']['payday']['items'])
        self.at(19, 40)
        self.assertFalse(self.payday()['created'])
        self.assertFalse(self.ok('/api/day-open', {})['first'])
        self.assertEqual(len(self.payday_messages()), 1)

    def test_before_seven_pm_only_the_opening(self):
        opened = self.open(18, 59)
        self.assertNotIn('payday', opened)
        self.assertEqual(self.marks(), {})
        self.assertEqual(opened['state']['rei']['payday']['next_slot'], '19')

    def test_after_seven_pm_without_reminders(self):
        self.ok('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex})
        opened = self.open(20, 0)
        self.assertNotIn('payday', opened)
        self.assertEqual(self.marks(), {})


class NotYetAndSeenTest(PaydayCase):
    def test_not_yet_records_nothing_and_the_item_comes_back(self):
        self.open(8, 0)
        self.at(13, 0)
        self.assertTrue(self.payday()['created'])
        frozen = {name: self.table(name) for name in ('ledger', 'payment_checks', 'proposals', 'workplaces', 'agenda')}
        before = self.meta()
        self.at(13, 5)
        self.ok('/api/chat', {'text': rei_messages.NOT_YET_VALUE, 'request_key': uuid.uuid4().hex})
        self.assertEqual({name: self.table(name) for name in frozen}, frozen)
        self.assertEqual(sorted(k for k in set(self.meta()) ^ set(before) if not k.startswith('chat_')), [])
        self.at(19, 0)
        state = self.state()
        self.assertEqual((state['rei']['payday']['slot'], state['rei']['payday']['due'], state['rei']['payday']['items']), ('19', True, [self.item]))
        self.assertTrue(self.payday()['created'])
        self.assertEqual(set(self.marks()), {DAY + ':13', DAY + ':19'})

    def test_seen_writes_only_seen_at_and_the_badge_leaves(self):
        self.open(8, 0)
        self.at(9, 0)
        ident = self.payday()['message_id']
        mark = self.marks()[DAY + ':09']
        status, body = self.post('/api/rei-seen', {'kind': 'payday', 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 400, body)
        self.ok('/api/rei-seen', {'kind': 'payday', 'message_id': ident + 99, 'request_key': uuid.uuid4().hex})
        self.assertEqual(self.marks()[DAY + ':09'], mark)
        state = self.ok('/api/rei-seen', {'kind': 'payday', 'message_id': ident, 'request_key': uuid.uuid4().hex})['state']
        seen = self.marks()[DAY + ':09']
        self.assertEqual(set(seen) ^ set(mark), set())
        self.assertEqual({k: v for k, v in seen.items() if k != 'seen_at'}, {k: v for k, v in mark.items() if k != 'seen_at'})
        self.assertEqual(seen['seen_at'], self.clock.isoformat())
        self.assertTrue(state['rei']['payday']['seen'])
        self.assertNotIn('payday', [i['kind'] for i in state['rei']['waiting']['items']])
        self.at(9, 30)
        self.ok('/api/rei-seen', {'kind': 'payday', 'message_id': ident, 'request_key': uuid.uuid4().hex})
        self.assertEqual(self.marks()[DAY + ':09'], seen)  # seen_at não muda

    def test_buttons_and_badge_leave_when_the_item_is_received(self):
        self.open(8, 0)
        self.at(9, 0)
        self.payday()
        state = self.ok('/api/action', {'action': 'receive', 'id': self.item, 'revision': 0, 'date': DAY, 'request_key': uuid.uuid4().hex})['state']
        self.assertEqual(state['chat_options'], [])
        self.assertNotIn('payday', [i['kind'] for i in state['rei']['waiting']['items']])


if __name__ == '__main__':
    unittest.main()
