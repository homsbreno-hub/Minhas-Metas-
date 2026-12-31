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
from test_rei3_revisao import say as say_make  # noqa: E402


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


def without_month_goal(st):
    """O mesmo retrato sem meta do mês (``calculations`` devolve None nos campos do mês)."""
    st.update(monthly_target_cents=None, monthly_received_cents=None, monthly_pending_cents=None, monthly_gap_cents=None, monthly_goals={})
    return st


class SimulationExactDayAfterTheGoalTest(unittest.TestCase):
    """conversa-r3-01 e tela-r3-01: em 05/01/2027, com a meta geral encerrada em 31/12/2026, "e se eu receber 500 amanhã?" (ou
    "dia 10/01", "sexta", "3500 de salário dia 10/01") não responde com a frase quebrada ("em 06/01:  Também ficam fora da meta
    geral, que vai até 31/12/2026."), com ou sem meta de janeiro."""

    def test_with_the_january_goal(self):
        for text in ('e se eu receber 500 amanhã?', 'e se eu receber 500 dia 20?', 'e se eu receber 500 dia 10/01?'):
            with self.subTest(text=text):
                reply = say(text, st=january_state())['reply']
                self.assertEqual(reply, 'Simulação (nada lançado): com mais R$ 500,00, faltariam R$ 3.000,00 no mês; '  # 3.500 - 500
                                        'a meta geral terminou em 31/12/2026 e não muda.')

    def test_without_a_month_goal(self):
        for text in ('e se eu receber 500 amanhã?', 'e se eu receber 500 dia 10/01?', 'e se eu receber 500 sexta?'):
            with self.subTest(text=text):
                reply = say(text, st=without_month_goal(january_state()))['reply']
                self.assertEqual(reply, 'Simulação (nada lançado): com mais R$ 500,00, a meta geral terminou em 31/12/2026 e não muda.')

    def test_salary_keeps_the_month_rule(self):
        reply = say('e se eu receber 3500 de salário dia 10/01?', st=january_state())['reply']
        self.assertIn('a meta geral terminou em 31/12/2026 e não muda', reply)
        self.assertIn('A meta do mês não conta salário e continuaria com R$ 3.500,00 faltando.', reply)

    def test_no_broken_sentence(self):
        for st in (january_state(), without_month_goal(january_state()), deadline_25_state()):
            for text in ('e se eu receber 500 amanhã?', 'e se eu receber 500 dia 28/12?', 'e se eu receber 3500 de salário dia 10/01?'):
                with self.subTest(text=text, date=st['date']):
                    reply = say(text, st=st)['reply']
                    self.assertNotIn(':  ', reply)
                    self.assertNotIn(': Também', reply)
                    self.assertFalse(reply.startswith('Simulação (nada lançado): Também'), reply)

    def test_day_of_this_month_after_a_deadline_not_yet_passed(self):
        reply = say('e se eu receber 500 dia 28/12?', st=deadline_25_state())['reply']
        self.assertIn('faltariam R$ 1.930,00 no mês', reply)  # 2.430 - 500
        self.assertIn('o que entrar em 28/12 fica fora da meta geral, que vai até 25/12/2026', reply)

    def test_next_month_without_a_month_goal_does_not_cite_it(self):
        st = without_month_goal(make_state())
        reply = say('e se eu receber 500 dia 05/01?', st=st)['reply']
        self.assertNotIn('meta de dezembro', reply)
        self.assertEqual(reply, 'Simulação (nada lançado): R$ 500,00 em 05/01/2027 ficam fora da meta geral, que vai até 31/12/2026.')


def january_first_state(deadline='2027-06-30'):
    """Retrato de 01/01/2027: meta de janeiro de R$ 3.000,00 sem recebido; meta geral com R$ 18.670,00 faltando (soma à mão)."""
    st = january_state()
    st.update(date='2027-01-01', monthly_target_cents=300000, monthly_gap_cents=300000, monthly_goals={'2027-01': 300000}, deadline=deadline)
    return st


