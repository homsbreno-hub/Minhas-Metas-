"""Rei 3 (3.16.0), fatia S5: pagamentos do dia (pedido 6, D5, D6, D7; docs/rei3/contratos.md, seções 4 e 6.6/6.7).

Só as partes puras: ``rei_initiatives.payday_items`` e ``payday_schedule``, ``rei_messages.compose_payday``,
``payday_buttons_valid`` e ``overview_receivables``. A rota, as marcas e o relógio de verdade são da S4
(``tests/test_rei3_payday_rota.py``). Dados fictícios.
"""
import copy
import json
import re
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chat_rules  # noqa: E402
import domain  # noqa: E402
import rei_initiatives  # noqa: E402
import rei_messages  # noqa: E402
from test_chat_rules import row  # noqa: E402

TODAY = '2026-12-30'
TZ = domain.TZ
NOT_YET = {'label': 'Ainda não', 'value': 'ainda não recebi'}
OPENING_OPTIONS = chat_rules.day_opening({'date': TODAY, 'owner': ''}, 9)['options']


def at(hour, minute=0, day=TODAY):
    return datetime.fromisoformat(f'{day}T{hour:02}:{minute:02}:00').replace(tzinfo=TZ)


def state_with(*rows, **extra):
    state = {'date': TODAY, 'month': TODAY[:7], 'owner': 'Pessoa fictícia', 'ledger': list(rows), 'schedule': [], 'workplaces': [],
             'messages': [], 'chat_options': []}
    state['due'] = [r for r in state['ledger'] if r['status'] in ('pending', 'scheduled') and r['due_on'] and r['due_on'] <= TODAY]
    state.update(extra)
    return state


def today_row(ident, source, cents, status='pending', created='2026-12-20T10:00:00-03:00', **kw):
    return row(ident, source, cents, status, due_on=kw.pop('due_on', TODAY), created=created, **kw)


class PaydayItemsTest(unittest.TestCase):
    def test_only_pending_due_today_without_checked_today(self):
        state = state_with(
            today_row('hoje', 'Central Freela Exemplo', 20000),
            today_row('agendado', 'Bar Exemplo', 15000, status='scheduled'),         # C1: agendado nunca entra
            today_row('ontem', 'Bar Exemplo', 15000, due_on='2026-12-29'),            # vencido é do bom dia, não do payday
            today_row('amanha', 'Bar Exemplo', 15000, due_on='2026-12-31'),
            today_row('recebido', 'Bar Exemplo', 15000, status='received', received_on=TODAY),
            today_row('cancelado', 'Bar Exemplo', 15000, status='cancelled'),
            today_row('visto', 'Clínica Sol', 30000),
        )
        next(r for r in state['ledger'] if r['id'] == 'visto')['checked_today'] = True
        self.assertEqual([r['id'] for r in rei_initiatives.payday_items(state)], ['hoje'])

    def test_scheduled_by_hour_or_rt166_never_enter(self):
        """C1: agendado por hora (valor estimado) e RT166 (sem comissão) ficam fora, mesmo com data de hoje."""
        state = state_with(today_row('hora', 'Clínica Lua', 24000, status='scheduled'),
                           today_row('rt', 'RT166', 18000, status='scheduled'))
        self.assertEqual(rei_initiatives.payday_items(state), [])
        self.assertIsNone(rei_messages.compose_payday(state, '13'))

    def test_zero_or_strange_amounts_are_ignored_and_order_is_oldest_first(self):
        state = state_with(today_row('b', 'Bar Exemplo', 15000, created='2026-12-22T10:00:00-03:00'),
                           today_row('a', 'Central Freela Exemplo', 20000, created='2026-12-21T10:00:00-03:00'),
                           {**today_row('z', 'Zero Exemplo', 0)}, {**today_row('t', 'Texto Exemplo', 0), 'amount_cents': '200'},
                           {**today_row('v', 'Verdade Exemplo', 0), 'amount_cents': True})
        self.assertEqual([r['id'] for r in rei_initiatives.payday_items(state)], ['a', 'b'])

    def test_not_yet_records_nothing_and_the_item_stays(self):
        """D6: [Ainda não] não grava nada; o item continua nos pagamentos do dia e volta no horário seguinte."""
        state = state_with(today_row('hoje', 'Central Freela Exemplo', 20000))
        before = json.loads(json.dumps(state))
        result = chat_rules.interpret(rei_messages.NOT_YET_VALUE, state)
        self.assertIsNone(result['proposal'])
        self.assertIn('nada foi lançado', result['reply'].lower())
        self.assertEqual(state, before)
        self.assertEqual([r['id'] for r in rei_initiatives.payday_items(state)], ['hoje'])
        later = rei_initiatives.payday_schedule(TODAY, at(8), at(19), ('09', '13'), True, 'all')
        self.assertEqual((later['slot'], later['due']), ('19', True))


