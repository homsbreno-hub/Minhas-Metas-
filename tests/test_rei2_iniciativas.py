"""Rei 2 (3.15.0), fatia S3: bom dia com no máximo um lembrete (D4), bom dia ao vivo (P2, D6) e mês não batido (D7).

Dados fictícios. ``rei_messages`` e ``rei_initiatives`` são puros; os casos de mês não batido também passam pelo retrato
oficial (``Store.snapshot``, base temporária) para provar que o recebido é o do cálculo oficial (#91: salário nunca entra) e
que o previsto nunca entra.
"""
import copy
import json
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chat_rules  # noqa: E402
import rei_initiatives  # noqa: E402
import rei_messages  # noqa: E402
from domain import Store  # noqa: E402
from test_chat_rules import make_state, row  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TODAY = '2026-12-23'  # o mesmo dia de make_state()


def with_due(state):
    """``due`` como no retrato: a receber e agendados com data prevista até hoje."""
    state['due'] = [r for r in state['ledger'] if r['status'] in ('pending', 'scheduled') and r['due_on'] and r['due_on'] <= state['date']]
    return state


def base_state():
    """make_state() sem o trabalho da agenda (que, sem cliente cadastrado, espera registro) e sem vencidos."""
    state = make_state()
    state['schedule'] = []
    return with_due(state)


def receivable_state():
    state = base_state()
    state['ledger'] += [row('e1', 'Clínica Sol', 20000, 'pending', due_on='2026-12-20', work_on='2026-12-15'),
                        row('e4', 'Clínica Sol', 35000, 'pending', due_on='2026-12-21', work_on='2026-12-16')]
    return with_due(state)


def shift_state():
    state = base_state()
    state['workplaces'].append({'id': 'clinica-lua', 'name': 'Clínica Lua', 'mode': 'hourly', 'amount_cents': 8000, 'commission_divisor': None,
                                'category': 'freelance'})
    state['schedule'] = [{'id': 'ag-lua', 'revision': 0, 'date': '2026-12-21', 'place': 'Clínica Lua', 'workplace_id': 'clinica-lua',
                          'state': 'confirmed', 'status': 'Confirmado por você', 'entry_id': None, 'pay_mode': 'hourly'}]
    return state


FORBIDDEN = re.compile(r'obrigad|bem-vind|\bpront[oa]s?\b|cansad|vermelh|[~≈]', re.I)


