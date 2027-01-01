"""Rei 3 (3.16.0, fatia S4): todas as rotas novas e as que ganharam campos, numa base fictícia, com a tabela meta antes e depois
(docs/rei3/contratos.md, seções 5 e 10). Só podem aparecer as chaves da D1, as da Rei 2 e as que as operações já gravavam; valor
já existente só muda nos campos previstos (``seen_at``, ``removed_at``, a edição do salário); ``ledger``, ``workplaces`` e
``agenda`` ficam iguais, exceto o que foi confirmado. GET não grava nada nem muda ``version``.
"""
import json
import sys
import unittest
import uuid
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_rei3_dados import DAY, Rei3Case  # noqa: E402

import chat_rules  # noqa: E402
import rei_state  # noqa: E402
from operations import place_key  # noqa: E402

D1 = (rei_state.PAYDAY_PREFIX, rei_state.ALIAS_PREFIX, rei_state.SALARY_PREFIX, rei_state.RECORD_PREFIX, rei_state.CREATED_CARD_PREFIX,
      rei_state.PLACE_OFF_PREFIX)  # D13
REI2 = ('rei_initiative:', 'rei_missed_shown:', 'rei_celebrated:', 'rei_reminders')
EXISTING = ('chat_', 'day_opening', 'opening_message:', 'action_request:', 'income_category:', 'shift_entries:', 'same_job_answer:',
            'monthly_goal', 'monthly_request:', 'auto_backup:', 'goal_start', 'created_workplace:')