class ScheduleTest(unittest.TestCase):
    def schedule(self, opening, now, done=(), items=True, reminders='all'):
        return rei_initiatives.payday_schedule(TODAY, opening, now, done, items, reminders)

    def test_timezone_is_the_one_of_domain(self):
        self.assertEqual(rei_initiatives.TZ.key, domain.TZ.key)
        self.assertEqual(rei_initiatives.slot_at(TODAY, '13'), at(13))

    def test_opening_before_nine(self):
        self.assertEqual(self.schedule(at(7), at(8, 59)),
                         {'slot': None, 'due': False, 'next_slot': '09', 'next_at': at(9), 'after_last': False})
        self.assertEqual(self.schedule(at(7), at(9)),
                         {'slot': '09', 'due': True, 'next_slot': '13', 'next_at': at(13), 'after_last': False})
        # Marcado o das 9h, nada até as 13h.
        self.assertFalse(self.schedule(at(7), at(9, 1), ('09',))['due'])
        self.assertEqual(self.schedule(at(7), at(13), ('09',))['slot'], '13')
        self.assertTrue(self.schedule(at(7), at(13), ('09',))['due'])

    def test_opening_at_ten_waits_for_one_pm(self):
        """D7: bom dia às 10h não traz os pagamentos às 10h01; eles vêm às 13h."""
        found = self.schedule(at(10), at(10, 1))
        self.assertEqual((found['slot'], found['due'], found['next_slot'], found['next_at']), ('09', False, '13', at(13)))
        self.assertTrue(self.schedule(at(10), at(13))['due'])

    def test_opening_between_one_and_seven_waits_for_seven(self):
        found = self.schedule(at(15), at(18, 59))
        self.assertEqual((found['slot'], found['due'], found['next_slot']), ('13', False, '19'))
        self.assertTrue(self.schedule(at(15), at(19))['due'])
        self.assertFalse(self.schedule(at(15), at(19))['after_last'])

    def test_opening_from_seven_pm_brings_the_payday_right_after(self):
        for opening in (at(19), at(19, 30), at(23, 50)):
            found = self.schedule(opening, opening)
            self.assertEqual((found['slot'], found['due'], found['after_last'], found['next_slot'], found['next_at']),
                             ('19', True, True, None, None), opening)
            self.assertFalse(self.schedule(opening, opening + timedelta(minutes=1), ('19',))['due'])
        self.assertFalse(self.schedule(at(18, 59), at(18, 59))['after_last'])

    def test_closed_app_only_the_last_slot_counts(self):
        """App fechado de manhã até a noite: ao abrir às 20h, só o das 19h; os horários perdidos não geram nada."""
        found = self.schedule(at(7), at(20))
        self.assertEqual((found['slot'], found['due']), ('19', True))
        self.assertFalse(self.schedule(at(7), at(20), ('19',))['due'])
        self.assertIsNone(self.schedule(at(7), at(20))['next_slot'])

    def test_no_items_no_reminders_or_no_opening_never_due(self):
        self.assertFalse(self.schedule(at(7), at(9), items=False)['due'])
        self.assertIsNone(self.schedule(at(7), at(8), items=False)['next_slot'])
        for setting in ('off', 'opening_only', None):
            found = self.schedule(at(7), at(9), reminders=setting)
            self.assertEqual((found['due'], found['next_slot']), (False, None), setting)
        found = self.schedule(None, at(9))
        self.assertEqual((found['slot'], found['due'], found['next_slot'], found['after_last']), ('09', False, None, False))
        self.assertEqual(self.schedule(at(7), None)['slot'], None)

    def test_accepts_iso_text_and_other_timezones(self):
        utc = (at(13) + timedelta(seconds=1)).astimezone(domain.ZoneInfo('UTC'))
        found = rei_initiatives.payday_schedule(TODAY, at(10).isoformat(), utc, [], True, 'all')
        self.assertEqual((found['slot'], found['due']), ('13', True))
        naive = rei_initiatives.payday_schedule(TODAY, '2026-12-30T10:00:00', datetime(2026, 12, 30, 13, 0), [], True, 'all')
        self.assertTrue(naive['due'])