class SimulationDayOfThePreviousMonthTest(unittest.TestCase):
    """tempo-r3-03: em 01/01/2027, "e se eu tivesse recebido 500 ontem?" ou "dia 31/12" não abatem da meta de janeiro (o recebido
    conta na meta do mês em que entra)."""

    def test_previous_month_day_does_not_come_off_january(self):
        for text in ('e se eu tivesse recebido 500 ontem?', 'e se eu receber 500 ontem?', 'e se eu receber 500 dia 31/12?',
                     'e se eu receber 500 em 31/12/2026?'):
            with self.subTest(text=text):
                reply = say(text, st=january_first_state())['reply']
                self.assertIn('R$ 500,00 em 31/12/2026 não mexem na meta de janeiro, que continua com R$ 3.000,00 faltando', reply)
                self.assertNotIn('R$ 2.500,00', reply)  # 3.000 - 500: nunca abatido
                self.assertIn('Meta geral (até 30/06/2027): faltariam R$ 18.170,00 nela.', reply)  # 18.670 - 500

    def test_after_the_deadline_it_is_outside_the_general_goal(self):
        reply = say('e se eu receber 500 dia 31/12?', st=january_first_state(deadline='2026-12-30'))['reply']
        self.assertIn('não mexem na meta de janeiro', reply)
        self.assertIn('Também ficam fora da meta geral, que foi até 30/12/2026.', reply)

    def test_day_inside_the_month_is_the_usual_count(self):
        st = january_first_state()
        st['date'] = '2027-01-05'
        self.assertIn('faltariam R$ 2.500,00 no mês', say('e se eu tivesse recebido 500 ontem?', st=st)['reply'])


class SimulationNextPeriodOnTheLastDayTest(unittest.TestCase):
    """conversa-r3-04 e tempo-r3-02: em 31/12, "mês que vem", "próximo mês", "semana que vem", "próxima semana", "ano que vem",
    "ano novo", "começo de janeiro", "em jan", "R$ 500 em 2027" e "dia primeiro" não abatem nada da meta de dezembro nem da meta
    geral que terminam hoje (antes: "faltariam R$ 2.000,00 no mês; faltariam R$ 18.170,00 na meta geral")."""

    def test_nothing_comes_off_the_goals_that_end_today(self):
        for words in ('mês que vem', 'no mês que vem', 'no próximo mês', 'semana que vem', 'na próxima semana', 'ano que vem',
                      'no ano novo', 'depois do ano novo', 'no começo de janeiro', 'em jan', 'dia primeiro'):
            with self.subTest(words=words):
                reply = say(f'e se eu receber 500 {words}?', st=december_31_state())['reply']
                self.assertIn('não mexem na meta de dezembro, que continua com R$ 2.500,00 faltando só com o recebido', reply)
                self.assertIn('Também ficam fora da meta geral, que vai até 31/12/2026.', reply)
                self.assertNotIn('R$ 2.000,00', reply)   # 2.500 - 500: nunca abatido
                self.assertNotIn('R$ 18.170,00', reply)  # 18.670 - 500: nunca abatido
        self.assertIn('R$ 500,00 em 2027 não mexem', say('e se eu receber R$ 500 em 2027?', st=december_31_state())['reply'])

    def test_period_inside_the_month_is_the_usual_count(self):
        st = make_state()
        st.update(date='2026-12-02')
        self.assertEqual(say('e se eu receber 500 semana que vem?', st=st)['reply'], say('e se eu receber 500?', st=st)['reply'])

    def test_next_month_after_the_ended_goal(self):
        reply = say('e se eu receber 500 mês que vem?', st=january_state())['reply']
        self.assertIn('R$ 500,00 no mês que vem não mexem na meta de janeiro', reply)
        self.assertIn('A meta geral terminou em 31/12/2026 e não muda.', reply)
        self.assertNotIn('vai até 31/12/2026', reply)


class SimulationYearIsNotAValueTest(unittest.TestCase):
    """tempo-r3-04: "e se eu receber 500 em janeiro de 2027?" e "e se eu receber 500 em 2027?" não pedem o valor (o ano não é um
    segundo valor)."""

    def test_year_after_the_month_or_em(self):
        for text, when in (('e se eu receber 500 em janeiro de 2027?', 'em janeiro de 2027'), ('e se eu receber 500 em 2027?', 'em 2027')):
            with self.subTest(text=text):
                reply = say(text, st=december_31_state())['reply']
                self.assertNotIn('Diga o valor', reply)
                self.assertIn(f'R$ 500,00 {when} não mexem na meta de dezembro', reply)

    def test_a_value_like_a_year_is_still_a_value(self):
        self.assertIn('com mais R$ 2.000,00', say('e se eu receber 2000?')['reply'])


