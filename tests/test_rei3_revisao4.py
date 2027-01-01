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
from test_rei3_conversa import say, state  # noqa: E402
from test_rei3_revisao import say as say_make  # noqa: E402
from test_chat_rules import make_state  # noqa: E402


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


class CadastroLocalNounTest(unittest.TestCase):
    """conversa-r1-04: "local" antes do nome diz freelance, e a palavra de tipo no meio do nome fica no nome."""

    def test_local_keeps_the_whole_name_and_is_freelance(self):
        for text, name in (('cadastrar novo local Bar Projeto Vida', 'Bar Projeto Vida'), ('cadastrar local Casa do Salário', 'Casa do Salário'),
                           ('cadastrar novo local Restaurante Freela Feliz', 'Restaurante Freela Feliz'),
                           ('novo local Bar Projeto Vida', 'Bar Projeto Vida')):
            with self.subTest(text=text):
                draft = say(text)['draft']
                self.assertEqual((draft['name'], draft['category']), (name, 'freelance'))

    def test_card_after_the_steps(self):
        proposal = say('cadastrar novo local Bar Projeto Vida', 'Por hora', '50', 'pular')['proposal']
        self.assertEqual((proposal['category'], proposal['name'], proposal['mode'], proposal['amount']), ('freelance', 'Bar Projeto Vida', 'hourly', '50.00'))

    def test_company_noun_keeps_the_type_word_inside_the_name(self):
        result = say('cadastrar empresa Restaurante Freela Feliz')
        self.assertEqual(result['draft'].get('typed_name'), 'Restaurante Freela Feliz')
        self.assertIsNone(result['draft']['category'])  # o tipo é perguntado

    def test_type_word_at_the_end_still_says_the_type(self):
        draft = say('cadastrar empresa Bar Fictício freela 80 por hora')['draft']
        self.assertEqual((draft['name'], draft['category'], draft['mode'], draft['rate']), ('Bar Fictício', 'freelance', 'hourly', '80.00'))


class CadastroQuitWithComplementTest(unittest.TestCase):
    """conversa-r1-09: a desistência com complemento ("não quero mais cadastrar nada"), "parei" e "deixa pra lá, não quero mais"
    encerram o cadastro em qualquer etapa; nunca viram nome nem "Não consegui identificar esse valor"."""

    def test_quit_sentences_end_the_cadastro(self):
        steps = (('cadastrar empresa', 'Freelance'), ('cadastrar empresa', 'Freelance', 'Padaria Fictícia'),
                 ('cadastrar empresa', 'Freelance', 'Padaria Fictícia', 'por hora'))
        for words in ('não quero mais cadastrar nada', 'parei', 'deixa pra lá, não quero mais', 'não quero cadastrar isso não', 'desisto'):
            for before in steps:
                with self.subTest(words=words, step=len(before)):
                    result = say(*before, words)
                    self.assertEqual((result['reply'], result['draft'], result['proposal']), ('Tudo bem. Nada foi cadastrado.', None, None))


class OtherCompanyNameWithNumberTest(unittest.TestCase):
    """conversa-r1-01: nome com número depois de "Outra empresa" ("Bar 2 Irmãos") é aceito inteiro e não troca o valor anotado."""

    def test_number_inside_the_name_keeps_the_amount(self):
        for name in ('Bar 2 Irmãos', 'Loja 2 Irmãos', 'Bar 3 Amigos', 'Casa 10 Sabores'):
            with self.subTest(name=name):
                result = say('recebi 40 hoje', 'outra', name)
                self.assertIn(f'Primeira vez que vejo “{name}”', result['reply'])
                self.assertNotIn('R$ 2,00', result['reply'])

    def test_card_keeps_forty(self):
        proposal = say('recebi 40 hoje', 'outra', 'Bar 2 Irmãos', 'Freelance', 'valor fixo', 'o primeiro', 'pular')['proposal']
        self.assertEqual((proposal['source'], proposal['amounts'], proposal['new_workplace']),
                         ('Bar 2 Irmãos', ['40.00'], {'mode': 'fixed', 'amount': '40.00'}))