class PendingAtTheSlotTest(unittest.TestCase):
    """D14: cada horário conta só o que já era a receber de hoje naquele horário (``pending_since`` <= horário)."""

    def test_pending_since_is_the_latest_of_creation_and_change(self):
        self.assertEqual(rei_initiatives.pending_since({'created_at': at(8).isoformat()}), at(8))
        self.assertEqual(rei_initiatives.pending_since({'created_at': at(8).isoformat(), 'changed_at': at(10).isoformat()}), at(10))
        self.assertEqual(rei_initiatives.pending_since({'created_at': at(8).isoformat(), 'changed_at': ''}), at(8))
        # Outro fuso e sem fuso (horário de São Paulo) dão o mesmo instante.
        self.assertEqual(rei_initiatives.pending_since({'created_at': '2026-12-30T13:00:00+00:00'}), at(10))
        self.assertEqual(rei_initiatives.pending_since({'created_at': '2026-12-30T10:00:00'}), at(10))
        # Sem horário ou ilegível: não dá para saber (não conta em horário nenhum; conservador).
        for row_ in ({}, {'created_at': None}, {'created_at': 'ontem'}, {'created_at': at(8).isoformat(), 'changed_at': 'x'}):
            self.assertIsNone(rei_initiatives.pending_since(row_), row_)

    def test_items_at_a_slot(self):
        early = today_row('cedo', 'Central Freela Exemplo', 20000, created=at(8).isoformat())
        ten = today_row('dez', 'Bar Exemplo', 15000, created=at(10).isoformat())
        moved = today_row('trocado', 'Clínica Sol', 30000, created=at(7).isoformat())
        moved['changed_at'] = at(13, 30).isoformat()  # data trocada para hoje às 13h30
        unknown = today_row('sem-hora', 'Clínica Sol', 10000, created='ilegível')
        state = state_with(early, ten, moved, unknown)
        ids = lambda found: [r['id'] for r in found]  # noqa: E731
        self.assertEqual(ids(rei_initiatives.payday_items(state, at=rei_initiatives.slot_at(TODAY, '09'))), ['cedo'])
        self.assertEqual(ids(rei_initiatives.payday_items(state, at=rei_initiatives.slot_at(TODAY, '13'))), ['cedo', 'dez'])
        self.assertEqual(ids(rei_initiatives.payday_items(state, at=rei_initiatives.slot_at(TODAY, '19'))), ['trocado', 'cedo', 'dez'])  # ordem do lançamento
        self.assertEqual(sorted(ids(rei_initiatives.payday_items(state))), ['cedo', 'dez', 'sem-hora', 'trocado'])  # agora: todos
        self.assertEqual(ids(rei_initiatives.payday_items(state, at=at(13).isoformat())), ['cedo', 'dez'])  # ISO também vale
        # Lançado no instante do horário (13:00:00) já conta nele.
        exact = state_with(today_row('em-ponto', 'Bar Exemplo', 15000, created=at(13).isoformat()))
        self.assertEqual(ids(rei_initiatives.payday_items(exact, at=rei_initiatives.slot_at(TODAY, '13'))), ['em-ponto'])

    def test_compose_lists_only_the_slot_items(self):
        state = state_with(today_row('cedo', 'Central Freela Exemplo', 20000, created=at(8).isoformat()),
                           today_row('dez', 'Bar Exemplo', 15000, created=at(10).isoformat()))
        nine = rei_messages.compose_payday(state, '09')
        self.assertEqual(nine['entry_ids'], ['cedo'])
        self.assertNotIn('Bar Exemplo', nine['reply'])
        self.assertEqual(rei_messages.compose_payday(state, '13')['entry_ids'], ['cedo', 'dez'])
        late = state_with(today_row('noite', 'Bar Exemplo', 15000, created=at(20).isoformat()))
        self.assertIsNone(rei_messages.compose_payday(late, '19'))  # lançado depois das 19h: nada hoje
        self.assertIsNone(rei_messages.compose_payday(state, '21'))

    def test_schedule_due_only_with_items_at_the_slot(self):
        """O lançado às 10h não deixa o horário das 9h devido às 10h; o próximo horário (13h) continua previsto."""
        found = rei_initiatives.payday_schedule(TODAY, at(8), at(10), (), True, 'all', False)
        self.assertEqual((found['slot'], found['due'], found['next_slot'], found['next_at']), ('09', False, '13', at(13)))
        self.assertTrue(rei_initiatives.payday_schedule(TODAY, at(8), at(13), (), True, 'all', True)['due'])
        after = rei_initiatives.payday_schedule(TODAY, at(8), at(20), (), True, 'all', False)
        self.assertEqual((after['slot'], after['due'], after['next_slot']), ('19', False, None))
        # D7: primeiro acesso às 19h30, só com o que já era a receber às 19h.
        self.assertTrue(rei_initiatives.payday_schedule(TODAY, at(19, 30), at(19, 30), (), True, 'all', True)['due'])
        self.assertFalse(rei_initiatives.payday_schedule(TODAY, at(19, 30), at(19, 40), (), True, 'all', False)['due'])
        # Sem o 7º parâmetro, vale o 5º (como antes da D14).
        self.assertTrue(rei_initiatives.payday_schedule(TODAY, at(8), at(9), (), True, 'all')['due'])


