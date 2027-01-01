"""Rei 3 (3.16.0), fatia S5: bom dia da Rei 3 (D7, B4, A8 "quase lá") e local sem trabalho recente (A7, a partir de
08/01/2027; docs/rei3/contratos.md, seções 6.6 e 6.7).

Funções puras, dados fictícios. O catálogo de frases é da S3 (``rei_voice``): aqui ele é trocado por um dublê para provar
onde a frase entra e que os números continuam os do cálculo oficial.
"""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chat_rules  # noqa: E402
import rei_initiatives  # noqa: E402
import rei_messages  # noqa: E402
from test_chat_rules import row  # noqa: E402

TODAY = '2027-01-20'


def work(ident, source, day, status='received', category='freelance', **kw):
    return row(ident, source, 20000, status, category, received_on=kw.pop('received_on', day if status == 'received' else None),
               due_on=kw.pop('due_on', None), work_on=day, created=day + 'T22:00:00-03:00', **kw)


def idle_state(today=TODAY, extra=()):
    """Bar Exemplo: trabalho a cada 7 dias (mediana 7), parado desde 15/12 (36 dias em 20/01). Café Exemplo: a cada 3 dias,
    parado desde 31/12 (20 dias; 20/3 é mais que 36/7). Clínica Sol: trabalhou ontem."""
    ledger = [work('b1', 'Bar Exemplo', '2026-12-01'), work('b2', 'Bar Exemplo', '2026-12-08'), work('b3', 'bar exemplo', '2026-12-15'),
              work('c1', 'Café Exemplo', '2026-12-25'), work('c2', 'Café Exemplo', '2026-12-28'), work('c3', 'Café Exemplo', '2026-12-31'),
              work('s1', 'Clínica Sol', '2027-01-05'), work('s2', 'Clínica Sol', '2027-01-12'), work('s3', 'Clínica Sol', '2027-01-19')]
    ledger += list(extra)
    return {'date': today, 'month': today[:7], 'month_end': today[:8] + '31', 'owner': 'Pessoa fictícia', 'ledger': ledger, 'due': [],
            'schedule': [], 'pending_proposals': [], 'messages': [], 'chat_options': [],
            'workplaces': [{'id': 'bar', 'name': 'Bar Exemplo', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None, 'category': 'freelance'}],
            'monthly_target_cents': 300000, 'monthly_received_cents': 60000, 'monthly_pending_cents': 0, 'goal_cents': 3000000,
            'received_cents': 60000, 'pending_cents': 0, 'cash_gap_cents': 2940000, 'monthly_goals': {'2027-01': 300000},
            'deadline': '2027-06-30', 'goal_start': '2026-10-01'}


