"""Rei 3 (3.16.0): achados da conferência final (31/12/2026), só das correções da sexta revisão e de regressões contra a 3.15.0.

Cada classe trava um achado do registro de erros (``docs/registro-de-erros.md``). Dados fictícios; a conversa usa o retrato de
``tests/test_rei3_conversa.state()`` (23/12/2026), salvo quando o bloco diz outro.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import chat_rules  # noqa: E402
from test_rei3_conversa import say  # noqa: E402
from test_chat_rules import make_state  # noqa: E402


def source_of(result):
    """Origem do cartão ou, sem cartão ainda, a do rascunho."""
    return (result['proposal'] or {}).get('source') or (result['draft'] or {}).get('source')


class NewNameStartingWithDataOrAtrasoTest(unittest.TestCase):
    """dados-1 e conversa-3: "data", "desconto" e "atraso" só barram a expressão ("na data certa", "com desconto", "sem atraso"), não
    a primeira palavra de um nome novo. "Data Sul", "Data Vale" e "Atraso Zero Bar" continuam nomes, como na 3.15.0; o salário e o
    projeto não caem na única origem do histórico."""

    def test_salary_and_project_keep_the_name_said(self):
        for texts, name in ((('recebi 2500 da Data Sul', 'Salário'), 'Data Sul'), (('recebi o salário da Data Sul 2500',), 'Data Sul'),
                            (('recebi 350 da Data Vale', 'Projeto'), 'Data Vale')):
            with self.subTest(texts=texts):
                result = say(*texts)
                self.assertEqual(source_of(result), name, result['reply'])
                self.assertNotIn('única origem', result['reply'])

    def test_freelance_keeps_the_name_said(self):
        for texts, name in ((('recebi 200 da Data Sul', 'Freelance'), 'Data Sul'), (('recebi 200 do Atraso Zero Bar', 'Freelance'), 'Atraso Zero Bar'),
                            (('recebi 200', 'Freelance', 'Data Sul'), 'Data Sul')):
            with self.subTest(texts=texts):
                result = say(*texts)
                self.assertEqual(source_of(result), name, result['reply'])
                self.assertNotIn('De qual empresa?', result['reply'])

    def test_new_name_is_recognised_in_the_first_sentence(self):
        for text, name in (('recebi 180 da Data Sul ontem', 'Data Sul'), ('recebi 200 da Atraso Zero hoje', 'Atraso Zero')):
            with self.subTest(text=text):
                self.assertEqual(chat_rules.interpret(text, make_state(), None)['reply'],
                                 f'Primeira vez que vejo “{name}”. É Salário, Projeto ou Freelance?')

    def test_the_salary_phrases_still_use_the_single_origin(self):
        for text in ('recebi o salario na data certa 2500', 'recebi o salario na data 2500', 'recebi o salario com desconto 2500',
                     'recebi o salario sem desconto 2500', 'recebi o salário sem atraso 2500', 'recebi 2500 de salário pela manhã'):
            with self.subTest(text=text):
                self.assertEqual(source_of(say(text)), 'Empresa Beta')


class CadastroNumberInsideTheNameTest(unittest.TestCase):
    """dados-2: o número só encerra o nome antes de ligação seguida de data ("3500 no dia 5", "desde janeiro"). "Casa 1 na Praia",
    "Estúdio 360 graus", "Espaço 2000 eventos" e "Buffet 100 em Festa" ficam inteiros, com o valor certo."""

    def test_name_and_value_in_the_sentence(self):
        for name in ('Casa 1 na Praia', 'Estúdio 360 graus', 'Espaço 2000 eventos', 'Buffet 100 em Festa'):
            with self.subTest(name=name):
                proposal = say(f'cadastrar freela {name} 300 fixo', 'pular')['proposal'] or {}
                self.assertEqual((proposal.get('name'), proposal.get('mode'), proposal.get('amount')), (name, 'fixed', '300.00'))

    def test_name_alone_then_the_questions(self):
        for name in ('Casa 1 na Praia', 'Estúdio 360 graus'):
            with self.subTest(name=name):
                proposal = say(f'cadastrar freela {name}', 'Valor fixo por trabalho', '300', 'pular')['proposal'] or {}
                self.assertEqual((proposal.get('name'), proposal.get('amount')), (name, '300.00'))

    def test_value_before_a_date_still_ends_the_name(self):
        for texts in (('cadastrar salário Loja Sul 3500 no dia 5',), ('cadastrar salário Loja Sul 3500 desde janeiro', '5'),
                      ('cadastrar salário Loja Sul 3500 a partir de 05/01', '5'), ('cadastrar salário Loja Sul 3500 em janeiro', '5'),
                      ('cadastrar salário Loja Sul 3500 até 31/01', '5')):
            with self.subTest(texts=texts):
                proposal = say(*texts)['proposal'] or {}
                self.assertEqual((proposal.get('name'), proposal.get('amount'), proposal.get('pay_day')), ('Loja Sul', '3500.00', 5))


if __name__ == '__main__':
    unittest.main()