class SimulationWrittenDayDeadlineAroundNewYearTest(unittest.TestCase):
    """tempo-r3-01: a mesma data dita por extenso ("até 5 de dezembro") e com algarismos ("até 05/12") dá o mesmo prazo em 23/12, 31/12,
    01/01 e 05/01; na virada do ano, dezembro e novembro não pulam para o ano seguinte."""

    def test_both_forms_give_the_same_reply(self):
        pairs = (('e se eu receber 2500 até 5 de dezembro?', 'e se eu receber 2500 até 05/12?'),
                 ('e se eu quiser 5 mil até 20 de dezembro?', 'e se eu quiser 5 mil até 20/12?'),
                 ('e se eu quiser 5 mil até 30 de novembro?', 'e se eu quiser 5 mil até 30/11?'),
                 ('e se eu receber 2500 até 10 de janeiro?', 'e se eu receber 2500 até 10/01?'))
        for day in ('2026-12-23', '2026-12-31', '2027-01-01', '2027-01-05'):
            for written, numeric in pairs:
                with self.subTest(day=day, text=written):
                    st, st2 = december_31_state(), december_31_state()
                    for item in (st, st2):
                        item['date'] = day
                    self.assertEqual(say(written, st=st)['reply'], say(numeric, st=st2)['reply'])

    def test_december_in_january_has_passed(self):
        st = january_state()
        st['date'] = '2027-01-01'
        self.assertEqual(say('e se eu receber 2500 até 5 de dezembro?', st=st)['reply'], 'Esse prazo (05/12/2026) já passou. Só simulação, nada lançado.')


def is_cadastro(result):
    return (result['draft'] or {}).get('intent') == 'cadastro' or (result['proposal'] or {}).get('kind') == 'workplace'


class CadastroWithADeadlineInTheSentenceTest(unittest.TestCase):
    """dados-r3-01: "cadastrar projeto Studio Exemplo 30 mil até 31/01" (ou "prazo 15/02", "entrega em janeiro") abre o cadastro de
    Studio Exemplo; nunca vira um lançamento de R$ 30.000,00 com um local de freelance."""

    def test_the_cadastro_opens(self):
        for words in ('até 31/01', 'prazo 15/02', 'entrega em janeiro'):
            with self.subTest(words=words):
                result = say(f'cadastrar projeto Studio Exemplo 30 mil {words}')
                self.assertTrue(is_cadastro(result), result['reply'])
                self.assertEqual((result['draft']['name'], result['draft']['category']), ('Studio Exemplo', 'project'))
                self.assertEqual(result['reply'], 'Paga por hora ou valor fixo por entrega?')

    def test_never_a_payment_card(self):
        result = say('cadastrar projeto Studio Exemplo 30 mil até 31/01', 'Central Freela Exemplo', 'Sim', 'Sim')
        self.assertNotEqual((result['proposal'] or {}).get('kind'), 'payment')

    def test_work_date_still_does_not_open_it(self):
        for text in ('cadastrar freela Bar Novo 200 ontem', 'cadastrar freela Bar Novo 200 31/01', 'cadastrar local Bar Novo 150 sexta'):
            with self.subTest(text=text):
                self.assertFalse(is_cadastro(say(text)))


class YesToTheFutureIntentQuestionTest(unittest.TestCase):
    """dados-r3-02: "Bar Exemplo 300 31/01" pergunta "É um pagamento que cai dia 31/01/2027 ou um trabalho agendado...?"; "sim" (ou
    "já") não escolhe nenhuma das duas e nunca vira um recebido de hoje: a pergunta se repete. Retrato de ``make_state``."""

    def test_yes_repeats_the_question(self):
        for first, when in (('Bar Exemplo 300 31/01', 'dia 31/01/2027'), ('Bar Exemplo 300 amanhã', 'amanhã')):
            for answer in ('Sim', 'sim', 'já'):
                with self.subTest(first=first, answer=answer):
                    result = say_make(first, answer)
                    self.assertIsNone(result['proposal'])
                    self.assertIn(f'É um pagamento que cai {when} ou um trabalho agendado para {when}?', result['reply'])
                    self.assertIsNone(result['draft'].get('intent'))

    def test_the_buttons_still_decide(self):
        self.assertIn('pagamento em 31/01/2027', say_make('Bar Exemplo 300 31/01', 'Vou receber dia 31/01/2027')['reply'])

    def test_with_a_past_date_yes_is_still_received(self):
        self.assertIn('é do trabalho de 13/12', say_make('Bar Exemplo 300 ontem', 'sim')['reply'])