class IdlePlaceTest(unittest.TestCase):
    def test_most_idle_relative_to_the_habit(self):
        found = rei_initiatives.idle_place(idle_state(), ())
        self.assertEqual(found, {'kind': 'idle_place', 'place': 'Café Exemplo', 'place_key': 'cafe exemplo', 'last_work_on': '2026-12-31',
                                 'median_days': 3, 'idle_days': 20})
        self.assertEqual([p['place'] for p in rei_initiatives.idle_places(idle_state())], ['Café Exemplo', 'Bar Exemplo'])

    def test_recent_suggestions_are_skipped_and_the_registered_name_is_used(self):
        found = rei_initiatives.idle_place(idle_state(), ['Café  Exemplo'])
        self.assertEqual((found['place'], found['place_key'], found['median_days'], found['idle_days']), ('Bar Exemplo', 'bar exemplo', 7, 36))
        self.assertIsNone(rei_initiatives.idle_place(idle_state(), ('cafe exemplo', 'bar exemplo')))

    def test_only_from_january_8(self):
        self.assertEqual(rei_initiatives.IDLE_PLACE_FROM, '2027-01-08')
        self.assertIsNone(rei_initiatives.idle_place(idle_state('2027-01-07'), ()))
        self.assertIsNotNone(rei_initiatives.idle_place(idle_state('2027-01-08'), ()))

    def test_thresholds(self):
        # Mínimo de 14 dias, mesmo com o costume de 3 em 3 dias: em 13/01 o Café está parado há 13 dias.
        self.assertNotIn('cafe exemplo', [p['place_key'] for p in rei_initiatives.idle_places(idle_state('2027-01-13'))])
        self.assertIn('cafe exemplo', [p['place_key'] for p in rei_initiatives.idle_places(idle_state('2027-01-14'))])
        # Duas vezes a mediana: o Bar (7 dias) precisa de 14; com mediana 10, precisaria de 20.
        ledger = [work('x1', 'Local Lento', '2026-12-01'), work('x2', 'Local Lento', '2026-12-11'), work('x3', 'Local Lento', '2026-12-21')]
        state = idle_state('2027-01-09', ledger)
        self.assertNotIn('local lento', [p['place_key'] for p in rei_initiatives.idle_places(state)])
        state['date'] = '2027-01-10'
        self.assertIn('local lento', [p['place_key'] for p in rei_initiatives.idle_places(state)])
        # Mais de 120 dias parado: não sugere.
        old = [work('o1', 'Local Antigo', '2026-08-01'), work('o2', 'Local Antigo', '2026-08-08'), work('o3', 'Local Antigo', '2026-09-20')]
        self.assertNotIn('local antigo', [p['place_key'] for p in rei_initiatives.idle_places(idle_state(extra=old))])
        self.assertIn('local antigo', [p['place_key'] for p in rei_initiatives.idle_places(idle_state('2027-01-18', old))])

    def test_needs_three_distinct_work_days_of_freelance_or_project(self):
        two = [work('t1', 'Local Novo', '2026-12-01'), work('t2', 'Local Novo', '2026-12-08'), work('t3', 'Local Novo', '2026-12-08')]
        self.assertNotIn('local novo', [p['place_key'] for p in rei_initiatives.idle_places(idle_state(extra=two))])
        cancelled = two + [work('t4', 'Local Novo', '2026-12-15', status='cancelled')]
        self.assertNotIn('local novo', [p['place_key'] for p in rei_initiatives.idle_places(idle_state(extra=cancelled))])
        projects = [work(f'p{i}', 'Agencia Sigma', d, category='project') for i, d in enumerate(('2026-11-01', '2026-11-15', '2026-12-01'))]
        self.assertIn('agencia sigma', [p['place_key'] for p in rei_initiatives.idle_places(idle_state(extra=projects))])
        salary = [work(f'e{i}', 'Empresa Beta', d, category='salary') for i, d in enumerate(('2026-11-05', '2026-11-20', '2026-12-05'))]
        self.assertNotIn('empresa beta', [p['place_key'] for p in rei_initiatives.idle_places(idle_state(extra=salary))])
        no_date = [{**work(f'n{i}', 'Sem Data', d), 'work_on': None} for i, d in enumerate(('2026-11-05', '2026-11-20', '2026-12-05'))]
        self.assertNotIn('sem data', [p['place_key'] for p in rei_initiatives.idle_places(idle_state(extra=no_date))])

    def test_anything_booked_from_today_removes_the_place(self):
        booked = [work('f1', 'Café Exemplo', '2027-01-25', status='scheduled', received_on=None, due_on='2027-01-30')]
        self.assertNotIn('cafe exemplo', [p['place_key'] for p in rei_initiatives.idle_places(idle_state(extra=booked))])
        waiting = [work('f2', 'Café Exemplo', '2026-12-31', status='pending', received_on=None, due_on='2027-01-25')]
        self.assertNotIn('cafe exemplo', [p['place_key'] for p in rei_initiatives.idle_places(idle_state(extra=waiting))])
        state = idle_state()
        state['schedule'] = [{'id': 'ag', 'date': TODAY, 'place': 'Café Exemplo', 'workplace_id': None, 'state': 'possible'}]
        self.assertNotIn('cafe exemplo', [p['place_key'] for p in rei_initiatives.idle_places(state)])
        state['schedule'][0]['state'] = 'cancelled'
        self.assertIn('cafe exemplo', [p['place_key'] for p in rei_initiatives.idle_places(state)])

    def test_place_key_is_the_one_of_operations_and_parity_with_presentation(self):
        import operations
        for name in ('Café  Exemplo', 'BAR exemplo', 'Clínica São João'):
            self.assertEqual(rei_initiatives.place_key(name), operations.place_key(name))
            self.assertEqual(rei_initiatives.place_key(name), rei_initiatives._place_key(name))


