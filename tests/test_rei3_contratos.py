"""Contratos da Rei 3 entre fatias (docs/rei3/contratos.md): os módulos novos existem, importam no Python 3.9 e 3.13 e
mantêm as assinaturas combinadas. Só a forma: o comportamento de cada função é testado pela fatia dona dela.

Também confere as chaves autorizadas pela D1 (iguais no código e nos dois contratos) e que ``action_events.entity`` não tem
CHECK (as entidades novas ``workplace_new`` e ``salary_new`` cabem sem migração).
"""
import inspect
import re
import unittest
from pathlib import Path

import chat_rules
import rei_cadastro
import rei_events
import rei_habits
import rei_initiatives
import rei_messages
import rei_names
import rei_state
import rei_voice

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / 'docs' / 'rei3' / 'contratos.md'
REI2_CONTRACT = ROOT / 'docs' / 'rei2' / 'contratos.md'


def params(func):
    return list(inspect.signature(func).parameters)


class NewModulesTest(unittest.TestCase):
    def test_rei_names(self):
        self.assertEqual(params(rei_names.sources_from_state), ['state'])
        self.assertEqual(params(rei_names.resolve), ['term', 'sources', 'aliases'])
        self.assertEqual(params(rei_names.alias_ok), ['term'])
        self.assertIsInstance(rei_names.RESERVED, frozenset)
        found = rei_names.resolve('central', [], [])
        self.assertEqual(set(found), {'kind', 'match', 'candidates'})
        self.assertIn(found['kind'], ('exact', 'alias', 'prefix', 'approx', 'ambiguous', 'none'))

    def test_rei_cadastro(self):
        self.assertEqual(params(rei_cadastro.check_name), ['name', 'category', 'state'])
        self.assertEqual(params(rei_cadastro.check_rate), ['mode', 'text'])
        self.assertEqual(params(rei_cadastro.check_term), ['days'])
        self.assertEqual(params(rei_cadastro.check_salary), ['amount_text', 'pay_day'])
        self.assertEqual(params(rei_cadastro.summary), ['payload'])
        self.assertEqual((rei_cadastro.NAME_LIMIT, rei_cadastro.TERM_MAX_DAYS), (100, 365))
        self.assertEqual(set(rei_cadastro.check_name('Bar Exemplo', 'freelance', {})), {'ok', 'reason', 'message', 'match'})
        self.assertEqual(set(rei_cadastro.check_term(15)), {'ok', 'days', 'message'})

    def test_rei_habits(self):
        self.assertEqual(params(rei_habits.compute), ['state', 'source'])
        self.assertEqual(params(rei_habits.ticket), ['state'])
        self.assertEqual(params(rei_habits.like_entries), ['state', 'day', 'source_key'])
        self.assertEqual(params(rei_habits.last_weekday), ['today', 'weekday'])
        self.assertEqual(rei_habits.MIN_AMOUNT_SAMPLES, 2)
        self.assertEqual(set(rei_habits.compute({}, 'Bar Exemplo')), {'amount_cents', 'amount_samples', 'term_days', 'term_from'})
        # "sexta passada": a sexta estritamente antes de hoje (numa sexta, a da semana anterior).
        self.assertEqual(rei_habits.last_weekday('2026-12-30', 4), '2026-12-25')
        self.assertEqual(rei_habits.last_weekday('2027-01-01', 4), '2026-12-25')
        self.assertEqual(rei_habits.last_weekday('2027-01-02', 4), '2027-01-01')

    def test_rei_voice(self):
        self.assertEqual(params(rei_voice.pick), ['kind', 'day', 'ctx', 'salt'])
        self.assertEqual(params(rei_voice.near_goal), ['state'])
        self.assertEqual(rei_voice.KINDS, ('greeting', 'progress', 'near', 'done', 'nudge', 'record', 'first_place', 'comeback', 'who'))
        self.assertIsInstance(rei_voice.pick('progress', '2026-12-30'), str)