class LaunchSentenceLeavesTheCadastroTest(unittest.TestCase):
    """dados-r4-02: frase de lançamento sem valor no meio do cadastro deixa o cadastro de lado e segue para o lançamento; nunca vira
    nome da empresa ou do salário."""

    def test_launch_sentences_leave_the_cadastro(self):
        for texts, source in ((('cadastrar freela', 'fiz um freela no bar exemplo ontem'), 'Bar Exemplo'),
                              (('cadastrar freela', 'recebi do bar exemplo hoje'), 'Bar Exemplo'),
                              (('cadastrar salário', 'recebi o salário da empresa exemplo'), None)):
            with self.subTest(texts=texts):
                result = say(*texts)
                self.assertTrue(result['reply'].startswith('Deixei de lado o cadastro, incompleto.'), result['reply'])
                self.assertNotEqual((result['draft'] or {}).get('intent'), 'cadastro')
                self.assertIsNone(result['proposal'])
                if source:
                    self.assertEqual(result['draft']['source'], source)

    def test_registered_salary_then_launch(self):
        """O cenário do servidor: o recadastro esbarra no salário já guardado e a frase seguinte é o lançamento dele."""
        st = state()
        st['salary_sources'] = [{'key': 'loja nova exemplo', 'name': 'Loja Nova Exemplo', 'amount_cents': 350000, 'pay_day': 5}]
        result = say('cadastrar salário Loja Nova Exemplo 3600 dia 5', 'recebi o salário da Loja Nova Exemplo', st=st)
        self.assertTrue(result['reply'].startswith('Deixei de lado o cadastro, incompleto.'), result['reply'])
        self.assertEqual((result['draft']['intent'], result['draft']['source'], result['draft']['category']), ('received', 'Loja Nova Exemplo', 'salary'))
        self.assertIsNone(result['proposal'])

    def test_name_step_refuses_a_launch_verb(self):
        result = say('cadastrar freela', 'recebi')
        self.assertIn('parece um lançamento, não um nome', result['reply'])
        self.assertIsNone(result['draft']['name'])
        self.assertEqual(say('cadastrar freela', 'Recebedoria Exemplo')['draft']['name'], 'Recebedoria Exemplo')


class NewNameWithValueIsNotAnotherCompanyTest(unittest.TestCase):
    """conversa-r1-02: "cadastrar projeto <nome novo> 30 mil" abre o cadastro com o nome (a forma e o valor são perguntados), e
    "recebi 30 mil projeto <nome novo>" não presume a única origem de projeto do histórico."""

    def test_cadastro_with_value_opens_the_cadastro(self):
        for text in ('cadastrar projeto Studio Exemplo 30 mil', 'cadastrar projeto Studio Exemplo de 30 mil', 'cadastrar projeto Studio Exemplo R$ 30.000'):
            with self.subTest(text=text):
                draft = say(text)['draft']
                self.assertEqual((draft['intent'], draft['name'], draft['category'], draft['rate']), ('cadastro', 'Studio Exemplo', 'project', None))

    def test_then_already_received_never_becomes_a_payment(self):
        result = say('cadastrar projeto Studio Exemplo 30 mil', 'já recebi')
        self.assertIsNone(result['proposal'])
        self.assertNotIn('Agencia Sigma', result['reply'])

    def test_client_noun_asks_the_type(self):
        draft = say('cadastrar cliente Studio Exemplo 5000')['draft']
        self.assertEqual((draft['intent'], draft.get('typed_name')), ('cadastro', 'Studio Exemplo'))

    def test_value_without_new_name_is_still_a_launch(self):
        self.assertNotEqual((say('cadastrar um freela de 200')['draft'] or {}).get('intent'), 'cadastro')
        self.assertEqual(say('cadastrar projeto Agencia Sigma 3000')['draft']['source'], 'Agencia Sigma')

    def test_launch_with_a_new_name_does_not_guess(self):
        for text in ('recebi 30 mil projeto Studio Exemplo', 'recebi o salário da empresa exemplo'):
            with self.subTest(text=text):
                result = say(text)
                self.assertIsNone(result['proposal'])
                self.assertNotIn('Agencia Sigma', result['reply'])
                self.assertNotIn('Empresa Beta', result['reply'])
                self.assertIsNone(result['draft'].get('source'))

    def test_without_a_name_the_single_origin_still_helps(self):
        self.assertEqual(say('recebi 1200 do projeto')['proposal']['source'], 'Agencia Sigma')
        self.assertEqual(say('recebi o salário de dezembro')['draft']['source'], 'Empresa Beta')


