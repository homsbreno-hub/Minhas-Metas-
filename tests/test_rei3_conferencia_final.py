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
from test_rei3_revisao4 import january_state  # noqa: E402
from test_rei3_revisao5 import december_31_state  # noqa: E402
from test_rei3_revisao6 import january_first_state  # noqa: E402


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



class SimulationTenDaysIsNotDecemberTest(unittest.TestCase):
    """conversa-1 e tempo-1: em 05/01/2027 (meta de janeiro de R$ 3.500,00 sem recebido, meta geral encerrada em 31/12/2026), "em dez
    dias", "durante dez dias", "para dez dias", "em dez vezes", "em set dias" e "em dez" contam no mês, como "em 10 dias"; não
    viram dezembro."""

    def test_counts_in_the_month(self):
        for text, gap in (('e se eu receber 500 em dez dias?', 'faltariam R$ 3.000,00 no mês'),  # 3.500 - 500
                          ('e se eu fizer 3 freelas de 200 em dez dias?', 'faltariam R$ 2.900,00 no mês'),  # 3.500 - 600
                          ('e se eu receber 200 durante dez dias?', 'faltariam R$ 3.300,00 no mês'),  # 3.500 - 200
                          ('e se eu receber 500 para dez dias?', 'faltariam R$ 3.000,00 no mês'),
                          ('e se eu receber 500 em dez?', 'faltariam R$ 3.000,00 no mês'),
                          ('e se eu receber 500 em set dias?', 'faltariam R$ 3.000,00 no mês'),
                          ('e se eu receber 5000 em dez vezes?', 'você cobre a meta do mês')):
            with self.subTest(text=text):
                reply = say(text, st=january_state())['reply']
                self.assertIn(gap, reply)
                self.assertIn('a meta geral terminou em 31/12/2026 e não muda', reply)
                self.assertNotIn('dezembro', reply)
                self.assertNotIn('setembro', reply)
        self.assertEqual(say('e se eu receber 500 em dez dias?', st=january_state())['reply'],
                         say('e se eu receber 500 em 10 dias?', st=january_state())['reply'])

    def test_month_names_still_work(self):
        self.assertIn('R$ 500,00 em dezembro não mexem na meta de janeiro', say('e se eu receber 500 em dezembro?', st=january_state())['reply'])
        self.assertIn('R$ 500,00 em dezembro não mexem na meta de janeiro', say('e se eu receber 500 em dez.?', st=january_state())['reply'])
        self.assertIn('R$ 500,00 em fevereiro não mexem na meta de janeiro', say('e se eu receber 500 em fev?', st=january_state())['reply'])
        self.assertIn('R$ 500,00 em janeiro de 2027 não mexem na meta de dezembro', say('e se eu receber 500 em jan?', st=december_31_state())['reply'])



class SimulationRelativeClauseVerbTest(unittest.TestCase):
    """conversa-2: "fiz"/"feito" numa oração relativa ("do trabalho que fiz", "do trabalho feito") não põe a hipótese no passado. Em
    05/01/2027, "e se me pagarem 300 dia 28 do trabalho que fiz?" é 28/01 e conta na meta de janeiro, sem abater nada da meta geral
    encerrada."""

    def test_the_day_stays_in_january(self):
        for text, gap in (('e se me pagarem 300 dia 28 do trabalho que fiz?', 'faltariam R$ 3.200,00 no mês'),  # 3.500 - 300
                          ('e se o bar exemplo pagar 250 dia 28 do freela que fiz?', 'faltariam R$ 3.250,00 no mês'),  # 3.500 - 250
                          ('e se eu receber 300 dia 28 do trabalho feito?', 'faltariam R$ 3.200,00 no mês')):
            with self.subTest(text=text):
                reply = say(text, st=january_state())['reply']
                self.assertIn(gap, reply)
                self.assertIn('a meta geral terminou em 31/12/2026 e não muda', reply)
                self.assertNotIn('28/12/2026', reply)
                self.assertNotIn('R$ 18.', reply)

    def test_on_december_31_the_day_is_in_january(self):
        reply = say('e se o bar exemplo pagar 250 dia 28 do freela que fiz?', st=december_31_state())['reply']
        self.assertIn('R$ 250,00 em 28/01/2027 não mexem na meta de dezembro', reply)
        self.assertNotIn('R$ 18.420,00', reply)  # 18.670 - 250: nunca abatido

    def test_the_main_verb_in_the_past_still_counts(self):
        self.assertIn('em 28/12/2026 não mexem na meta de janeiro', say('e se eu tivesse recebido 500 dia 28?', st=january_state())['reply'])