class ReminderPriorityTest(unittest.TestCase):
    def test_overdue_receivable_comes_first_and_is_the_oldest(self):
        state = receivable_state()
        state['schedule'] = shift_state()['schedule']
        state['workplaces'] = shift_state()['workplaces']
        reminder = rei_initiatives.opening_reminder(state)
        self.assertEqual(reminder, {'kind': 'receivable', 'entry_id': 'e1', 'source': 'Clínica Sol', 'amount_cents': 20000, 'due_on': '2026-12-20'})
        day = rei_messages.compose_day(state, 8)
        self.assertEqual(day['initiative'], {'kind': 'opening', 'reminder_kind': 'receivable'})
        self.assertIn('Tem R$ 200,00 de Clínica Sol previsto para 20/12. Já caiu?', day['reply'])
        self.assertNotIn(rei_messages.DAY_QUESTION, day['reply'])
        self.assertNotIn('Clínica Lua', day['reply'], 'no máximo um lembrete')
        self.assertEqual([o['label'] for o in day['options']], ['Já recebi', 'Ainda não'])

    def test_without_overdue_the_reminder_is_the_missing_shift(self):
        state = shift_state()
        self.assertEqual(rei_initiatives.opening_reminder(state),
                         {'kind': 'missing_shift', 'agenda_id': 'ag-lua', 'date': '2026-12-21', 'place': 'Clínica Lua'})
        day = rei_messages.compose_day(state, 8)
        self.assertEqual(day['initiative']['reminder_kind'], 'missing_shift')
        self.assertIn('O trabalho de 21/12 em Clínica Lua ainda está sem registro.', day['reply'])
        self.assertEqual(day['options'], chat_rules.day_opening(state, 8)['options'])

    def test_reminders_off_is_the_plain_opening(self):
        # 'opening_only' (antigo) não chega aqui: rei_state.read_reminders o lê como 'off'. Mesmo assim, só 'all' traz lembrete.
        state = receivable_state()
        for setting in ('off', 'opening_only'):
            self.assertIsNone(rei_initiatives.opening_reminder(state, setting))
            day = rei_messages.compose_day(state, 8, setting)
            self.assertEqual({k: day[k] for k in ('greeting', 'reply', 'options')}, chat_rules.day_opening(state, 8), setting)
            self.assertIsNone(day['initiative']['reminder_kind'])

    def test_nothing_waiting_is_exactly_the_current_opening(self):
        state = base_state()
        self.assertIsNone(rei_initiatives.opening_reminder(state))
        opening = chat_rules.day_opening(state, 15)
        # Rei 3 (B4): o retorno ganha as bolhas (``lines``), uma por linha do mesmo texto.
        self.assertEqual(rei_messages.compose_day(state, 15), {**opening, 'lines': opening['reply'].split('\n'),
                                                              'initiative': {'kind': 'opening', 'reminder_kind': None}})

    def test_due_today_and_already_checked_today_are_not_reminded(self):
        state = base_state()
        state['ledger'].append(row('e-hoje', 'Clínica Sol', 20000, 'pending', due_on=TODAY))
        state['ledger'].append(row('e-visto', 'Clínica Sol', 30000, 'pending', due_on='2026-12-20'))
        with_due(state)
        next(r for r in state['due'] if r['id'] == 'e-visto')['checked_today'] = True
        self.assertIsNone(rei_initiatives.opening_reminder(state))

    def test_agenda_already_resolved_or_in_the_future_is_not_a_missing_shift(self):
        state = shift_state()
        for job in ({'date': TODAY}, {'state': 'worked'}, {'state': 'cancelled'}):
            changed = copy.deepcopy(state)
            changed['schedule'][0].update(job)
            self.assertIsNone(rei_initiatives.opening_reminder(changed), job)
        # Valor fixo de freelance com lançamento a receber só espera o recebimento (issue #45): não é turno que faltou.
        fixed = copy.deepcopy(state)
        fixed['workplaces'][-1]['mode'] = 'fixed'
        fixed['schedule'][0].update(pay_mode='fixed', entry_id='e-lua')
        fixed['ledger'].append(row('e-lua', 'Clínica Lua', 30000, 'scheduled', due_on='2027-01-05'))
        self.assertIsNone(rei_initiatives.opening_reminder(fixed))

    def test_compose_day_does_not_change_the_snapshot(self):
        state = receivable_state()
        before = json.loads(json.dumps(state))
        rei_messages.compose_day(state, 8)
        rei_messages.compose_opening_live(state)
        rei_initiatives.missed_month(state, set())
        self.assertEqual(state, before)


