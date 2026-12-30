"""Rei 2 (3.15.0): achados de linguagem da revisão da integração, pelo chat inteiro (``chat_rules.interpret``) sobre o retrato
fictício do corpus (29/12/2026). Nenhum valor errado chega a um cartão: ou o valor certo, ou a pergunta do valor."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chat_rules  # noqa: E402
import rei_language  # noqa: E402
from test_rei2_corpus import corpus_state  # noqa: E402


def interpret(text, state=None, draft=None):
    return chat_rules.interpret(text, state or corpus_state(), draft)


def card_amount(result):
    proposal = result['proposal']
    return proposal['amounts'] if proposal else None


class GluedSpokenNumbersTest(unittest.TestCase):
    """linguagem-1: dois números por extenso colados ("duzentos cinquenta reais") nunca viram cartão só com a parte final."""

    def test_glued_parts_ask_the_value_with_the_parts_as_buttons(self):
        for text, parts in (('recebi duzentos cinquenta reais da clínica lua hoje', ['R$ 200,00', 'R$ 50,00']),
                            ('recebi vinte cinco reais da clínica lua hoje', ['R$ 20,00', 'R$ 5,00']),
                            ('recebi cem e cinquenta reais da clínica lua hoje', ['R$ 100,00', 'R$ 50,00']),
                            ('recebi dois e cinquenta reais da clínica lua hoje', ['R$ 2,00', 'R$ 50,00'])):
            result = interpret(text)
            self.assertIsNone(result['proposal'], (text, card_amount(result)))
            self.assertIn('Qual o valor?', result['reply'], text)
            self.assertEqual([o['label'] for o in result['options']][:2], parts, text)

    def test_find_extenso_unmarks_both_parts(self):
        norm = chat_rules._norm('recebi duzentos cinquenta reais')
        self.assertEqual([(c, m) for c, _, _, m in rei_language.find_extenso(norm)], [(20000, False), (5000, False)])

    def test_a_single_spoken_value_with_money_word_still_makes_the_card(self):
        self.assertEqual(card_amount(interpret('recebi duzentos e cinquenta reais da clínica lua hoje')), ['250.00'])
        self.assertEqual(card_amount(interpret('recebi vinte e cinco reais da clínica lua hoje')), ['25.00'])


if __name__ == '__main__':
    unittest.main()