class ComposeTest(unittest.TestCase):
    def test_one_item(self):
        state = state_with(today_row('a', 'Central Freela Exemplo', 20000))
        made = rei_messages.compose_payday(state, '09')
        self.assertEqual(made['reply'], 'Hoje tem R$ 200,00 de Central Freela Exemplo para receber. Já caiu?')
        self.assertEqual(made['options'], [{'label': 'Já recebi', 'value': 'recebi R$ 200,00 de Central Freela Exemplo previsto para 30/12'},
                                           NOT_YET])
        self.assertEqual(made['entry_ids'], ['a'])

    def test_two_items(self):
        state = state_with(today_row('a', 'Central Freela Exemplo', 20000, created='2026-12-21T10:00:00-03:00'),
                           today_row('b', 'Bar Exemplo', 15000, created='2026-12-22T10:00:00-03:00'))
        made = rei_messages.compose_payday(state, '13')
        self.assertEqual(made['reply'], 'Hoje tem 2 pagamentos para receber: R$ 200,00 de Central Freela Exemplo e R$ 150,00 de '
                                        'Bar Exemplo. Já caíram?')
        self.assertEqual([o['label'] for o in made['options']], ['Recebi R$ 200,00 · Central Freela Exemp…', 'Recebi R$ 150,00 · Bar Exemplo', 'Ainda não'])
        self.assertTrue(all(len(o['label']) <= 40 for o in made['options']))
        self.assertEqual(made['options'][1]['value'], 'recebi R$ 150,00 de Bar Exemplo previsto para 30/12')
        self.assertEqual(made['entry_ids'], ['a', 'b'])

    def test_same_company_same_value_are_grouped_with_a_panel_link(self):
        """C2: dois pagamentos iguais viram uma linha e o botão [Ver na lista], nunca dois botões iguais."""
        state = state_with(today_row('a', 'Clínica Sol', 20000, created='2026-12-21'), today_row('b', 'clinica  sol', 20000, created='2026-12-22'))
        made = rei_messages.compose_payday(state, '13')
        self.assertEqual(made['reply'], 'Hoje tem 2 pagamentos para receber: 2 × R$ 200,00 de Clínica Sol. Já caíram?')
        self.assertEqual(made['options'], [{'label': 'Ver na lista', 'value': '#esperando-voce'}, NOT_YET])
        self.assertEqual(made['entry_ids'], ['a', 'b'])
        # Com outro item, ele ganha o botão dele e o grupo continua com o link.
        state['ledger'].append(today_row('c', 'Bar Exemplo', 15000, created='2026-12-23'))
        made = rei_messages.compose_payday(state, '13')
        self.assertIn('2 × R$ 200,00 de Clínica Sol e R$ 150,00 de Bar Exemplo', made['reply'])
        self.assertEqual([o['label'] for o in made['options']], ['Recebi R$ 150,00 · Bar Exemplo', 'Ver na lista', 'Ainda não'])

    def test_never_two_equal_buttons(self):
        long_a, long_b = 'Clínica de Atendimento Integrado Exemplo Norte', 'Clínica de Atendimento Integrado Exemplo Sul'
        state = state_with(today_row('a', long_a, 20000, created='2026-12-21'), today_row('b', long_b, 20000, created='2026-12-22'))
        made = rei_messages.compose_payday(state, '13')
        labels, values = [o['label'] for o in made['options']], [o['value'] for o in made['options']]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertEqual(len(values), len(set(values)))
        self.assertIn('Ver na lista', labels, 'o rótulo cortado repetido vai para a lista, sem botão igual')

    def test_many_items_use_the_short_form(self):
        rows = [today_row(f'x{i}', f'Local Exemplo {i}', 10000 + i * 1000, created=f'2026-12-1{i}') for i in range(8)]
        made = rei_messages.compose_payday(state_with(*rows), '19')
        total = sum(r['amount_cents'] for r in rows)
        self.assertEqual(made['reply'], f'Hoje tem 8 pagamentos para receber, {chat_rules._brl(total)} no total. Já caíram?')
        self.assertEqual([o['label'] for o in made['options']],
                         ['Recebi R$ 100,00 · Local Exemplo 0', 'Recebi R$ 110,00 · Local Exemplo 1', 'Recebi R$ 120,00 · Local Exemplo 2',
                          'Ver todos', 'Ainda não'])
        self.assertEqual(made['options'][3]['value'], rei_messages.PANEL_LINK)
        self.assertEqual(len(made['entry_ids']), 8)

    def test_more_than_400_characters_use_the_short_form(self):
        names = ['Clínica de Atendimento Integrado Exemplo Bairro ' + c for c in 'ABCDEF']
        rows = [today_row(f'x{i}', name, 10000 + i, created=f'2026-12-1{i}') for i, name in enumerate(names)]
        made = rei_messages.compose_payday(state_with(*rows), '19')
        self.assertIn('6 pagamentos para receber, ', made['reply'])
        self.assertLessEqual(len(made['reply']), 400)
        self.assertLessEqual(len(made['options']), 8)

    def test_carry_keeps_the_opening_buttons_without_repeating(self):
        """C4 e D7: a mensagem dos pagamentos leva os botões do bom dia; o [Já recebi] do vencido ganha nome e data; o [Ainda
        não] é um botão só."""
        overdue = {'kind': 'receivable', 'source': 'Hospital Exemplo', 'amount_cents': 30000, 'due_on': '2026-12-20'}
        carry = [{'label': 'Já recebi', 'value': rei_messages.received_value(overdue, TODAY)}, NOT_YET]
        state = state_with(today_row('a', 'Central Freela Exemplo', 20000, created='2026-12-21'),
                           today_row('b', 'Bar Exemplo', 15000, created='2026-12-22'))
        made = rei_messages.compose_payday(state, '19', carry)
        self.assertEqual([o['label'] for o in made['options']],
                         ['Recebi R$ 200,00 · Central Freela Exemp…', 'Recebi R$ 150,00 · Bar Exemplo',
                          'Já recebi · Hospital Exemplo (20/12)', 'Ainda não'])
        self.assertEqual(made['options'][2]['value'], 'recebi R$ 300,00 de Hospital Exemplo previsto para 20/12')
        # 1 item: o [Já recebi] de hoje e o do vencido continuam diferentes.
        single = rei_messages.compose_payday(state_with(today_row('a', 'Central Freela Exemplo', 20000)), '19', carry)
        self.assertEqual([o['label'] for o in single['options']], ['Já recebi', 'Já recebi · Hospital Exemplo (20/12)', 'Ainda não'])

    def test_carry_generic_buttons_come_last_and_leave_first_when_over_eight(self):
        rows = [today_row(f'x{i}', f'Local Exemplo {i}', 10000 + i * 1000, created=f'2026-12-1{i}') for i in range(5)]
        made = rei_messages.compose_payday(state_with(*rows), '19', OPENING_OPTIONS)
        labels = [o['label'] for o in made['options']]
        self.assertLessEqual(len(labels), 8)
        self.assertEqual(labels[-3:], ['Fazer um registro', 'Só vim conferir', 'Quanto falta?'])
        self.assertIn('5 pagamentos para receber, ', made['reply'], '5 recebimentos + [Ainda não] + 3 genéricos passam de 8')
        overdue = {'kind': 'receivable', 'source': 'Hospital Exemplo', 'amount_cents': 30000, 'due_on': '2026-12-20'}
        carry = [{'label': 'Já recebi', 'value': rei_messages.received_value(overdue, TODAY)}, NOT_YET] + OPENING_OPTIONS
        made = rei_messages.compose_payday(state_with(*rows), '19', carry)
        labels = [o['label'] for o in made['options']]
        self.assertEqual(len(labels), 8)
        self.assertEqual(labels[-4:], ['Ver todos', 'Ainda não', 'Fazer um registro', 'Só vim conferir'], 'saem os genéricos a partir do último')
        self.assertEqual(labels[3], 'Já recebi · Hospital Exemplo (20/12)')
        self.assertEqual(sum(1 for label in labels if label == 'Ainda não'), 1)

    def test_buttons_open_the_receipt_card_for_the_right_line(self):
        """Cada botão abre o cartão de recebimento (com a data de hoje) do lançamento certo; nada é gravado sem Confirmar."""
        state = state_with(today_row('a', 'Central Freela Exemplo', 20000, created='2026-12-21'),
                           today_row('b', 'Bar Exemplo', 15000, created='2026-12-22'))
        state['workplaces'] = [{'id': 'bar', 'name': 'Bar Exemplo', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None},
                               {'id': 'central', 'name': 'Central Freela Exemplo', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None}]
        made = rei_messages.compose_payday(state, '13')
        for option, ident in zip(made['options'][:2], ('a', 'b')):
            result = chat_rules.interpret(option['value'], state)
            self.assertIsNotNone(result['proposal'], result['reply'])
            self.assertEqual((result['proposal']['kind'], result['proposal']['entry_id'], result['proposal']['date']), ('receive', ident, TODAY))

    def test_texts_are_neutral_and_short(self):
        state = state_with(today_row('a', 'Central Freela Exemplo', 20000))
        for slot in rei_initiatives.PAYDAY_SLOTS:
            made = rei_messages.compose_payday(state, slot)
            self.assertNotRegex(made['reply'], r'[~≈]|obrigad|\bpront[oa]s?\b')
            self.assertLessEqual(len(made['reply']), 400)
            self.assertTrue(all(len(o['label']) <= 40 and len(o['value']) <= 200 for o in made['options']))
        self.assertEqual(domain.Store._clean_options(made['options']), made['options'], 'o servidor grava os botões como vieram')

    def test_compose_does_not_change_the_snapshot(self):
        state = state_with(today_row('a', 'Central Freela Exemplo', 20000), today_row('b', 'Central Freela Exemplo', 20000))
        before = copy.deepcopy(state)
        rei_messages.compose_payday(state, '13', OPENING_OPTIONS)
        rei_messages.payday_buttons_valid(state, 'all')
        rei_messages.overview_receivables(state, '2026-12')
        self.assertEqual(state, before)