class ReceivedButtonTest(unittest.TestCase):
    def test_two_receivables_of_the_same_company_the_button_carries_the_oldest(self):
        """Corpus J01: dois previstos da mesma empresa. O botão leva o valor do mais antigo; o cartão continua obrigatório."""
        state = receivable_state()
        day = rei_messages.compose_day(state, 8)
        value = day['options'][0]['value']
        self.assertEqual(value, 'recebi R$ 200,00 de Clínica Sol previsto para 20/12')
        result = chat_rules.interpret(value, state)
        self.assertEqual(result['proposal']['kind'], 'receive', 'nunca grava direto: o botão monta o cartão')
        self.assertEqual(result['proposal']['entry_id'], 'e1')
        self.assertNotIn('350', value)

    def test_the_button_does_not_turn_the_due_date_into_the_receipt_date(self):
        state = receivable_state()
        value = rei_messages.compose_day(state, 8)['options'][0]['value']
        result = chat_rules.interpret(value, state)
        self.assertEqual(result['proposal']['date'], TODAY, 'a data prevista só escolhe a linha; o recebimento é de hoje')
        self.assertNotIn('work_date', result['proposal'])

    def same_value_state(self, second_due, second_status):
        """Cliente de valor fixo: o mesmo valor em todo trabalho (revisão da integração, dados-01)."""
        state = base_state()
        state['ledger'] += [row('e1', 'Clínica Sol', 20000, 'pending', due_on='2026-12-20', work_on='2026-12-15'),
                            row('e2', 'Clínica Sol', 20000, second_status, due_on=second_due, work_on='2026-12-16')]
        return with_due(state)

    def test_two_overdue_with_the_same_value_the_card_is_for_the_reminded_line(self):
        state = self.same_value_state('2026-12-21', 'pending')
        day = rei_messages.compose_day(state, 8)
        self.assertIn('previsto para 20/12. Já caiu?', day['reply'])
        result = chat_rules.interpret(day['options'][0]['value'], state)
        self.assertIsNotNone(result['proposal'], result['reply'])
        self.assertEqual((result['proposal']['kind'], result['proposal']['entry_id'], result['proposal']['date']), ('receive', 'e1', TODAY))

    def test_overdue_and_a_future_scheduled_with_the_same_value_the_card_is_for_the_overdue(self):
        state = self.same_value_state('2026-12-28', 'scheduled')
        result = chat_rules.interpret(rei_messages.compose_day(state, 8)['options'][0]['value'], state)
        self.assertIsNotNone(result['proposal'], result['reply'])
        self.assertEqual((result['proposal']['kind'], result['proposal']['entry_id']), ('receive', 'e1'))

    def test_typed_without_the_due_date_still_asks_to_choose_in_the_list(self):
        state = self.same_value_state('2026-12-21', 'pending')
        result = chat_rules.interpret('recebi R$ 200,00 de Clínica Sol', state)
        self.assertIsNone(result['proposal'])
        self.assertIn('mais de um pagamento', result['reply'])

    def test_due_date_that_matches_no_line_does_not_pick_one(self):
        state = self.same_value_state('2026-12-21', 'pending')
        result = chat_rules.interpret('recebi R$ 200,00 de Clínica Sol previsto para 19/12', state)
        self.assertIsNone(result['proposal'])
        self.assertIn('mais de um pagamento', result['reply'])

    def test_reminded_line_received_elsewhere_does_not_pick_another(self):
        """r2-chat-07: o lembrado (20/12) já foi recebido em outro aparelho; o [Já recebi] ainda na tela não monta o cartão do
        outro lançamento de mesmo valor (21/12), o que contaria um pagamento duas vezes."""
        state = self.same_value_state('2026-12-21', 'pending')
        value = rei_messages.compose_day(state, 8)['options'][0]['value']
        self.assertEqual(value, 'recebi R$ 200,00 de Clínica Sol previsto para 20/12')
        for entry in state['ledger']:
            if entry['id'] == 'e1':
                entry.update(status='received', received_on=TODAY)
        result = chat_rules.interpret(value, with_due(state))
        self.assertIsNone(result['proposal'], result['proposal'])
        self.assertIn('20/12', result['reply'])
        self.assertIn('Nada foi lançado', result['reply'])

    def test_not_yet_records_nothing(self):
        state = receivable_state()
        not_yet = rei_messages.compose_day(state, 8)['options'][1]
        self.assertEqual(not_yet, {'label': 'Ainda não', 'value': 'ainda não recebi'})
        result = chat_rules.interpret(not_yet['value'], state)
        self.assertIsNone(result['proposal'])
        self.assertIn('nada foi lançado', result['reply'])


