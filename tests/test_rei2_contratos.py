"""Contratos da Rei 2 entre fatias (docs/rei2/contratos.md): os módulos novos existem, importam no Python 3.9 e 3.13 e
mantêm as assinaturas combinadas. Só a forma: o comportamento de cada função é testado pela fatia dona dela.

Também confere o corpus (tests/fixtures/rei2_corpus.json) e que ``rei_state.enrich`` só acrescenta campos ao retrato.
"""
import inspect
import json
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import rei_events
import rei_initiatives
import rei_language
import rei_messages
import rei_state

ROOT = Path(__file__).resolve().parents[1]


def params(func):
    return list(inspect.signature(func).parameters)


class SignaturesTest(unittest.TestCase):
    def test_rei_state(self):
        self.assertEqual(params(rei_state.enrich), ['state', 'db', 'now'])
        self.assertEqual(params(rei_state.compute_version), ['db', 'day'])
        self.assertEqual(params(rei_state.read_reminders), ['db'])
        self.assertEqual(rei_state.REMINDERS, ('all', 'off'))
        self.assertEqual([rei_state.normalize_reminders(v) for v in ('all', 'off', 'opening_only', None, 'x')], ['all', 'off', 'off', 'all', 'all'])
        self.assertEqual(rei_state.REMINDERS_KEY, 'rei_reminders')
        self.assertEqual((rei_state.INITIATIVE_PREFIX, rei_state.MISSED_SHOWN_PREFIX), ('rei_initiative:', 'rei_missed_shown:'))

    def test_rei_messages(self):
        # Rei 3 (docs/rei3/contratos.md, 6.7): o 4º parâmetro, com padrão, são os locais sugeridos nos últimos 7 dias (A7).
        self.assertEqual(params(rei_messages.compose_day), ['state', 'hour', 'reminders', 'recent_place_keys'])
        self.assertEqual(params(rei_messages.compose_opening_live), ['state'])
        self.assertEqual(params(rei_messages.missed_month_text), ['missed', 'owner'])

    def test_received_button_text_in_the_contract_matches_the_code(self):
        """[Já recebi] manda "... previsto para DD/MM" (não "... de DD/MM"): o contrato traz o texto que o código monta."""
        reminder = {'kind': 'receivable', 'entry_id': 1, 'source': 'Clínica Sol', 'amount_cents': 20000, 'due_on': '2026-12-27'}
        sent = rei_messages.received_value(reminder, '2026-12-29')
        self.assertEqual(sent, 'recebi R$ 200,00 de Clínica Sol previsto para 27/12')
        text = (ROOT / 'docs' / 'rei2' / 'contratos.md').read_text(encoding='utf-8')
        self.assertIn(f'[Já recebi] envia "{sent}"', text)
        self.assertIn('previsto para DD/MM', text)
        self.assertNotIn('Clínica Sol de 27/12', text)

    def test_screens_rule_in_the_contract_matches_the_code(self):
        """Segunda revisão (r2-tela-contrato-check-desatualizado): o contrato diz quando ReiScreens.check roda e quando a tela pode
        abrir, como o código (static/rei-sync.js chama check a cada estado e só passa open na virada)."""
        text = (ROOT / 'docs' / 'rei2' / 'contratos.md').read_text(encoding='utf-8')
        sync = (ROOT / 'static' / 'rei-sync.js').read_text(encoding='utf-8')
        self.assertNotIn('se `state.date` ou `state.month` mudou, `openDay()` e `ReiScreens.check(state)`', text)
        self.assertIn('a cada estado aplicado, `ReiScreens.check(state, {open})`', text)
        self.assertIn('ReiScreens.check(state, {open}) -> boolean', text)
        self.assertIn('hooks.screens(s,{open:turn})', sync)

    def test_rei_initiatives(self):
        self.assertEqual(rei_initiatives.REI2_DEPLOY_MONTH, '2027-01')
        self.assertEqual(params(rei_initiatives.agenda_needs_action), ['job', 'ledger', 'workplaces'])
        self.assertEqual(params(rei_initiatives.opening_reminder), ['state', 'reminders', 'recent_place_keys'])  # Rei 3, 6.6
        self.assertEqual(params(rei_initiatives.missed_month), ['state', 'shown_months', 'deploy_month'])

    def test_rei_language(self):
        self.assertEqual(params(rei_language.parse_extenso), ['norm'])
        self.assertEqual(params(rei_language.is_money_context), ['blank', 'amount_slot_open'])
        self.assertEqual(params(rei_language.short_answer), ['norm', 'asked', 'asked_options'])
        for name in ('step_back', 'same_place', 'verb_typo'):
            self.assertEqual(params(getattr(rei_language, name)), ['norm'], name)
        self.assertIn(rei_language.short_answer('xyz', None, [])['kind'], rei_language.SHORT_KINDS)

    def test_rei_events_keeps_the_314_interface_and_gains_the_route_hook(self):
        self.assertEqual(params(rei_events.watch), ['store', 'day'])
        self.assertEqual(params(rei_events.watch_action), ['store', 'payload', 'day'])
        self.assertEqual(params(rei_events.celebrate), ['store', 'before', 'state', 'moment', 'request'])
        self.assertEqual(params(rei_events.watch_route), ['store', 'route', 'payload', 'day'])
        self.assertEqual(params(rei_events.RouteWatch.settle), ['self', 'store', 'state', 'request', 'moment'])


class EnrichOnlyAddsTest(unittest.TestCase):
    def test_existing_fields_do_not_change(self):
        state = {'date': '2026-12-29', 'month': '2026-12', 'chat_options': [], 'messages': [], 'monthly_received_cents': 1000}
        before = json.loads(json.dumps(state))
        out = rei_state.enrich(state, None, datetime(2026, 12, 29, 9, 0, tzinfo=ZoneInfo('America/Sao_Paulo')))
        self.assertIs(out, state)
        self.assertEqual({k: out[k] for k in before}, before)
        self.assertTrue(set(out) >= {'version', 'generated_at', 'rei', 'chat_memory'})
        self.assertTrue(out['version'].startswith('v1:'))
        rei = out['rei']
        # Rei 3 (docs/rei3/contratos.md, seção 7.2): payday, overview e half_draft entram ao lado dos campos da Rei 2.
        self.assertEqual(set(rei), {'waiting', 'draft', 'initiative', 'due', 'live_message', 'as_of', 'cards', 'reminders',
                                    'next_expiry_at', 'payday', 'overview', 'half_draft'})
        self.assertEqual(set(rei['waiting']), {'count', 'items'})
        self.assertIn(rei['reminders'], rei_state.REMINDERS)


class CorpusFixtureTest(unittest.TestCase):
    def test_corpus_is_the_v2_with_53_cases_and_unique_ids(self):
        corpus = json.loads((ROOT / 'tests' / 'fixtures' / 'rei2_corpus.json').read_text(encoding='utf-8'))
        self.assertEqual(corpus['versao'], 'rei2-corpus-2')
        ids = [case['id'] for case in corpus['casos']]
        self.assertEqual(len(ids), 53)
        self.assertEqual(len(set(ids)), 53)
        for case in corpus['casos']:
            self.assertIn(case['status'], ('regressao', 'correcao', 'novo', 'regressao+novo'), case['id'])


if __name__ == '__main__':
    unittest.main()