class ButtonsValidTest(unittest.TestCase):
    def payday_state(self, *rows, carry=None):
        state = state_with(*rows)
        made = rei_messages.compose_payday(state, '13', carry)
        state['messages'] = [{'id': 9, 'role': 'assistant', 'text': made['reply'], 'request_key': f'payday:{TODAY}:13'}]
        state['chat_options'] = made['options']
        return state

    def test_received_item_loses_its_button(self):
        state = self.payday_state(today_row('a', 'Central Freela Exemplo', 20000, created='2026-12-21'),
                                  today_row('b', 'Bar Exemplo', 15000, created='2026-12-22'))
        self.assertEqual(rei_messages.payday_buttons_valid(state, 'all'), state['chat_options'])
        state['ledger'][0].update(status='received', received_on=TODAY)
        self.assertEqual([o['label'] for o in rei_messages.payday_buttons_valid(state, 'all')], ['Recebi R$ 150,00 · Bar Exemplo', 'Ainda não'])
        state['ledger'][1].update(status='received', received_on=TODAY)
        self.assertEqual(rei_messages.payday_buttons_valid(state, 'all'), [], 'sem item, sai até o [Ainda não]')

    def test_checked_today_or_reminders_off_remove_buttons(self):
        state = self.payday_state(today_row('a', 'Central Freela Exemplo', 20000))
        self.assertEqual(rei_messages.payday_buttons_valid(state, 'off'), [])
        state['ledger'][0]['checked_today'] = True
        self.assertEqual(rei_messages.payday_buttons_valid(state, 'all'), [])

    def test_carried_overdue_button_follows_the_overdue(self):
        overdue = row('v', 'Hospital Exemplo', 30000, 'pending', due_on='2026-12-20')
        reminder = rei_initiatives.opening_reminder(state_with(overdue))
        carry = [{'label': 'Já recebi', 'value': rei_messages.received_value(reminder, TODAY)}, NOT_YET] + OPENING_OPTIONS
        state = self.payday_state(overdue, today_row('a', 'Central Freela Exemplo', 20000), carry=carry)
        self.assertEqual(len(rei_messages.payday_buttons_valid(state, 'all')), 6)
        overdue.update(status='received', received_on=TODAY)
        state['due'] = [r for r in state['due'] if r['id'] != 'v']
        labels = [o['label'] for o in rei_messages.payday_buttons_valid(state, 'all')]
        self.assertEqual(labels, ['Já recebi', 'Ainda não', 'Fazer um registro', 'Só vim conferir', 'Quanto falta?'])

    def test_other_messages_keep_their_buttons(self):
        state = state_with(today_row('a', 'Central Freela Exemplo', 20000))
        state['messages'] = [{'id': 3, 'role': 'assistant', 'text': 'Bom dia!', 'request_key': 'day-open:' + TODAY}]
        state['chat_options'] = OPENING_OPTIONS
        self.assertEqual(rei_messages.payday_buttons_valid(state, 'off'), OPENING_OPTIONS)
        self.assertTrue(rei_messages.is_payday_message({'role': 'assistant', 'request_key': 'payday:2026-12-30:09'}))
        self.assertFalse(rei_messages.is_payday_message({'role': 'user', 'request_key': 'payday:2026-12-30:09'}))
        self.assertFalse(rei_messages.is_payday_message({'role': 'assistant', 'request_key': None}))