class LengthTest(unittest.TestCase):
    def huge(self):
        state = base_state()
        state['owner'] = 'Pessoa Com Um Nome Fictício Bem Comprido Demais Para Caber'
        top = 1_000_000_000
        state.update(monthly_target_cents=top, monthly_received_cents=top // 2 + 1, monthly_pending_cents=top - 1)
        long_name = 'Clínica de Atendimento Integrado Exemplo do Bairro Novo Fictício ' * 4
        state['ledger'].append(row('e-big', long_name, 999_999_999, 'scheduled', due_on='2025-12-30'))
        return with_due(state), long_name

    def test_opening_with_reminder_long_name_and_big_values_fits_400_and_ends_a_sentence(self):
        state, long_name = self.huge()
        for hour in (0, 11, 12, 17, 18, 23):
            day = rei_messages.compose_day(state, hour)
            self.assertEqual(day['initiative']['reminder_kind'], 'receivable')
            self.assertLessEqual(len(day['reply']), 400)
            self.assertEqual(day['reply'][:400], day['reply'], 'o corte [:400] de open_day nunca muda o texto')
            self.assertTrue(day['reply'].endswith('Já caiu?'), day['reply'])
            self.assertIn('previsto para 30/12/2025', day['reply'], 'data de outro ano leva o ano')
            self.assertIn('…', day['reply'])
            self.assertNotIn('+1 outros', day['reply'])
        # O botão leva o nome inteiro, para o interpretador achar o lançamento.
        self.assertIn(' '.join(long_name.split())[:120], rei_messages.compose_day(state, 8)['options'][0]['value'])

    def test_missing_shift_with_long_place_fits_too(self):
        state = shift_state()
        state['owner'] = 'N' * 60
        state['workplaces'][-1]['name'] = state['schedule'][0]['place'] = 'Plantão ' * 40
        day = rei_messages.compose_day(state, 8)
        self.assertEqual(day['initiative']['reminder_kind'], 'missing_shift')
        self.assertLessEqual(len(day['reply']), 400)
        self.assertTrue(day['reply'].endswith('“Esperando você”.'))


class LiveOpeningTest(unittest.TestCase):
    def opened(self, state, hour=8):
        day = rei_messages.compose_day(state, hour)
        state['messages'] = [{'id': 7, 'role': 'assistant', 'text': day['reply'], 'opening': True, 'proposal_id': None,
                              'created_at': '2026-12-23T08:00:00-03:00', 'photo_ids': []}]
        return day

    def test_live_text_uses_current_numbers_and_drops_a_resolved_reminder(self):
        state = receivable_state()
        day = self.opened(state)
        self.assertEqual(rei_messages.compose_opening_live(state), day['reply'])
        # O recebimento lembrado foi confirmado em outra aba: o recebido do mês sobe e o lembrete sai.
        state['ledger'] = [r for r in state['ledger'] if r['id'] != 'e1'] + [row('e1', 'Clínica Sol', 20000, 'received', received_on=TODAY)]
        state['monthly_received_cents'] += 20000
        with_due(state)
        live = rei_messages.compose_opening_live(state)
        self.assertTrue(live.startswith('Bom dia, Pessoa fictícia!\n'))
        self.assertIn('R$ 770,00 recebidos', live)
        self.assertNotIn('Já caiu?', live)
        self.assertEqual(live.count('\n'), 1)
        self.assertEqual(state['messages'][0]['text'], day['reply'], 'messages.text nunca muda')

    def test_live_keeps_the_question_and_the_greeting_hour(self):
        state = base_state()
        self.opened(state, hour=20)
        state['monthly_received_cents'] = 300000
        live = rei_messages.compose_opening_live(state)
        self.assertTrue(live.startswith('Boa noite'))
        self.assertTrue(live.endswith(rei_messages.DAY_QUESTION))
        self.assertIn('Meta de dezembro batida', live)

    def test_live_drops_the_reminder_when_reminders_are_turned_off(self):
        state = receivable_state()
        self.opened(state)
        state['rei'] = {'reminders': 'off', 'initiative': {'message_id': 7}}
        self.assertNotIn('Já caiu?', rei_messages.compose_opening_live(state))

    def test_without_opening_message_there_is_no_live_text(self):
        state = base_state()
        state['messages'] = [{'id': 1, 'role': 'assistant', 'text': 'Outra conversa.'}]
        self.assertIsNone(rei_messages.compose_opening_live(state))


def cycle_state(day, month, target, received, pending=0, closed=None):
    return {'date': day, 'monthly_cycles': [{'month': month, 'target_cents': target, 'received_cents': received, 'pending_cents': pending,
                                             'closed': closed}]}


class MissedMonthPureTest(unittest.TestCase):
    def test_days_one_to_seven_only(self):
        for day, expected in (('2027-02-01', True), ('2027-02-07', True), ('2027-02-08', False), ('2027-02-28', False)):
            missed = rei_initiatives.missed_month(cycle_state(day, '2027-01', 300000, 100000), set())
            self.assertEqual(bool(missed), expected, day)

    def test_month_before_the_deploy_is_never_shown(self):
        self.assertIsNone(rei_initiatives.missed_month(cycle_state('2027-01-03', '2026-12', 300000, 100000), set()))
        self.assertIsNone(rei_initiatives.missed_month(cycle_state('2026-12-03', '2026-11', 300000, 100000), set()))
        self.assertTrue(rei_initiatives.missed_month(cycle_state('2027-01-03', '2026-12', 300000, 100000), set(), deploy_month='2026-12'))

    def test_no_goal_reached_goal_or_already_shown(self):
        self.assertIsNone(rei_initiatives.missed_month(cycle_state('2027-02-02', '2027-01', 0, 0), set()))
        self.assertIsNone(rei_initiatives.missed_month({'date': '2027-02-02', 'monthly_cycles': []}, set()))
        self.assertIsNone(rei_initiatives.missed_month(cycle_state('2027-02-02', '2027-01', 300000, 300000), set()))
        self.assertIsNone(rei_initiatives.missed_month(cycle_state('2027-02-02', '2027-01', 300000, 100000), {'2027-01'}))

    def test_pending_never_counts(self):
        missed = rei_initiatives.missed_month(cycle_state('2027-02-02', '2027-01', 300000, 100000, pending=500000), set())
        self.assertEqual(missed, {'month': '2027-01', 'target_cents': 300000, 'received_cents': 100000, 'source': 'ciclo'})

    def test_january_rollover(self):
        missed = rei_initiatives.missed_month(cycle_state('2028-01-05', '2027-12', 300000, 1), set())
        self.assertEqual(missed['month'], '2027-12')

    def test_closed_month_uses_the_snapshot_of_the_closing(self):
        closed = {'month': '2027-01', 'target_cents': 300000, 'received_cents': 90000, 'pending_cents': 0, 'outcome': 'not_reached'}
        missed = rei_initiatives.missed_month(cycle_state('2027-02-03', '2027-01', 300000, 400000, closed=closed), set())
        self.assertEqual(missed, {'month': '2027-01', 'target_cents': 300000, 'received_cents': 90000, 'source': 'retrato'})
        reached = dict(closed, received_cents=300000, outcome='reached')
        self.assertIsNone(rei_initiatives.missed_month(cycle_state('2027-02-03', '2027-01', 300000, 0, closed=reached), set()))


CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], goal_deadline='2027-06-30', monthly_goals={'2027-01': 300000})