class LikeWithAChangeSaidOtherwiseTest(unittest.TestCase):
    """dados-r3-06 e conversa-r3-03: "lança igual ao de sexta com dez a mais" (por extenso), "mais dez reais", "+ 50", "com acréscimo
    de 50", "com 50 de gorjeta", "com desconto de 20", "com 20 de desconto" e "o dobro" não copiam R$ 180,00 em silêncio nem usam o
    acréscimo como valor: o Rei copia a origem e pergunta o valor."""

    def test_the_value_is_asked(self):
        for words in ('com dez a mais', 'com cinquenta a mais', 'mais dez reais', '+ 50', 'com +50', 'com acréscimo de 50', 'com 50 de gorjeta',
                      'com desconto de 20', 'com 20 de desconto', 'o dobro', 'com cinquenta a menos'):
            with self.subTest(words=words):
                result = say(f'lança igual ao de sexta {words}')
                self.assertNotIn('com o valor que você disse', result['reply'])
                self.assertTrue(result['reply'].endswith('Qual o valor?'), result['reply'])
                self.assertEqual(result['draft']['source'], 'Bar Exemplo')
                self.assertIsNone(result['draft'].get('amount'))

    def test_never_reaches_a_card_with_the_old_value(self):
        result = say('lança igual ao de sexta com dez a mais', 'já recebi', 'hoje')
        self.assertNotIn('R$ 180,00', result['reply'])

    def test_plain_copy_and_said_value_still_work(self):
        self.assertIn('R$ 180,00', say('lança igual ao de sexta')['reply'])
        self.assertIn('com o valor que você disse', say('lança igual ao de sexta com 250')['reply'])


class SalaryNameEndsAtTheValueTest(unittest.TestCase):
    """dados-r3-07 e conversa-r3-02: "cadastrar salário Loja Sul 3500 no dia 5" (ou "desde janeiro", "a partir de 05/01", "em
    janeiro", "sempre dia 5", "vem/chega/deposita dia 5", "pagamento dia 5", "todo 5º dia útil") guarda o nome sem o valor nem a
    data, e o valor dito não é perguntado de novo."""

    def test_name_amount_and_day(self):
        for texts, name in ((('cadastrar salário Loja Sul 3500 no dia 5',), 'Loja Sul'),
                            (('cadastrar salário Loja Sul 3500 desde janeiro', '5'), 'Loja Sul'),
                            (('cadastrar salário Loja Sul 3500 a partir de 05/01', '5'), 'Loja Sul'),
                            (('cadastrar salário Loja Sul 3500 em janeiro', '5'), 'Loja Sul'),
                            (('cadastrar salário Loja Sul 3500 sempre dia 5',), 'Loja Sul'),
                            (('cadastrar salário Loja Zeta 3500 vem dia 5',), 'Loja Zeta'),
                            (('cadastrar salário Loja Zeta 3500 chega dia 5',), 'Loja Zeta'),
                            (('cadastrar salário Loja Zeta 3500 deposita dia 5',), 'Loja Zeta'),
                            (('cadastrar salário Loja Zeta 3500 pagamento dia 5',), 'Loja Zeta'),
                            (('cadastrar salário Loja Zeta 3500 todo 5º dia útil', '5'), 'Loja Zeta')):
            with self.subTest(texts=texts):
                proposal = say(*texts)['proposal'] or {}
                self.assertEqual((proposal.get('name'), proposal.get('amount'), proposal.get('pay_day')), (name, '3500.00', 5))

    def test_the_value_is_not_asked_again(self):
        for words in ('no dia 5', 'desde janeiro', 'em janeiro', 'sempre dia 5', 'vem dia 5', 'pagamento dia 5'):
            with self.subTest(words=words):
                self.assertNotEqual(say(f'cadastrar salário Loja Sul 3500 {words}')['reply'], 'Qual o valor do salário por mês?')

    def test_number_inside_the_name_still_goes_on(self):
        self.assertEqual(say('cadastrar salário Loja 2 Irmãos 3500 dia 5')['proposal']['name'], 'Loja 2 Irmãos')
        self.assertEqual(say('cadastrar salário Padaria 24 horas 3500 dia 5')['proposal']['name'], 'Padaria 24 horas')
        self.assertEqual(say('cadastrar freela Bar 100 Limites fixo 200', 'pular')['proposal']['name'], 'Bar 100 Limites')