class OverviewReceivablesTest(unittest.TestCase):
    def test_up_to_five_pending_of_the_month_that_count_in_the_goal(self):
        rows = [row(f'p{i}', f'Local Exemplo {i}', 10000 + i, 'pending', due_on=f'2027-01-{10 - i:02}') for i in range(6)]
        rows += [row('agendado', 'Bar Exemplo', 5000, 'scheduled', due_on='2027-01-02'),
                 row('salario', 'Empresa Beta', 250000, 'pending', 'salary', due_on='2027-01-05'),
                 row('projeto', 'Agencia Sigma', 120000, 'pending', 'project', due_on='2027-01-06'),
                 row('dezembro', 'Bar Exemplo', 5000, 'pending', due_on='2026-12-31')]
        state = state_with(*rows)
        lines = rei_messages.overview_receivables(state, '2027-01')
        self.assertEqual([line['entry_id'] for line in lines], ['p5', 'p4', 'projeto', 'p3', 'p2'])
        self.assertEqual(lines[0], {'entry_id': 'p5', 'label': 'R$ 100,05 de Local Exemplo 5 · 05/01/2027',
                                    'value': 'recebi R$ 100,05 de Local Exemplo 5 previsto para 05/01/2027',
                                    'aria': 'Abrir o recebimento de R$ 100,05 de Local Exemplo 5, previsto para 05/01/2027'})
        # Dezembro de 2026: projeto ainda não conta na meta do mês (#91).
        state['ledger'].append(row('projeto-dez', 'Agencia Sigma', 120000, 'pending', 'project', due_on='2026-12-31'))
        self.assertEqual([line['entry_id'] for line in rei_messages.overview_receivables(state, '2026-12')], ['dezembro'])
        self.assertEqual(rei_messages.overview_receivables(state, ''), [])

    def test_the_button_opens_the_receipt_card(self):
        state = state_with(row('p', 'Central Freela Exemplo', 20000, 'pending', due_on='2027-01-05'))
        state['workplaces'] = [{'id': 'central', 'name': 'Central Freela Exemplo', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None}]
        value = rei_messages.overview_receivables(state, '2027-01')[0]['value']
        result = chat_rules.interpret(value, state)
        self.assertIsNotNone(result['proposal'], result['reply'])
        self.assertEqual((result['proposal']['kind'], result['proposal']['entry_id'], result['proposal']['date']), ('receive', 'p', TODAY))


class SourceTextTest(unittest.TestCase):
    def test_no_approximation_signs_and_no_edit_instruction(self):
        for name in ('rei_initiatives.py', 'rei_messages.py', 'rei_events.py'):
            text = (Path(__file__).resolve().parents[1] / name).read_text(encoding='utf-8')
            self.assertNotRegex(text, '[~≈]', name)
            self.assertNotIn('toque em Editar', text, name)
            self.assertNotIn('“Editar”', text, name)


if __name__ == '__main__':
    unittest.main()