class OpeningTest(unittest.TestCase):
    def test_idle_place_reminder_comes_after_the_others(self):
        state = idle_state()
        day = rei_messages.compose_day(state, 8)
        self.assertEqual(day['initiative'], {'kind': 'opening', 'reminder_kind': 'idle_place', 'place_key': 'cafe exemplo'})
        line = 'Faz 20 dias sem trabalho em Café Exemplo; você costuma ir a cada 3 dias. Quer uma mensagem pronta para mandar para lá?'
        self.assertTrue(day['reply'].endswith('\n' + line), day['reply'])
        self.assertNotIn(rei_messages.DAY_QUESTION, day['reply'])
        self.assertEqual(day['options'], [{'label': 'Ver mensagem pronta', 'value': 'mensagem pronta para Café Exemplo'},
                                          {'label': 'Agora não', 'value': 'agora não'},
                                          # D13 (30/12/2026): [Não sugerir mais esse local] por último.
                                          {'label': 'Não sugerir mais esse local', 'value': 'não sugerir mais Café Exemplo'}])
        self.assertEqual(day['lines'], day['reply'].split('\n'))
        self.assertEqual(len(day['lines']), 3)
        # Vencido ou turno que faltou vêm antes (no máximo um lembrete).
        state['ledger'].append(row('v', 'Clínica Sol', 30000, 'pending', due_on='2027-01-10'))
        state['due'] = [state['ledger'][-1]]
        self.assertEqual(rei_messages.compose_day(state, 8)['initiative'], {'kind': 'opening', 'reminder_kind': 'receivable'})

    def test_recent_places_and_reminders_off(self):
        state = idle_state()
        day = rei_messages.compose_day(state, 8, 'all', ['cafe exemplo'])
        self.assertEqual(day['initiative']['place_key'], 'bar exemplo')
        self.assertIn('Faz 36 dias sem trabalho em Bar Exemplo; você costuma ir a cada 7 dias.', day['reply'])
        off = rei_messages.compose_day(state, 8, 'off')
        self.assertEqual(off['initiative'], {'kind': 'opening', 'reminder_kind': None})
        self.assertNotIn('Faz ', off['reply'])
        self.assertIsNone(rei_initiatives.opening_reminder(state, 'off'))

    def test_today_payments_never_enter_the_opening(self):
        """D7: o bom dia não ganha os itens de hoje; eles vêm no horário seguinte."""
        state = idle_state()
        state['ledger'].append(row('hoje', 'Central Freela Exemplo', 20000, 'pending', due_on=TODAY))
        state['due'] = [state['ledger'][-1]]
        day = rei_messages.compose_day(state, 10, 'all', ['cafe exemplo', 'bar exemplo'])
        self.assertEqual(day['initiative']['reminder_kind'], None)
        self.assertNotIn('Central Freela', day['reply'])
        self.assertNotIn('Central Freela', json.dumps(day['options'], ensure_ascii=False))

    def test_daily_habit_text(self):
        reminder = {'kind': 'idle_place', 'place': 'Bar Exemplo', 'place_key': 'bar exemplo', 'median_days': 1, 'idle_days': 14}
        self.assertEqual(rei_messages.reminder_line(reminder, TODAY),
                         'Faz 14 dias sem trabalho em Bar Exemplo; você costuma ir todo dia. Quer uma mensagem pronta para mandar para lá?')

    def test_long_names_fit_400(self):
        state = idle_state()
        state['owner'] = 'N' * 60
        long_name = 'Café ' * 40
        for item in state['ledger']:
            if item['source'] == 'Café Exemplo':
                item['source'] = long_name
        day = rei_messages.compose_day(state, 8)
        self.assertEqual(day['initiative']['reminder_kind'], 'idle_place')
        self.assertLessEqual(len(day['reply']), 400)
        self.assertTrue(day['reply'].endswith('mandar para lá?'))

    def test_place_message_is_neutral_without_values(self):
        text = rei_messages.place_message('Café Exemplo')
        self.assertEqual(text, 'Oi! Tudo bem? Estou com horários livres nos próximos dias. Se precisarem de alguém em Café Exemplo, é só me chamar.')
        self.assertNotRegex(text, r'R\$|[0-9]|[~≈]|obrigad|\bpront[oa]s?\b')
        self.assertNotIn(' em ,', rei_messages.place_message(''))
        self.assertLessEqual(len(rei_messages.place_message('X' * 300)), 400)