class SimulationPastVerbDayIsAlwaysPastTest(unittest.TestCase):
    """tempo-2: com o verbo da hipótese no passado, o dia só do mês é o último que já chegou. Em 05/01/2027, "dia 20" é 20/12/2026 (não
    20/01, que ainda não chegou); em 01/01/2027, "dia 15" é 15/12/2026. Nenhum dos dois abate da meta de janeiro."""

    def test_day_not_yet_arrived_goes_to_the_previous_month(self):
        for st, text in ((january_state(), 'e se eu tivesse recebido 500 dia 20?'), (january_first_state(), 'e se eu tivesse recebido 500 dia 15?')):
            with self.subTest(date=st['date'], text=text):
                reply = say(text, st=st)['reply']
                day = '20/12/2026' if '20' in text else '15/12/2026'
                self.assertIn(f'R$ 500,00 em {day} não mexem na meta de janeiro', reply)
                self.assertIn('faltariam R$ 18.170,00 nela', reply)  # 18.670 - 500

    def test_day_already_arrived_stays_in_this_month(self):
        reply = say('e se eu tivesse recebido 500 dia 2?', st=january_state())['reply']
        self.assertIn('faltariam R$ 3.000,00 no mês', reply)  # 02/01/2027 já passou: conta em janeiro

    def test_future_verb_keeps_the_next_day(self):
        self.assertIn('faltariam R$ 3.000,00 no mês', say('e se eu receber 500 dia 20?', st=january_state())['reply'])



class SimulationPastVerbNamedMonthTest(unittest.TestCase):
    """tempo-3: com o verbo da hipótese no passado, o mês por nome sem ano é o que já passou. Em 05/01/2027 (e em 01/01), "e se eu
    tivesse recebido 500 em dezembro?" é dezembro de 2026: não mexe na meta de janeiro e abate da meta geral, como "em 20/12"."""

    def test_december_2026_counts_in_the_general_goal(self):
        for st in (january_state(), january_first_state(deadline='2026-12-31')):
            with self.subTest(date=st['date']):
                reply = say('e se eu tivesse recebido 500 em dezembro?', st=st)['reply']
                self.assertIn('R$ 500,00 em dezembro de 2026 não mexem na meta de janeiro', reply)
                self.assertIn('Meta geral (até 31/12/2026): faltariam R$ 18.170,00 nela.', reply)  # 18.670 - 500
                self.assertNotIn('não muda', reply)
                self.assertNotIn('já passou', reply)
        self.assertIn('faltariam R$ 18.170,00 nela', say('e se eu tivesse recebido 500 em 20/12?', st=january_state())['reply'])

    def test_month_partly_after_the_deadline(self):
        st = january_state()
        st['deadline'] = '2026-12-15'
        reply = say('e se eu tivesse recebido 500 em dezembro?', st=st)['reply']
        self.assertIn('Na meta geral, só conta o que entrou até 15/12/2026.', reply)
        self.assertNotIn('R$ 18.170,00', reply)

    def test_future_verb_keeps_the_next_december(self):
        reply = say('e se eu receber 500 em dezembro?', st=january_state())['reply']
        self.assertIn('R$ 500,00 em dezembro não mexem na meta de janeiro', reply)
        self.assertIn('A meta geral terminou em 31/12/2026 e não muda.', reply)



class CadastroQuoteEndingInAHyphenTest(unittest.TestCase):
    """tela-1: o texto que termina em hífen ("não sei -") não foi cortado e aparece sem reticências: “Não Sei” não parece um nome."""

    def test_no_ellipsis_without_a_cut(self):
        for raw, shown in (('não sei -', 'Não Sei'), ('não sei ainda -', 'Não Sei Ainda'), ('não sei.-', 'Não Sei'),
                           ('lança 200 do bar hoje -', 'Lança 200 do Bar Hoje')):
            with self.subTest(raw=raw):
                self.assertEqual(chat_rules._cad_quote(raw), shown)
        self.assertIn('“Não Sei” não parece um nome', say('cadastrar freela', 'não sei -')['reply'])

    def test_long_text_still_gets_the_ellipsis(self):
        quoted = chat_rules._cad_quote('palavra ' * 20 + '-')
        self.assertTrue(quoted.endswith('…'), quoted)
        self.assertLessEqual(len(quoted), 100)


if __name__ == '__main__':
    unittest.main()