class CadastroRefusingAFieldKeepsTheCadastroTest(unittest.TestCase):
    """conversa-r3-06: "não quero cadastrar prazo" (ou "não preciso cadastrar prazo, pode pular") pula o prazo; "não vou cadastrar
    valor, varia" e "não quero cadastrar o dia, varia" repetem a pergunta. Nenhuma delas apaga o cadastro."""

    def test_term_is_skipped(self):
        for words in ('não quero cadastrar prazo', 'não preciso cadastrar prazo, pode pular'):
            with self.subTest(words=words):
                proposal = say('cadastrar freela', 'Bar Zeta', 'Valor fixo por trabalho', '200', words)['proposal'] or {}
                self.assertEqual((proposal.get('kind'), proposal.get('name'), proposal.get('payment_days')), ('workplace', 'Bar Zeta', None))

    def test_other_fields_repeat_the_question(self):
        for texts, step in ((('cadastrar freela', 'Bar Zeta', 'Valor fixo por trabalho', 'não vou cadastrar valor, varia'), 'rate'),
                            (('cadastrar salário', 'Loja Zeta', '3500', 'não quero cadastrar o dia, varia'), 'pay_day')):
            with self.subTest(texts=texts):
                result = say(*texts)
                self.assertNotEqual(result['reply'], 'Tudo bem. Nada foi cadastrado.')
                self.assertEqual((result['draft']['name'], result['draft']['step']), (texts[1], step))

    def test_quitting_the_cadastro_still_works(self):
        for words in ('não quero mais esse cadastro', 'não quero mais cadastrar ninguém'):
            with self.subTest(words=words):
                self.assertEqual(say('cadastrar freela', 'Bar Zeta', 'Valor fixo por trabalho', '200', words)['reply'], 'Tudo bem. Nada foi cadastrado.')


class CadastroNaturalTermAnswersTest(unittest.TestCase):
    """conversa-r3-12: "não tem prazo", "sem prazo combinado" respondem "Tem prazo combinado para pagar?" como [Pular]; "trinta dias" e
    "dez dias" por extenso valem 30 e 10 dias."""

    def card_after(self, words):
        return say('cadastrar freela', 'Bar Zeta', 'Valor fixo por trabalho', '200', words)['proposal'] or {}

    def test_no_term(self):
        for words in ('não tem prazo', 'Não tem prazo.', 'sem prazo combinado', 'não tem prazo combinado'):
            with self.subTest(words=words):
                proposal = self.card_after(words)
                self.assertEqual((proposal.get('kind'), proposal.get('payment_days')), ('workplace', None))

    def test_spoken_days(self):
        for words, days in (('trinta dias', 30), ('dez dias', 10), ('vinte e cinco dias', 25), ('30 dias', 30)):
            with self.subTest(words=words):
                self.assertEqual(self.card_after(words).get('payment_days'), days)


class SalaryPhraseIsNotACompanyTest(unittest.TestCase):
    """conversa-r3-07 e conversa-r3-11: "recebi o salário sem desconto/sem atraso" não pergunta a empresa, e "pela manhã", "na data
    certa" e "com desconto" não viram a origem "Pela Manha", "Data Certa" ou "Desconto": vale a única origem de salário (Empresa
    Beta), como na 3.15.0 para "sem desconto"."""

    def test_the_single_salary_origin(self):
        for text in ('recebi o salario sem desconto 2500', 'recebi o salário sem atraso 2500', 'recebi 2500 de salario pela manha',
                     'recebi 2500 de salário pela manhã', 'recebi o salario na data certa 2500', 'recebi o salario com desconto 2500'):
            with self.subTest(text=text):
                result = say(text)
                self.assertEqual((result['proposal'] or {}).get('source'), 'Empresa Beta', result['reply'])
                self.assertIn('Usei Empresa Beta, única origem de salário', result['reply'])
        self.assertEqual(say('recebi o salario sem desconto')['draft']['source'], 'Empresa Beta')

    def test_a_new_name_before_the_phrase_stays_whole_and_alone(self):
        self.assertEqual(say('recebi 200 do Bar Novo pela manhã')['draft']['source'], 'Bar Novo')
        self.assertEqual((say('recebi o salario da Loja Nova 2500')['proposal'] or {}).get('source'), 'Loja Nova')


class CadastroQuotedNameIsNotCutTest(unittest.TestCase):
    """tela-r3-02: o nome recusado aparece inteiro entre aspas (o formulário aceita até 100 caracteres) ou cortado com "…", nunca
    cortado no meio sem aviso."""

    def test_long_name_is_quoted_whole(self):
        name = 'Não Me Toque Bar e Restaurante Familiar do Bairro Jardim das Flores Unidade Dois'
        reply = say('cadastrar freela', name)['reply']
        self.assertIn(f'“{name}” não parece um nome. Se o nome for esse mesmo, escreva de novo.', reply)

    def test_longer_than_the_form_gets_an_ellipsis(self):
        raw = 'não sei ainda o nome certo daquela empresa grande de eventos do centro da cidade que fica perto da praça principal'
        reply = say('cadastrar freela', raw)['reply']
        quoted = reply[reply.index('“') + 1:reply.index('”')]
        self.assertTrue(quoted.endswith('…'), quoted)
        self.assertLessEqual(len(quoted), 100)


if __name__ == '__main__':
    unittest.main()