class LiveOpeningTest(unittest.TestCase):
    def opened(self, state):
        day = rei_messages.compose_day(state, 8)
        state['messages'] = [{'id': 7, 'role': 'assistant', 'text': day['reply'], 'opening': True, 'proposal_id': None}]
        state['chat_options'] = day['options']
        state['rei'] = {'reminders': 'all', 'initiative': {'message_id': 7}}
        return day

    def test_idle_line_stays_while_the_place_is_still_idle(self):
        state = idle_state()
        day = self.opened(state)
        self.assertEqual(rei_messages.compose_opening_live(state), day['reply'])
        self.assertTrue(rei_messages.reminder_buttons_valid(state, 'all'))
        # A pessoa lança um trabalho no Café hoje: a frase e os botões saem.
        state['ledger'].append(work('novo', 'Café Exemplo', TODAY))
        live = rei_messages.compose_opening_live(state)
        self.assertNotIn('Faz 20 dias', live)
        self.assertEqual(len(live.split('\n')), 2)
        self.assertFalse(rei_messages.reminder_buttons_valid(state, 'all'))

    def test_reminders_off_removes_the_idle_line(self):
        state = idle_state()
        self.opened(state)
        state['rei']['reminders'] = 'off'
        self.assertNotIn('Faz 20 dias', rei_messages.compose_opening_live(state))
        self.assertFalse(rei_messages.reminder_buttons_valid(state, 'off'))


class ToneTest(unittest.TestCase):
    """A8 "quase lá" (catálogo da S3): entra na linha de progresso do bom dia, sem tirar os números oficiais, e só com a meta
    ainda não batida. Sem catálogo (ou com defeito), o bom dia é o de sempre."""

    def near(self, phrase='Quase lá! 🔥', near=True):
        return patch.multiple('rei_voice', pick=lambda kind, day, ctx=None, salt='': phrase if kind == 'near' else '',
                              near_goal=lambda state: near)

    def test_near_phrase_joins_the_progress_line(self):
        state = idle_state()
        progress = chat_rules._rei_progress_line(state)
        with self.near():
            day = rei_messages.compose_day(state, 8, 'off')
            self.assertEqual(day['lines'][1], progress + ' Quase lá! 🔥')
            self.assertEqual(len(day['lines']), 3)
            with_reminder = rei_messages.compose_day(state, 8)
            self.assertEqual(with_reminder['lines'][1], progress + ' Quase lá! 🔥')
            self.assertEqual(with_reminder['initiative']['reminder_kind'], 'idle_place')
        plain = rei_messages.compose_day(state, 8, 'off')
        self.assertEqual({k: plain[k] for k in ('greeting', 'reply', 'options')}, chat_rules.day_opening(state, 8))

    def test_no_phrase_when_goal_is_reached_or_catalog_fails(self):
        state = idle_state()
        state['monthly_received_cents'] = 300000
        with self.near():
            self.assertNotIn('Quase lá', rei_messages.compose_day(state, 8, 'off')['reply'])
        state = idle_state()
        with patch('rei_voice.near_goal', side_effect=RuntimeError('catálogo quebrado')):
            self.assertEqual(rei_messages.compose_day(state, 8, 'off')['reply'], chat_rules.day_opening(state, 8)['reply'])
        with self.near(near=False):
            self.assertNotIn('Quase lá', rei_messages.compose_day(state, 8, 'off')['reply'])

    def test_phrase_that_does_not_fit_is_left_out(self):
        state = idle_state()
        with self.near('Quase lá ' * 60):
            day = rei_messages.compose_day(state, 8)
            self.assertLessEqual(len(day['reply']), 400)
            self.assertEqual(day['initiative']['reminder_kind'], 'idle_place')
            self.assertEqual(day['lines'][1], chat_rules._rei_progress_line(state))

    def test_live_opening_keeps_the_phrase_while_near(self):
        state = idle_state()
        with self.near():
            day = rei_messages.compose_day(state, 8)
            state['messages'] = [{'id': 7, 'role': 'assistant', 'text': day['reply'], 'opening': True, 'proposal_id': None}]
            state['rei'] = {'reminders': 'all', 'initiative': {'message_id': 7}}
            self.assertEqual(rei_messages.compose_opening_live(state), day['reply'])
        live = rei_messages.compose_opening_live(state)
        self.assertNotIn('Quase lá', live, 'deixou de estar perto: a frase sai, os números atuais ficam')
        self.assertIn(chat_rules._rei_progress_line(state), live)

    def test_compose_day_does_not_change_the_snapshot(self):
        state = idle_state()
        before = copy.deepcopy(state)
        rei_messages.compose_day(state, 8, 'all', ['bar exemplo'])
        rei_initiatives.idle_places(state)
        self.assertEqual(state, before)


if __name__ == '__main__':
    unittest.main()
