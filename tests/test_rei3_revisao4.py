"""Rei 3 (3.16.0): achados confirmados da quarta revisão (31/12/2026), um bloco por achado.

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


def card(*texts, st=None):
    """Cartão de cadastro ao fim da conversa (ou o rascunho, se ainda não houver cartão)."""
    result = say(*texts, st=st)
    return result['proposal'] or result['draft'] or {}


class CadastroMoneySignEndsTheNameTest(unittest.TestCase):
    """conversa-r1-03: "R$" separado do número por espaço encerra o nome no atalho do cadastro; nunca entra no nome."""

    def test_salary_with_spaced_money_sign(self):
        proposal = say('cadastrar salário Loja 2 Irmãos R$ 3.500,00 dia 5')['proposal']
        self.assertEqual((proposal['name'], proposal['amount'], proposal['pay_day']), ('Loja 2 Irmãos', '3500.00', 5))

    def test_freelance_and_project(self):
        self.assertEqual(card('cadastrar freela Bar Gama R$ 80,00 por hora', 'pular')['name'], 'Bar Gama')
        self.assertEqual(say('cadastrar projeto Estúdio Sul R$ 2.000 fixo')['draft']['name'], 'Estúdio Sul')

    def test_name_with_de_before_the_money_sign(self):
        self.assertEqual(card('cadastrar salário Loja Exemplo de R$ 3.500 dia 5')['name'], 'Loja Exemplo')


class CadastroPeriodIsNotNameTest(unittest.TestCase):
    """conversa-r1-05: "todo dia 5" (ou "mensal") no atalho do salário não põe o valor no nome nem o perde."""

    def test_every_day_keeps_name_and_amount(self):
        for text, name in (('cadastrar salario LOJA 2 IRMAOS 3500 todo dia 5', 'LOJA 2 IRMAOS'),
                           ('cadastrar salário Loja Exemplo 3500 todo dia 5', 'Loja Exemplo'),
                           ('cadastrar salário Loja Exemplo 3500 toda dia 5', 'Loja Exemplo'),
                           ('cadastrar salário Loja Exemplo 3500 mensal dia 5', 'Loja Exemplo')):
            with self.subTest(text=text):
                proposal = say(text)['proposal'] or {}
                self.assertEqual((proposal.get('name'), proposal.get('amount'), proposal.get('pay_day')), (name, '3500.00', 5))


if __name__ == '__main__':
    unittest.main()