class MissedMonthOfficialTest(unittest.TestCase):
    """Pelo retrato oficial: recebido do ciclo (#91), previsto fora, retrato do encerramento (D7). Nada é gravado."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.clock = patch('domain.today', return_value='2027-01-20')
        self.day = self.clock.start()
        self.addCleanup(self.clock.stop)

    def add(self, kind, amount, day, source='Freela Fictício'):
        self.store.apply(self.store.proposal({'kind': kind, 'source': source, 'label': 'Exemplo', 'date': day, 'amounts': [amount]}))

    def missed(self, day, shown=()):
        self.day.return_value = day
        return rei_initiatives.missed_month(self.store.snapshot(), set(shown))

    def test_received_plus_pending_above_the_goal_still_shows_and_salary_never_counts(self):
        self.add('payment', '1000', '2027-01-15')
        self.add('payment', '5000', '2027-01-16', 'Felhen')  # salário: nunca entra na meta do mês
        self.add('pending', '2500', '2027-01-31')            # previsto: nunca entra
        before = self.store.export()['tables']
        missed = self.missed('2027-02-07')
        self.assertEqual(missed, {'month': '2027-01', 'target_cents': 300000, 'received_cents': 100000, 'source': 'ciclo'})
        self.assertIsNone(self.missed('2027-02-08'))
        self.assertIsNone(self.missed('2027-02-07', shown=['2027-01']))
        self.assertEqual(self.store.export()['tables'], before, 'a elegibilidade só lê')

    def test_received_equal_to_the_goal_is_not_missed(self):
        self.add('payment', '3000', '2027-01-15')
        self.assertIsNone(self.missed('2027-02-01'))

    def test_closed_month_keeps_the_numbers_of_the_closing(self):
        self.add('payment', '1000', '2027-01-15')
        self.day.return_value = '2027-01-31'
        cycle = self.store.snapshot()['monthly_cycles'][0]
        self.store.manage_monthly_goal('close', '2027-01', request_key='close-fixture',
                                       expected={k: cycle[k] for k in ('target_cents', 'received_cents', 'pending_cents')})
        self.add('payment', '2500', '2027-01-31')  # depois do encerramento: o ciclo passa da meta, o retrato não muda
        self.assertGreaterEqual(self.store.snapshot('2027-02-02')['monthly_cycles'][0]['received_cents'], 300000)
        self.assertEqual(self.missed('2027-02-02'), {'month': '2027-01', 'target_cents': 300000, 'received_cents': 100000, 'source': 'retrato'})


class MissedMonthTextTest(unittest.TestCase):
    def test_text_uses_until_now_and_no_pending(self):
        missed = {'month': '2027-01', 'target_cents': 300000, 'received_cents': 100000, 'source': 'ciclo'}
        text = rei_messages.missed_month_text(missed, 'Ana')
        self.assertEqual(text, 'Ana, até agora você recebeu R$ 1.000,00 em janeiro. Nem todo mês é igual, e tudo bem. '
                               'Janeiro não foi tão fácil, mas o Rei acredita muito no seu potencial. O mês novo pode ser melhor. '
                               'Vamos juntos nessa.')
        self.assertTrue(rei_messages.missed_month_text(missed).startswith('Até agora, você recebeu R$ 1.000,00 em janeiro.'))
        self.assertLessEqual(len(rei_messages.missed_month_text(missed, 'N' * 300)), 400)
        self.assertEqual(rei_messages.missed_month_text(None), '')


class NeutralTextTest(unittest.TestCase):
    def test_no_forbidden_words_in_any_phrase(self):
        texts = []
        for state in (base_state(), receivable_state(), shift_state(), LengthTest().huge()[0]):
            for hour in (8, 14, 20):
                day = rei_messages.compose_day(state, hour)
                texts += [day['reply'], day['greeting']] + [o['label'] for o in day['options']]
            state['messages'] = [{'id': 7, 'role': 'assistant', 'text': rei_messages.compose_day(state, 8)['reply'], 'opening': True}]
            texts.append(rei_messages.compose_opening_live(state))
        texts.append(rei_messages.missed_month_text({'month': '2027-01', 'target_cents': 1, 'received_cents': 0, 'source': 'ciclo'}, 'Ana'))
        for text in texts:
            self.assertNotRegex(text, FORBIDDEN)


class DayOpenConcurrencyTest(unittest.TestCase):
    """Duas abas abrindo o dia ao mesmo tempo com o compose da Rei 2: um bom dia só, gravado inteiro (sem o corte [:400])."""

    def test_two_threads_one_opening(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder, copy.deepcopy(CONFIG))
            with patch('domain.today', return_value='2027-01-20'):
                store.apply(store.proposal({'kind': 'pending', 'source': 'Clínica Sol', 'label': 'Exemplo', 'date': '2027-01-10', 'amounts': ['200']}))
                gate, results = threading.Barrier(2), []

                def open_day():
                    gate.wait()
                    results.append(store.open_day(lambda state, hour: rei_messages.compose_day(state, hour, 'all')))

                threads = [threading.Thread(target=open_day) for _ in range(2)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                self.assertEqual(sorted(r['first'] for r in results), [False, True])
                with store.connection() as db:
                    texts = [r['text'] for r in db.execute("SELECT text FROM messages WHERE request_key LIKE 'day-open:%'")]
                    openings = db.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'opening_message:%'").fetchone()[0]
                    initiatives = db.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'rei_initiative:%'").fetchone()[0]
                self.assertEqual(len(texts), 1)
                self.assertEqual(openings, 1)
                self.assertLessEqual(initiatives, 1)  # a marca é gravada pela S2 no open_day
                self.assertIn('Tem R$ 200,00 de Clínica Sol previsto para 10/01. Já caiu?', texts[0])
                self.assertEqual(texts[0], next(r for r in results if r['first'])['text'])


if __name__ == '__main__':
    unittest.main()
