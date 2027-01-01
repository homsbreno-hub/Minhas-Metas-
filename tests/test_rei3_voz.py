"""Rei 3 (3.16.0), fatia S3: catálogo de frases do Rei (A9/B4), emoji com moderação e "quase lá" (A8). Contrato em
docs/rei3/contratos.md, seção 6.5.

Dados fictícios. ``rei_voice`` é puro: o dia vem do retrato, nunca do relógio.
"""
import json
import re
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rei_voice  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile(r'obrigad|bem-vind|\bpront[oa]s?\b|cansad|vermelh|sozinh|animad|ocupad|[~≈]', re.I)
GENDER_MARK = re.compile(r'\w\((?:a|o|as|os)\)|\w[oa]/[oa]s?\b|\w@\b|\w(?:o|a)\(s\)', re.I)
LONG_NAME = 'N' * 48
CTX = {'nome': 'Pessoa Fictícia', 'mes': 'dezembro', 'percent': '78%', 'falta': 'R$ 660,00', 'valor': 'R$ 4.200,00', 'local': 'Pousada Exemplo'}
HUGE = {'nome': LONG_NAME, 'mes': 'fevereiro', 'percent': '99%', 'falta': 'R$ 999.999.999,99', 'valor': 'R$ 999.999.999,99',
        'local': LONG_NAME, 'emoji': True}


def days(start, count):
    first = date.fromisoformat(start)
    return [(first + timedelta(days=n)).isoformat() for n in range(count)]


def every_text(ctx):
    for kind in rei_voice.KINDS:
        for index in range(len(rei_voice.CATALOG[kind])):
            yield kind, rei_voice._render(rei_voice.CATALOG[kind][index], ctx)


class CatalogTest(unittest.TestCase):
    def test_kinds_and_emoji_kinds(self):
        self.assertEqual(tuple(rei_voice.CATALOG), rei_voice.KINDS)
        self.assertEqual(tuple(rei_voice.REQUIRED), rei_voice.KINDS)
        self.assertLessEqual(set(rei_voice.EMOJI), {'progress', 'near', 'done', 'record', 'comeback'})
        for kind, emoji in rei_voice.EMOJI.items():
            self.assertEqual(rei_voice.emoji_count(emoji), 1, kind)

    def test_every_kind_has_at_least_seven_phrases_without_repetition(self):
        for kind, phrases in rei_voice.CATALOG.items():
            self.assertGreaterEqual(len(phrases), rei_voice.NO_REPEAT_DAYS, kind)
            self.assertEqual(len(set(phrases)), len(phrases), kind)

    def test_phrases_use_only_the_declared_fields(self):
        allowed = {'nome', 'Mes'}
        for kind, phrases in rei_voice.CATALOG.items():
            for phrase in phrases:
                fields = {m.group(2) for m in rei_voice._FIELD.finditer(phrase)}
                self.assertLessEqual(fields - allowed - set(rei_voice.REQUIRED[kind]), set(), phrase)
                for key in rei_voice.REQUIRED[kind]:  # cada frase usa tudo o que o tipo exige
                    self.assertTrue(key in fields or (key == 'mes' and 'Mes' in fields), phrase)
                self.assertNotRegex(phrase, r'\{(?!,?\w+\})|(?<!\w)\}', phrase)

    def test_neutral_and_without_approximation_signs(self):
        for ctx in (CTX, HUGE, {}):
            for kind, text in every_text(ctx):
                if text is None:
                    continue
                self.assertNotRegex(text, FORBIDDEN, text)
                self.assertNotRegex(text, GENDER_MARK, text)

    def test_length_with_name_of_48(self):
        for kind in rei_voice.KINDS:
            for day in days('2026-12-24', 10):
                text = rei_voice.pick(kind, day, HUGE)
                self.assertTrue(text, kind)
                self.assertLessEqual(len(text), rei_voice.LIMIT, text)
                self.assertNotIn('…' * 2, text)

    def test_who_says_rules_and_confirm(self):
        for phrase in rei_voice.CATALOG['who']:
            self.assertIn('sem IA', phrase)
            self.assertRegex(phrase, r'[Cc]onfirm')
            self.assertTrue(phrase.startswith(('Sou o Rei', 'Eu sou o Rei', 'Aqui é o Rei')), phrase)

    def test_comeback_does_not_talk_about_the_time_away(self):
        for phrase in rei_voice.CATALOG['comeback']:
            self.assertNotRegex(phrase.casefold(), r'parad|sumi|tempo|volt|de novo|dias|semanas|saudade')


