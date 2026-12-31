"""Rei 3 (3.16.0): achados confirmados da sexta revisão (rodada 3 da correção, 31/12/2026), um bloco por achado.

Cada classe trava um achado do registro de erros (``docs/registro-de-erros.md``). Dados fictícios; a conversa usa o retrato de
``tests/test_rei3_conversa.state()`` (23/12/2026), salvo quando o bloco diz outro.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import chat_rules  # noqa: E402,F401
from test_rei3_conversa import say  # noqa: E402
from test_chat_rules import make_state  # noqa: E402
from test_rei3_revisao4 import january_state  # noqa: E402
from test_rei3_revisao5 import december_31_state  # noqa: E402


def deadline_25_state():
    """Retrato de ``make_state`` (23/12/2026) com o prazo da meta geral em 25/12/2026: meta de dezembro de R$ 3.000,00 com R$ 570,00
    recebidos (faltam R$ 2.430,00, soma à mão)."""
    st = make_state()
    st['deadline'] = '2026-12-25'
    return st


class SimulationPastVerbDayTest(unittest.TestCase):
    """dados-r3-05: "e se eu tivesse recebido 500 dia 20?" em 23/12 é o dia 20/12 (verbo no passado), não 20/01/2027; conta na meta
    de dezembro como antes de 93d3899."""

    def test_past_verb_resolves_to_this_month(self):
        for text in ('e se eu tivesse recebido 500 dia 20?', 'e se eu tivesse recebido 500 no dia 20?'):
            with self.subTest(text=text):
                reply = say(text, st=deadline_25_state())['reply']
                self.assertNotIn('20/01/2027', reply)
                self.assertIn('faltariam R$ 1.930,00 no mês', reply)  # 2.430 - 500

    def test_future_verb_keeps_the_next_month(self):
        self.assertIn('em 20/01/2027 não mexem na meta de dezembro', say('e se eu receber 500 dia 20?', st=deadline_25_state())['reply'])


if __name__ == '__main__':
    unittest.main()