class SimulationWrittenMonthDeadlineTest(unittest.TestCase):
    """conversa-r1-06: prazo escrito "até (o dia) 10 de janeiro" vale como "até 10/01" na simulação."""

    def test_receive_until_written_date_matches_numeric(self):
        numeric = say('e se eu receber 2500 até dia 10/01?')['reply']
        self.assertIn('na meta de dezembro só conta o que entrar até 31/12', numeric)
        for text in ('e se eu receber 2500 até o dia 10 de janeiro?', 'e se eu receber 2500 até 10 de janeiro?'):
            with self.subTest(text=text):
                self.assertEqual(say(text)['reply'], numeric)

    def test_target_until_written_date_matches_numeric(self):
        reply = say('e se eu quiser 5 mil até 15 de janeiro?')['reply']
        self.assertEqual(reply, say('e se eu quiser 5 mil até 15/01?')['reply'])
        self.assertIn('até 15/01/2027', reply)
        self.assertNotIn('prazo da meta geral', reply)

    def test_written_past_date(self):
        self.assertEqual(say('e se eu receber 500 até 20 de dezembro de 2026?')['reply'], 'Esse prazo (20/12/2026) já passou. Só simulação, nada lançado.')


class SimulationSpokenCountTest(unittest.TestCase):
    """conversa-r1-07: quantidade por extenso e "plantões" na simulação. Retrato de ``test_chat_rules.make_state``: meta do mês
    R$ 3.000,00, recebido R$ 570,00, programado R$ 280,00 (somas à mão)."""

    def test_ten_written_turns(self):
        reply = say_make('e se eu fizer dez turnos de 200?')['reply']
        self.assertIn('com mais R$ 2.000,00, faltariam R$ 430,00 no mês só com o recebido (R$ 150,00 contando o programado)', reply)  # 3000-570-2000
        self.assertEqual(reply, say_make('e se eu fizer 10 turnos de 200?')['reply'])

    def test_five_written_turns_and_shifts(self):
        for text in ('e se eu fizer cinco turnos de 200?', 'e se eu fizer 5 plantões de 200?'):
            with self.subTest(text=text):
                self.assertIn('com mais R$ 1.000,00, faltariam R$ 1.430,00 no mês só com o recebido', say_make(text)['reply'])  # 3000-570-1000

    def test_launch_asks_the_total(self):
        for text, total in (('fiz 5 plantões de 200 hoje no bar exemplo', 'R$ 1.000,00'), ('fiz dez turnos de 200 no bar exemplo', 'R$ 2.000,00')):
            with self.subTest(text=text):
                result = say_make(text)
                self.assertIn('parece ser o valor de cada um', result['reply'])
                self.assertIn(total, result['reply'])
                self.assertIsNone(result['proposal'])


class LikeWithSaidValueTest(unittest.TestCase):
    """conversa-r1-08: "lança igual ao de sexta com 250" copia a origem do trabalho de sexta com o valor dito, põe a nota "Copiei de"
    e pergunta a situação e a data; o dia do trabalho copiado nunca vira a data do recebimento."""

    def test_copies_source_with_the_said_value_and_asks(self):
        asked = say('lança igual ao de sexta com 250')
        self.assertTrue(asked['reply'].startswith('Copiei de Bar Exemplo · 18/12'), asked['reply'])
        self.assertEqual((asked['draft']['source'], asked['draft']['amount']), ('Bar Exemplo', '250.00'))
        self.assertIsNone(asked['proposal'])
        for answers in (('já recebi',), ('Bar Exemplo', 'já recebi')):
            with self.subTest(answers=answers):
                result = say('lança igual ao de sexta com 250', *answers)
                self.assertEqual(result['reply'], 'Em que dia o dinheiro entrou?')
                self.assertIsNone(result['proposal'])

    def test_card_uses_the_answered_date(self):
        proposal = say('lança igual ao de sexta com 250', 'já recebi', 'hoje')['proposal']
        self.assertEqual(proposal.get('date'), '2026-12-23')
        self.assertNotEqual(proposal.get('date'), '2026-12-18')