class RoutesMetaTest(Rei3Case):
    def test_every_route_keeps_meta_to_the_authorized_keys(self):
        self.at(7, 0)
        today_item = self.launch('pending', 20000, day=DAY)
        self.launch('pending', 15000, day='2027-01-05')
        self.ok('/api/action', {'action': 'create', 'entity': 'agenda', 'date': '2027-01-20', 'state': 'possible', 'workplace_id': self.sol,
                                'request_key': uuid.uuid4().hex})
        before = self.meta()
        tables = {name: self.table(name) for name in ('ledger', 'workplaces', 'agenda', 'client_agreements', 'payment_checks')}

        # GET em horário de pagamento, antes e depois do bom dia: nada é gravado.
        for hour in (8, 9):
            self.at(hour, 30)
            first = self.state()
            self.assertEqual(self.get('/api/version')['version'], first['version'])
            self.assertEqual(self.state()['version'], first['version'])
            self.assertEqual(self.meta(), before)

        self.at(8, 0)
        self.ok('/api/day-open', {})
        self.at(9, 0)
        payday = self.ok('/api/rei-payday', {'request_key': uuid.uuid4().hex})
        self.assertTrue(payday['created'])
        self.ok('/api/rei-seen', {'kind': 'payday', 'message_id': payday['message_id'], 'request_key': uuid.uuid4().hex})
        self.ok('/api/rei-seen', {'kind': 'initiative', 'request_key': uuid.uuid4().hex})

        self.at(10, 0)
        undone_card = self.propose({'kind': 'workplace', 'category': 'freelance', 'name': 'Bar Exemplo Leste', 'mode': 'fixed', 'amount': '0'})
        status, undone = self.undo(self.apply(undone_card)['event_id'])
        self.assertEqual(status, 200, undone)
        kept_card = self.propose({'kind': 'workplace', 'category': 'project', 'name': 'Agência Teste', 'mode': 'hourly', 'amount': '90',
                                  'payment_days': 10})
        self.ok('/api/proposal-edit', {'id': kept_card, 'changes': {'payment_days': 12}, 'revision': 0})
        self.apply(kept_card, 1)
        dropped_card = self.propose({'kind': 'workplace', 'category': 'freelance', 'name': 'Bar Descartado', 'mode': 'fixed', 'amount': '0'})
        self.ok('/api/discard', {'id': dropped_card})
        salary = self.propose({'kind': 'workplace', 'category': 'salary', 'name': 'Empresa Exemplo', 'amount': '3000', 'pay_day': 5})
        self.apply(salary)
        key = place_key('Empresa Exemplo')
        self.ok('/api/salary-source', {'action': 'edit', 'key': key, 'amount': '3100', 'pay_day': 6, 'request_key': uuid.uuid4().hex})
        self.ok('/api/salary-source', {'action': 'remove', 'key': key, 'request_key': uuid.uuid4().hex})
        taught = self.propose({'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['30'], 'date': DAY, 'label': 'Plantão fictício',
                               'income_category': 'freelance', 'alias': {'term': 'clinica sl', 'target': 'Clínica Sol'}})
        self.apply(taught)
        self.ok('/api/rei-alias', {'key': place_key('clinica sl'), 'request_key': uuid.uuid4().hex})
        with self.store.connection() as db:  # rascunho pela metade: parado há 40 minutos, de hoje
            draft = {'v': chat_rules.DRAFT_VERSION, 'day': DAY, 'turns': 1, 'intent': 'launch', 'amount': 5000, 'asked_message_id': 1}
            for name, value in (('chat_draft', json.dumps(draft)), ('chat_draft_at', (self.clock - timedelta(minutes=40)).isoformat())):
                db.execute('INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (name, value))
        self.ok('/api/chat', {'text': chat_rules.DROP_HALF_VALUE, 'request_key': uuid.uuid4().hex})
        # D13: [Não sugerir mais esse local] pelo chat e [Voltar a sugerir] nos Ajustes.
        self.ok('/api/chat', {'text': 'não sugerir mais Clínica Sol', 'request_key': uuid.uuid4().hex})
        self.ok('/api/rei-place-off', {'key': place_key('Clínica Sol'), 'request_key': uuid.uuid4().hex})
        self.ok('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex})

        after = self.meta()
        new = sorted(k for k in set(after) - set(before) if not k.startswith(D1 + REI2 + EXISTING))
        self.assertEqual(new, [])
        self.assertEqual(sorted(k[:len('rei_payday:base:')] for k in after if k.startswith(rei_state.PAYDAY_PREFIX)), ['rei_payday:base:'])
        self.assertEqual({k for k in after if k.startswith(rei_state.CREATED_CARD_PREFIX)},
                         {rei_state.CREATED_CARD_PREFIX + undone_card, rei_state.CREATED_CARD_PREFIX + kept_card})
        self.assertEqual([k for k in before if k not in after and not k.startswith('chat_')], [])
        changed = {k for k in before if k in after and after[k] != before[k]}
        self.assertEqual(sorted(k for k in changed if not k.startswith(('chat_', 'monthly_goal', 'goal_start'))), [])
        self.assertTrue(json.loads(after[rei_state.ALIAS_PREFIX + place_key('clinica sl')])['removed_at'])
        self.assertTrue(json.loads(after[rei_state.SALARY_PREFIX + key])['removed_at'])
        self.assertTrue(json.loads(after[rei_state.PLACE_OFF_PREFIX + place_key('Clínica Sol')])['removed_at'])

        # ledger: só o lançamento confirmado entra; os que já existiam ficam iguais, inclusive o do payday (nada foi recebido).
        ledger = self.table('ledger')
        self.assertEqual([row for row in ledger if row in tables['ledger']], tables['ledger'])
        self.assertEqual(len(ledger), len(tables['ledger']) + 1)
        self.assertIn(today_item, [row[0] for row in ledger])
        places = self.table('workplaces')
        self.assertEqual([row for row in places if row in tables['workplaces']], tables['workplaces'])
        self.assertEqual(sorted(row[1] for row in places if row not in tables['workplaces']), ['Agência Teste'])
        self.assertEqual(self.table('agenda'), tables['agenda'])
        self.assertEqual(self.table('payment_checks'), tables['payment_checks'])
        agreements = self.table('client_agreements')
        self.assertEqual(len(agreements), len(tables['client_agreements']) + 1)
        self.assertEqual(agreements[-1][1], 12)

        # Leitura final: GET não muda a version.
        state = self.state()
        self.assertEqual(self.state()['version'], state['version'])
        self.assertEqual(self.meta(), after)


if __name__ == '__main__':
    unittest.main()