class PickTest(unittest.TestCase):
    def test_same_day_same_text(self):
        for kind in rei_voice.KINDS:
            self.assertEqual(rei_voice.pick(kind, '2026-12-30', CTX), rei_voice.pick(kind, '2026-12-30', dict(CTX)))

    def test_no_repeat_in_seven_days(self):
        """Sorteio pelo relógio (mutação): o texto depende só do dia do retrato, e 7 dias seguidos não repetem."""
        for kind in rei_voice.KINDS:
            for salt in ('', 'oi', 'bom-dia', 'x' * 30):
                for start in ('2026-12-26', '2027-02-25', '2028-02-27'):
                    texts = [rei_voice.pick(kind, day, CTX, salt) for day in days(start, rei_voice.NO_REPEAT_DAYS)]
                    self.assertEqual(len(set(texts)), rei_voice.NO_REPEAT_DAYS, (kind, salt, start))

    def test_text_does_not_depend_on_the_clock(self):
        class Frozen(date):
            @classmethod
            def today(cls):
                return cls(2030, 5, 5)

        before = [rei_voice.pick(kind, '2026-12-30', CTX) for kind in rei_voice.KINDS]
        with patch.object(rei_voice, 'date', Frozen):
            after = [rei_voice.pick(kind, '2026-12-30', CTX) for kind in rei_voice.KINDS]
        self.assertEqual(before, after)

    def test_salt_changes_the_rotation_but_stays_stable(self):
        a = [rei_voice.pick('progress', d, CTX, 'a') for d in days('2026-12-20', 14)]
        self.assertEqual(a, [rei_voice.pick('progress', d, CTX, 'a') for d in days('2026-12-20', 14)])
        offsets = {rei_voice.index_for('progress', '2026-12-30', salt) for salt in ('a', 'b', 'c', 'd', 'e', 'f')}
        self.assertGreater(len(offsets), 1)

    def test_known_texts(self):
        rendered = {rei_voice._render(t, CTX) for t in rei_voice.CATALOG['progress']}
        self.assertIn('Dezembro está em 78%: faltam R$ 660,00. Bora fechar?', rendered)
        self.assertIn(rei_voice.pick('progress', '2026-12-30', CTX), rendered)

    def test_optional_name(self):
        for phrase in rei_voice.CATALOG['greeting']:
            text = rei_voice._render(phrase, {})
            self.assertNotIn(' ,', text)
            self.assertNotIn(',!', text)
            self.assertTrue(text.startswith(('Oi!', 'Olá!')), text)
        self.assertIn('Pessoa Fictícia', rei_voice.pick('greeting', '2026-12-30', {'nome': '  Pessoa   Fictícia '}))

    def test_missing_field_unknown_kind_and_bad_day(self):
        self.assertEqual(rei_voice.pick('progress', '2026-12-30'), '')
        self.assertEqual(rei_voice.pick('progress', '2026-12-30', {'mes': 'dezembro', 'percent': '78%'}), '')
        self.assertEqual(rei_voice.pick('record', '2026-12-30', {'valor': '   '}), '')
        self.assertEqual(rei_voice.pick('outra-coisa', '2026-12-30', CTX), '')
        self.assertEqual(rei_voice.pick('greeting', 'ontem', CTX), '')
        self.assertEqual(rei_voice.pick('greeting', None, CTX), '')
        self.assertTrue(rei_voice.pick('nudge', '2026-12-30'))
        self.assertTrue(rei_voice.pick('who', '2026-12-30', 'não é dict'))

    def test_long_values_are_cut(self):
        text = rei_voice.pick('first_place', '2026-12-30', {'local': 'L' * 90})
        self.assertIn('L' * 47 + '…', text)
        self.assertNotIn('L' * 48, text)