def january_state():
    """Retrato do dia do deploy (05/01/2027) com a forma da base fictícia do dono: meta geral de R$ 30.000,00 encerrada em 31/12/2026,
    R$ 11.330,00 recebidos nela (faltam R$ 18.670,00, soma à mão) e meta de janeiro de R$ 3.500,00 sem recebido."""
    st = make_state()
    st.update(date='2027-01-05', month='2027-01', month_end='2027-01-31', deadline='2026-12-31', goal_cents=3000000, received_cents=1133000,
              pending_cents=0, mapped_cents=1133000, gap_cents=1867000, cash_gap_cents=1867000, goal_days_remaining=0, monthly_target_cents=350000,
              monthly_received_cents=0, monthly_pending_cents=0, monthly_gap_cents=350000, monthly_goals={'2027-01': 350000})
    return st


class SimulationAfterTheGoalDeadlineTest(unittest.TestCase):
    """dados-r4-01: depois do prazo da meta geral, a simulação não abate nada dela (o cálculo oficial conta só até o prazo)."""

    def test_nothing_comes_off_the_ended_goal(self):
        for text, month in (('e se eu receber 500?', 'R$ 3.000,00'), ('e se eu receber 500 em janeiro?', 'R$ 3.000,00'),
                            ('e se eu receber 500 até 20/01?', 'R$ 3.000,00'), ('e se eu fizer 3 freelas de 200?', 'R$ 2.900,00')):
            with self.subTest(text=text):
                reply = say(text, st=january_state())['reply']
                self.assertIn('a meta geral terminou em 31/12/2026 e não muda', reply)
                self.assertIn(f'faltariam {month} no mês', reply)  # 3500-500 e 3500-600
                self.assertNotIn('R$ 18.170,00', reply)
                self.assertNotIn('R$ 18.070,00', reply)

    def test_target_simulation_does_not_use_the_ended_goal(self):
        reply = say('e se eu quiser 30 mil até abril?', st=january_state())['reply']
        self.assertTrue(reply.startswith('A meta geral terminou em 31/12/2026: o que entrar agora não conta nela.'), reply)
        self.assertNotIn('R$ 11.330,00', reply)
        self.assertIn('Para juntar mais R$ 5.000,00 até 30/04', say('e se eu quiser juntar mais 5 mil até abril?', st=january_state())['reply'])

    def test_before_the_deadline_the_goal_still_counts(self):
        self.assertIn('na meta geral', say_make('e se eu receber 500?')['reply'])


class NotYetWhileTheSlotIsDueTest(unittest.TestCase):
    """tempo-ainda-nao-promete-19h-e-pergunta-as-13h: com o horário das 13h devido e a mensagem dele ainda não gravada, o [Ainda não]
    da mensagem das 9h não promete as 19h (a pergunta das 13h ainda vai sair)."""

    def answer(self, due):
        st = state()
        st['rei'] = {'payday': {'date': '2026-12-23', 'slot': '13', 'due': due, 'next_slot': '19', 'items': ['e-sol']}}
        st['messages'] = [{'id': 1, 'role': 'assistant', 'text': 'Hoje tem R$ 200,00 de Clínica Sol para receber. Já caiu?',
                           'request_key': 'payday:2026-12-23:09', 'proposal': None},
                          {'id': 2, 'role': 'user', 'text': 'ainda não recebi', 'request_key': 'k-user', 'proposal': None}]
        return chat_rules.interpret('ainda não recebi', st, None)['reply']

    def test_due_slot_promises_no_hour(self):
        self.assertEqual(self.answer(True), 'Certo, nada foi lançado.')

    def test_not_due_still_says_the_next_slot(self):
        self.assertEqual(self.answer(False), 'Certo, nada foi lançado. Pergunto de novo às 19h.')


if __name__ == '__main__':
    unittest.main()