class ExtendedModulesTest(unittest.TestCase):
    def test_chat_rules(self):
        self.assertEqual(params(chat_rules.interpret), ['text', 'state', 'draft'])
        self.assertEqual(params(chat_rules.asks_progress), ['text'])
        for name in ('draft_summary', 'half_draft_text', 'resume_draft'):
            self.assertEqual(params(getattr(chat_rules, name)), ['draft', 'state'], name)
        self.assertEqual((chat_rules.OTHER_COMPANY, chat_rules.OTHER_PLACE, chat_rules.OTHER_CLIENT, chat_rules.OTHER_VALUE),
                         ('Outra empresa', 'Outro local', 'Outro cliente', 'outra'))
        self.assertEqual((chat_rules.RESUME_VALUE, chat_rules.DROP_HALF_VALUE), ('terminar o lançamento', 'descartar o lançamento'))
        self.assertIsInstance(chat_rules.asks_progress('quanto falta?'), bool)
        self.assertFalse(chat_rules.asks_progress('lança 200 da central hoje'))
        self.assertEqual(chat_rules.MAX_OPTIONS, 8)

    def test_rei_initiatives(self):
        self.assertEqual(rei_initiatives.PAYDAY_SLOTS, ('09', '13', '19'))
        self.assertEqual(rei_initiatives.IDLE_PLACE_FROM, '2027-01-08')
        self.assertEqual(params(rei_initiatives.payday_items), ['state', 'at'])  # D14: 'at' (só o que já era a receber no horário)
        self.assertEqual(params(rei_initiatives.payday_schedule), ['day', 'opening_at', 'now', 'done_slots', 'has_items', 'reminders',
                                                                         'slot_has_items'])  # D14
        self.assertEqual(params(rei_initiatives.idle_place), ['state', 'recent_place_keys'])
        self.assertEqual(set(rei_initiatives.payday_schedule('2026-12-30', None, None, (), False, 'all')),
                         {'slot', 'due', 'next_slot', 'next_at', 'after_last'})
        # A lista de lembretes do estado e a das iniciativas são a mesma (a S4 e a S5 acrescentam 'idle_place' juntas).
        self.assertEqual(rei_state.REMINDER_KINDS, rei_initiatives.REMINDER_KINDS)
        self.assertEqual(rei_initiatives.REMINDER_KINDS[:2], ('receivable', 'missing_shift'))

    def test_rei_messages(self):
        self.assertEqual(params(rei_messages.compose_payday), ['state', 'slot', 'carry'])
        self.assertEqual(params(rei_messages.payday_buttons_valid), ['state', 'reminders'])
        self.assertEqual(params(rei_messages.place_message), ['place'])
        self.assertEqual(params(rei_messages.overview_receivables), ['state', 'month'])
        self.assertEqual(rei_messages.PANEL_LINK, '#esperando-voce')
        self.assertLessEqual(len(rei_messages.PANEL_LINK), 40)
        self.assertEqual(rei_messages.NOT_YET_VALUE, 'ainda não recebi')
        self.assertEqual(params(rei_messages.compose_day)[:3], ['state', 'hour', 'reminders'])

    def test_rei_events(self):
        self.assertEqual(params(rei_events.extras), ['store', 'before', 'state', 'request', 'moment'])
        self.assertIn('extra', {f for f in rei_events.RouteWatch.__dataclass_fields__})
        self.assertIsNone(rei_events.RouteWatch(route='/api/apply').extra)
        # A interface da 3.14.0 e da Rei 2 continua.
        self.assertEqual(params(rei_events.celebrate), ['store', 'before', 'state', 'moment', 'request'])
        self.assertEqual(params(rei_events.watch_route), ['store', 'route', 'payload', 'day'])

    def test_rei_state(self):
        self.assertEqual(params(rei_state.enrich), ['state', 'db', 'now'])
        self.assertEqual(rei_state.VALUE_KINDS,
                         ('payment', 'pending', 'scheduled', 'receive', 'cancel_entry', 'tickets', 'ticket_delete', 'close'))


class KeysTest(unittest.TestCase):
    PREFIXES = {'PAYDAY_PREFIX': 'rei_payday:base:', 'ALIAS_PREFIX': 'rei_alias:base:', 'SALARY_PREFIX': 'salary_source:base:',
                'RECORD_PREFIX': 'rei_record:base:', 'CREATED_CARD_PREFIX': 'created_workplace_card:base:',
                'PLACE_OFF_PREFIX': 'rei_place_off:base:'}  # D13

    def test_d1_prefixes_in_code(self):
        for name, value in self.PREFIXES.items():
            self.assertEqual(getattr(rei_state, name), value, name)

    def test_d1_keys_in_both_contracts(self):
        rei3 = CONTRACT.read_text(encoding='utf-8')
        rei2 = REI2_CONTRACT.read_text(encoding='utf-8')
        for value in self.PREFIXES.values():
            self.assertIn('`' + value, rei3, value)
            self.assertIn('`' + value, rei2, value)
        self.assertIn('Acréscimos autorizados na Rei 3', rei2)
        # A §5.1 da Rei 2 não diz mais que o ReiSync está fora do index.html.
        self.assertNotIn('ainda fora do `index.html`', rei2)
        self.assertIn('rei-sync.js', (ROOT / 'static' / 'index.html').read_text(encoding='utf-8'))

    def test_action_events_entity_has_no_check(self):
        """C5 da crítica: as entidades novas do Desfazer do cadastro dependem de a coluna não ter CHECK."""
        ddl = re.search(r'CREATE TABLE IF NOT EXISTS action_events\(([^;]*?)\);', (ROOT / 'operations.py').read_text(encoding='utf-8'))
        self.assertIsNotNone(ddl)
        columns = ddl.group(1)
        self.assertIn('entity TEXT NOT NULL', columns)
        self.assertNotIn('CHECK', columns)


class ContractTextTest(unittest.TestCase):
    def setUp(self):
        self.text = CONTRACT.read_text(encoding='utf-8')

    def test_owner_decisions_and_payday_rule(self):
        for decision in ('**D%d**' % n for n in range(1, 13)):
            self.assertIn(decision, self.text)
        self.assertIn('a partir das 19h', self.text)
        self.assertIn('`hora(S) > opening_at`', self.text)
        self.assertIn('NÃO entram no bom dia (D7)', self.text)

    def test_every_slice_owns_its_files(self):
        for slice_name, files in {
            'S1': ('`chat_rules.py`', '`rei_language.py`'),
            'S2': ('`rei_names.py`', '`rei_cadastro.py`'),
            'S3': ('`rei_habits.py`', '`rei_voice.py`'),
            'S4': ('`domain.py`', '`server.py`', '`rei_state.py`', '`operations.py`'),
            'S5': ('`rei_initiatives.py`', '`rei_messages.py`', '`rei_events.py`'),
            'S6': ('`static/assistant.js`', '`static/app.js`', '`static/rei-sync.js`', '`static/index.html`', '`static/style.css`',
                   '`static/presentation.js`', '`static/emotion.js`', '`tests/browser/fixture.cjs`'),
            'S7': ('`static/rei-screens.js`', '`static/rei-screens.css`', '`static/experience.js`'),
        }.items():
            row = next(line for line in self.text.splitlines() if line.startswith('| ' + slice_name + ' '))
            for name in files:
                self.assertIn(name, row, (slice_name, name))

    def test_no_approximation_signs(self):
        self.assertNotIn('~', self.text)
        self.assertNotIn('≈', self.text)


if __name__ == '__main__':
    unittest.main()