class EmojiTest(unittest.TestCase):
    def test_no_emoji_unless_asked(self):
        for kind in rei_voice.KINDS:
            for day in days('2026-12-24', 7):
                self.assertEqual(rei_voice.emoji_count(rei_voice.pick(kind, day, CTX)), 0, kind)

    def test_at_most_one_emoji_and_only_in_allowed_kinds(self):
        ctx = dict(CTX, emoji=True)
        for kind in rei_voice.KINDS:
            for day in days('2026-12-24', 8):
                count = rei_voice.emoji_count(rei_voice.pick(kind, day, ctx))
                self.assertEqual(count, 1 if kind in rei_voice.EMOJI else 0, kind)

    def test_phrases_have_no_emoji_of_their_own(self):
        for kind, phrases in rei_voice.CATALOG.items():
            for phrase in phrases:
                self.assertEqual(rei_voice.emoji_count(phrase), 0, phrase)

    def test_cap_and_strip(self):
        ctx = dict(CTX, emoji=True)
        joined = rei_voice.pick('progress', '2026-12-30', ctx) + ' ' + rei_voice.pick('near', '2026-12-30', ctx)
        self.assertEqual(rei_voice.emoji_count(joined), 2)
        capped = rei_voice.cap_emoji(joined)
        self.assertEqual(rei_voice.emoji_count(capped), 1)
        self.assertTrue(capped.endswith('.') or capped.endswith('!') or capped.endswith('?'), capped)
        card = rei_voice.strip_emoji(joined)
        self.assertEqual(rei_voice.emoji_count(card), 0)
        self.assertNotIn('  ', card)
        self.assertEqual(rei_voice.cap_emoji('Sem emoji.'), 'Sem emoji.')


def goal_state(received, target=300000, jobs=(), pending=0):
    ledger = [{'id': f'j{n}', 'source': 'Bar Fictício', 'label': 'Exemplo', 'amount_cents': cents, 'status': 'received', 'received_on': '2027-01-05',
               'work_on': '2027-01-05', 'due_on': None, 'shift_id': None, 'income_category': 'freelance', 'received_date_exact': True}
              for n, cents in enumerate(jobs)]
    return {'date': '2027-01-20', 'month': '2027-01', 'ledger': ledger, 'workplaces': [], 'monthly_target_cents': target,
            'monthly_received_cents': received, 'monthly_pending_cents': pending, 'gap_cents': 0}


class NearGoalTest(unittest.TestCase):
    def test_ninety_percent(self):
        self.assertTrue(rei_voice.near_goal(goal_state(270000)))
        self.assertFalse(rei_voice.near_goal(goal_state(269999)))

    def test_one_turn_by_the_ticket(self):
        self.assertTrue(rei_voice.near_goal(goal_state(240000, jobs=(60000,))))
        self.assertFalse(rei_voice.near_goal(goal_state(239999, jobs=(60000,))))
        self.assertFalse(rei_voice.near_goal(goal_state(100000)))  # sem ticket, só os 90%

    def test_done_and_without_goal(self):
        self.assertFalse(rei_voice.near_goal(goal_state(300000)))
        self.assertFalse(rei_voice.near_goal(goal_state(350000)))
        self.assertFalse(rei_voice.near_goal(goal_state(0, target=None)))
        self.assertFalse(rei_voice.near_goal(goal_state(0, target=0)))
        self.assertFalse(rei_voice.near_goal({}))
        self.assertFalse(rei_voice.near_goal({'monthly_target_cents': 'x', 'monthly_received_cents': 1}))

    def test_forecast_never_counts(self):
        for pending in (170000, 200000, 250000):  # com o previsto, daria 90% ou mais (ou a meta batida)
            self.assertFalse(rei_voice.near_goal(goal_state(100000, pending=pending)), pending)

    def test_does_not_change_the_state(self):
        state = goal_state(240000, jobs=(60000,))
        before = json.loads(json.dumps(state))
        rei_voice.near_goal(state)
        rei_voice.pick('near', state['date'], CTX)
        self.assertEqual(state, before)

    def test_module_does_not_use_the_clock_or_the_database(self):
        source = (ROOT / 'rei_voice.py').read_text(encoding='utf-8')
        for word in ('date.today', 'datetime.now', 'time.time', 'sqlite3', 'import domain', 'import chat_rules', 'random'):
            self.assertNotIn(word, source)


if __name__ == '__main__':
    unittest.main()
