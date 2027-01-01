"""Rei 3 (3.16.0): achados confirmados da quinta revisão (rodada 2 da correção, 31/12/2026), um bloco por achado.

Cada classe trava um achado do registro de erros (``docs/registro-de-erros.md``). Dados fictícios; a conversa usa o retrato de
``tests/test_rei3_conversa.state()`` (23/12/2026), salvo quando o bloco diz outro.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import chat_rules  # noqa: E402,F401
from test_rei3_conversa import say, state  # noqa: E402
from test_chat_rules import make_state  # noqa: E402
from test_rei3_revisao import say as say_make  # noqa: E402


def card(*texts, st=None):
    """Cartão de cadastro ao fim da conversa (ou o rascunho, se ainda não houver cartão)."""
    result = say(*texts, st=st)
    return result['proposal'] or result['draft'] or {}


def is_cadastro(result):
    return (result['draft'] or {}).get('intent') == 'cadastro' or (result['proposal'] or {}).get('kind') == 'workplace'


class CadastroWorkDateIsNotNameTest(unittest.TestCase):
    """dados-r2-01: "cadastrar freela <nome novo> 200 ontem" não põe o valor nem a data no nome; a frase fala de um trabalho e
    não abre o cadastro pelo caminho do nome novo."""

    def test_work_date_does_not_open_the_cadastro(self):
        for text in ('cadastrar freela Bar Novo 200 ontem', 'cadastrar freela Bar Novo 200 hoje', 'cadastrar local Bar Novo 150 sexta'):
            with self.subTest(text=text):
                result = say(text)
                self.assertFalse(is_cadastro(result), result['reply'])
                self.assertIsNone(result['proposal'])

    def test_steps_never_reach_a_card_with_the_date_in_the_name(self):
        for texts in (('cadastrar freela Bar Novo 200 ontem', 'Valor fixo', '200', 'pular'),
                      ('cadastrar freela Bar Novo 200 hoje', 'Valor fixo', '200', 'pular'),
                      ('cadastrar local Bar Novo 150 sexta', 'Valor fixo', '150', 'pular')):
            with self.subTest(texts=texts):
                proposal = say(*texts)['proposal'] or {}
                self.assertFalse(re.search(r'\d|ontem|hoje|sexta', proposal.get('name') or '', re.I), proposal)

    def test_with_the_form_the_name_stops_before_the_number(self):
        self.assertEqual(say('cadastrar freela Bar Novo 200 hoje fixo')['draft']['name'], 'Bar Novo')

    def test_number_inside_the_name_still_goes_on(self):
        self.assertEqual(say('cadastrar salário Loja 2 Irmãos 3500 dia 5')['proposal']['name'], 'Loja 2 Irmãos')
        self.assertEqual(say('cadastrar projeto Studio Exemplo 30 mil')['draft']['name'], 'Studio Exemplo')


class CadastroLaunchWordIsNotNameTest(unittest.TestCase):
    """conversa-r2-02: "cadastrar uma diária de 150", "cadastrar gorjeta 50" e parecidas são valor, não o cadastro de uma empresa
    chamada "Diaria" ou "Gorjeta"; o caminho do nome novo exige algo que pareça nome."""

    def test_launch_words_do_not_open_the_cadastro(self):
        for text in ('cadastrar uma diaria de 150', 'cadastrar gorjeta 50', 'cadastrar um extra de 100', 'cadastrar freela extra 120',
                     'cadastrar freela da festa 300', 'cadastrar comissão 80', 'cadastrar renda 500', 'cadastrar entrada 200',
                     'cadastrar Entrada 200', 'cadastrar freela Extra 120'):
            with self.subTest(text=text):
                result = say(text)
                self.assertFalse(is_cadastro(result), result['reply'])

    def test_steps_never_reach_a_card(self):
        self.assertIsNone(say('cadastrar uma diaria de 150', 'Freelance', 'Valor fixo por trabalho', '150', 'pular')['proposal'])

    def test_a_name_still_opens_the_cadastro(self):
        for text, name in (('cadastrar projeto Studio Exemplo 30 mil', 'Studio Exemplo'), ('cadastrar freela Zeta 200', 'Zeta'),
                           ('cadastrar freela bar zeta 200', 'bar zeta')):
            with self.subTest(text=text):
                draft = say(text)['draft']
                self.assertEqual((draft['intent'], draft['name'].lower()), ('cadastro', name.lower()))


class SalaryAdjectiveKeepsTheSingleOriginTest(unittest.TestCase):
    """dados-r2-02 e conversa-r2-10: palavra comum depois de "salário" ou "projeto" ("cheio", "integral", "hj", "entregue") não é
    nome desconhecido; a única origem do tipo no histórico continua valendo. Nome de verdade ainda faz o Rei perguntar."""

    def test_with_value_uses_the_single_origin(self):
        for text, source in (('recebi o salário cheio 2500', 'Empresa Beta'), ('recebi o salário integral 2500', 'Empresa Beta'),
                             ('recebi o salário líquido 2500', 'Empresa Beta'), ('recebi o salário completo 2500', 'Empresa Beta'),
                             ('recebi 2500 salario desse mes', 'Empresa Beta'), ('recebi 2500 salario atual', 'Empresa Beta'),
                             ('recebi 2500 salario base', 'Empresa Beta'), ('recebi 2500 salario bruto', 'Empresa Beta'),
                             ('recebi 2500 salario finalmente', 'Empresa Beta'), ('recebi 1200 projeto entregue', 'Agencia Sigma')):
            with self.subTest(text=text):
                result = say(text)
                self.assertIn(f'Usei {source}, única origem de', result['reply'])
                self.assertFalse((result['draft'] or {}).get('named_unknown'))

    def test_without_value_uses_the_single_origin(self):
        for text in ('recebi salario hj', 'recebi meu salário completo', 'recebi o salário integral', 'recebi o salario normal',
                     'recebi salário referente a dezembro', 'recebi o salario quinto dia util'):
            with self.subTest(text=text):
                result = say(text)
                self.assertEqual(result['draft']['source'], 'Empresa Beta')
                self.assertTrue(result['reply'].startswith('Anotei: Empresa Beta'), result['reply'])

    def test_a_real_name_still_asks(self):
        for text in ('recebi 30 mil projeto Studio Exemplo', 'recebi 30 mil projeto studio exemplo', 'recebi o salário da empresa exemplo',
                     'recebi 2500 salario loja nova'):
            with self.subTest(text=text):
                result = say(text)
                self.assertIsNone(result['proposal'])
                self.assertIsNone(result['draft'].get('source'))
                self.assertNotIn('Agencia Sigma', result['reply'])
                self.assertNotIn('Empresa Beta', result['reply'])


class LaunchVerbInsideAnAnswerKeepsTheCadastroTest(unittest.TestCase):
    """conversa-r2-01: nas etapas de forma, valor, prazo e dia, uma resposta com verbo de lançamento ("recebi no mesmo dia", "me
    pagaram no dia 5") não deixa o cadastro de lado nem cria a origem "Mesmo"; a pergunta se repete ou a resposta vale."""

    def test_answers_keep_the_cadastro(self):
        for texts in (('cadastrar freela', 'Bar Zeta', 'Valor fixo por trabalho', '200', 'recebi no mesmo dia'),
                      ('cadastrar salário', 'Loja Zeta', '3000', 'me pagaram no dia 5'),
                      ('cadastrar freela', 'Bar Zeta', 'por hora', 'recebi 50 a hora'),
                      ('cadastrar salário', 'Loja Zeta', 'recebi 3500 no mês passado'),
                      ('cadastrar salário', 'Loja Zeta', 'entrou 3500 no mês')):
            with self.subTest(texts=texts):
                result = say(*texts)
                self.assertNotIn('Deixei de lado o cadastro', result['reply'])
                self.assertEqual(result['draft']['intent'], 'cadastro')
                self.assertEqual(result['draft']['name'], texts[1])
                self.assertIsNone(result['draft'].get('source'))
                self.assertIsNone(result['proposal'])

    def test_the_cadastro_goes_on_to_the_card(self):
        proposal = say('cadastrar freela', 'Bar Zeta', 'Valor fixo por trabalho', '200', 'recebi no mesmo dia', 'no mesmo dia')['proposal']
        self.assertEqual((proposal['name'], proposal['amount'], proposal['payment_days']), ('Bar Zeta', '200.00', 0))

    def test_launch_with_a_known_place_still_leaves(self):
        result = say('cadastrar freela', 'Bar Zeta', 'por hora', 'recebi 200 do bar exemplo hoje')
        self.assertTrue(result['reply'].startswith('Deixei de lado o cadastro, incompleto.'), result['reply'])
        self.assertTrue(say('cadastrar freela', 'fiz um freela no bar exemplo ontem')['reply'].startswith('Deixei de lado o cadastro'))


class CadastroNameStartingWithAVerbTest(unittest.TestCase):
    """dados-r2-05: nome que começa por "Caiu", "Fiz" ou "Entrou" tem saída no chat: sem ligação de lançamento depois do verbo, o
    nome vale direto; com ligação ("Caiu do Céu"), o Rei pergunta uma vez e aceita o nome repetido."""

    def test_verb_without_a_launch_link_is_a_name(self):
        for name in ('Fiz Eventos', 'Entrou Bar', 'Caiu Bem Lanches'):
            with self.subTest(name=name):
                self.assertEqual(say('cadastrar freela', name)['draft']['name'], name)

    def test_repeated_name_is_accepted(self):
        for before in (('cadastrar empresa', 'Freelance', 'Caiu do Céu'), ('cadastrar local Caiu do Céu',), ('cadastrar freela', 'Caiu do Céu')):
            with self.subTest(before=before):
                asked = say(*before)
                self.assertIn('parece um lançamento, não um nome. Se o nome for esse mesmo, escreva de novo.', asked['reply'])
                self.assertIsNone(asked['draft']['name'])
                result = say(*before, 'Caiu do Céu')
                self.assertEqual(result['draft']['name'], 'Caiu do Céu')
                self.assertEqual(result['reply'], 'Paga por hora ou valor fixo por trabalho?')

    def test_card_after_the_repeated_name(self):
        proposal = say('cadastrar freela', 'Caiu do Céu', 'caiu do céu', 'por hora', '50', 'pular')['proposal']
        self.assertEqual((proposal['name'], proposal['mode'], proposal['amount']), ('Caiu do Céu', 'hourly', '50.00'))

    def test_launch_sentences_are_still_refused(self):
        self.assertIn('parece um lançamento, não um nome', say('cadastrar freela', 'recebi')['reply'])
        self.assertNotIn('escreva de novo', say('cadastrar freela', 'recebi')['reply'])
        self.assertIsNone(say('cadastrar freela', 'recebi', 'recebi')['draft']['name'])
        self.assertIsNone(say('cadastrar freela', 'Caiu do Céu', 'Entrou da Loja')['draft']['name'])


class OtherCompanyNameStartingWithANumberTest(unittest.TestCase):
    """conversa-r2-03: nome que começa por número depois de "Outra empresa" ("2 Irmãos Bar") é aceito inteiro e não troca o valor já
    anotado; só um número sozinho ou marcado (R$, reais) troca o valor."""

    def test_number_at_the_start_keeps_the_amount(self):
        for texts, amount in ((('recebi 40 hoje', 'Outra empresa', '2 Irmãos Bar'), '40.00'), (('recebi 40 hoje', 'outra', '3 Corações Lanches'), '40.00'),
                              (('agendar 200 para 10/01', 'outra', '2 Irmãos'), '200.00')):
            with self.subTest(texts=texts):
                result = say(*texts)
                self.assertIn(f'Primeira vez que vejo “{texts[-1]}”', result['reply'])
                self.assertEqual((result['draft']['source'], result['draft']['amount']), (texts[-1], amount))

    def test_card_keeps_forty(self):
        proposal = say('recebi 40 hoje', 'outra', '2 Irmãos Bar', 'Freelance', 'valor fixo', 'o primeiro', 'pular')['proposal']
        self.assertEqual((proposal['source'], proposal['amounts'], proposal['new_workplace']),
                         ('2 Irmãos Bar', ['40.00'], {'mode': 'fixed', 'amount': '40.00'}))

    def test_a_number_alone_or_marked_still_changes_the_amount(self):
        for answer, amount in (('50', '50.00'), ('50 reais', '50.00'), ('R$ 50', '50.00')):
            with self.subTest(answer=answer):
                self.assertEqual(say('recebi 40 hoje', 'outra', answer)['draft']['amount'], amount)


class CadastroOtherAndNewPrefixTest(unittest.TestCase):
    """conversa-r2-04: "outro local", "outra empresa" e "mais um local" saem do nome; "Nova"/"Novo" depois do substantivo ou do tipo
    ficam no nome ("Nova Era Eventos", "Novo Sabor")."""

    def name(self, draft):
        return draft.get('name') or draft.get('typed_name')

    def test_other_and_one_more_leave_the_name(self):
        for text, name, category in (('cadastrar outro local Bar Exemplo Sul', 'Bar Exemplo Sul', 'freelance'),
                                     ('cadastrar outra empresa Bar Sul', 'Bar Sul', None),
                                     ('cadastra mais um local Bar Sul', 'Bar Sul', 'freelance'),
                                     ('cadastrar nova empresa Bar Sul', 'Bar Sul', None),
                                     ('cadastrar empresa nova Bar Sul', 'Bar Sul', None)):
            with self.subTest(text=text):
                draft = say(text)['draft']
                self.assertEqual((self.name(draft), draft['category']), (name, category))

    def test_new_after_the_noun_or_type_stays_in_the_name(self):
        self.assertEqual(self.name(say('cadastrar empresa Nova Era Eventos')['draft']), 'Nova Era Eventos')
        self.assertEqual(self.name(say('cadastrar freela Novo Sabor 80 por hora')['draft']), 'Novo Sabor')

    def test_card(self):
        proposal = say('cadastrar outro local Bar Exemplo Sul', 'Por hora', '50', 'pular')['proposal']
        self.assertEqual((proposal['name'], proposal['category'], proposal['mode'], proposal['amount']), ('Bar Exemplo Sul', 'freelance', 'hourly', '50.00'))


class CadastroPayVerbEndsTheNameTest(unittest.TestCase):
    """conversa-r2-05: "3500 cai todo dia 5", "3500 pago dia 5" e "de 3500 todo quinto dia útil" não põem o valor no nome do salário
    nem perdem o valor."""

    def test_name_and_amount(self):
        for texts, day in ((('cadastrar salário Loja Exemplo 3500 cai todo dia 5',), 5), (('cadastrar salário Loja Exemplo 3500 pago dia 5',), 5),
                           (('cadastrar salário Loja Exemplo de 3500 todo quinto dia útil', '5'), 5),
                           (('cadastrar salário Loja Exemplo 3500 que cai dia 5',), 5)):
            with self.subTest(texts=texts):
                proposal = say(*texts)['proposal'] or {}
                self.assertEqual((proposal.get('name'), proposal.get('amount'), proposal.get('pay_day')), ('Loja Exemplo', '3500.00', day))

    def test_number_inside_the_name_still_goes_on(self):
        self.assertEqual(say('cadastrar salário Loja 2 Irmãos 3500 dia 5')['proposal']['name'], 'Loja 2 Irmãos')


class SimulationWrittenDayDeadlineTest(unittest.TestCase):
    """conversa-r2-06: "até 20 de dezembro" em 23/12 é um prazo que já passou (não 20/12 do ano seguinte), e "até 10 de jan" ou
    "até 1º de janeiro" avisam que a meta de dezembro só conta o que entrar até 31/12, como "até 10/01"."""

    def test_past_day_of_this_month(self):
        self.assertEqual(say('e se eu quiser 5 mil até 20 de dezembro?')['reply'], say('e se eu quiser 5 mil até 20/12?')['reply'])
        self.assertEqual(say('e se eu receber 2500 até 5 de dezembro?')['reply'], 'Esse prazo (05/12/2026) já passou. Só simulação, nada lançado.')

    def test_short_month_and_first_day(self):
        for text, numeric in (('e se eu receber 2500 até dia 10 de jan?', 'e se eu receber 2500 até dia 10/01?'),
                              ('e se eu receber 2500 até 1º de janeiro?', 'e se eu receber 2500 até 01/01?'),
                              ('e se eu receber 2500 até 1o de jan?', 'e se eu receber 2500 até 01/01?')):
            with self.subTest(text=text):
                reply = say(text)['reply']
                self.assertEqual(reply, say(numeric)['reply'])
                self.assertIn('na meta de dezembro só conta o que entrar até 31/12', reply)


def december_31_state():
    """Retrato de 31/12/2026 com a forma da base fictícia do dono: meta geral de R$ 30.000,00 com prazo em 31/12/2026 e R$ 11.330,00
    recebidos (faltam R$ 18.670,00, soma à mão); meta de dezembro de R$ 3.500,00 com R$ 1.000,00 recebidos (faltam R$ 2.500,00)."""
    st = make_state()
    st.update(date='2026-12-31', month='2026-12', month_end='2026-12-31', deadline='2026-12-31', goal_cents=3000000, received_cents=1133000,
              pending_cents=0, mapped_cents=1133000, gap_cents=1867000, cash_gap_cents=1867000, goal_days_remaining=0,
              monthly_target_cents=350000, monthly_received_cents=100000, monthly_pending_cents=0, monthly_gap_cents=250000,
              monthly_goals={'2026-12': 350000})
    return st


class SimulationOnAnExactDayTest(unittest.TestCase):
    """dados-r2-04: em 31/12, "e se eu receber 500 amanhã?" (ou "dia 02/01", "sexta", "em 01/01") não abate nada da meta de dezembro
    nem da meta geral, que terminam hoje."""

    def test_next_year_day_comes_off_nothing(self):
        for text, day in (('e se eu receber 500 amanhã?', '01/01/2027'), ('e se eu receber 500 dia 02/01?', '02/01/2027'),
                          ('e se eu receber 500 sexta?', '01/01/2027'), ('e se eu receber 500 em 01/01?', '01/01/2027'),
                          ('e se eu fizer 3 turnos de 200 amanhã?', '01/01/2027')):
            with self.subTest(text=text):
                reply = say(text, st=december_31_state())['reply']
                self.assertIn(f'em {day} não mexem na meta de dezembro, que continua com R$ 2.500,00 faltando só com o recebido', reply)
                self.assertIn('Também ficam fora da meta geral, que vai até 31/12/2026.', reply)
                self.assertNotIn('R$ 18.170,00', reply)  # 18.670 - 500: nunca abatido
                self.assertNotIn('R$ 2.000,00', reply)   # 2.500 - 500: nunca abatido

    def test_today_still_counts(self):
        reply = say('e se eu receber 500 hoje?', st=december_31_state())['reply']
        self.assertIn('faltariam R$ 2.000,00 no mês; faltariam R$ 18.170,00 na meta geral', reply)  # 2500-500 e 18670-500

    def test_day_inside_the_month_is_the_usual_count(self):
        self.assertEqual(say('e se eu receber 500 amanhã?')['reply'], say('e se eu receber 500?')['reply'])


class SimulationCompoundCountTest(unittest.TestCase):
    """conversa-r2-07: quantidade composta por extenso ("vinte e dois") conta inteira, e "10x 200", "dez vezes 200" e "dez turnos a
    200" multiplicam. Retrato de ``test_chat_rules.make_state``: meta do mês R$ 3.000,00, recebido R$ 570,00 (somas à mão)."""

    def test_compound_written_count(self):
        for text, total in (('e se eu fizer vinte e dois turnos de 100?', 'R$ 2.200,00'), ('e se eu fizer trinta e cinco turnos de 100?', 'R$ 3.500,00')):
            with self.subTest(text=text):
                self.assertIn(f'com mais {total}', say_make(text)['reply'])
        self.assertEqual(say_make('e se eu fizer vinte e dois turnos de 100?')['reply'], say_make('e se eu fizer 22 turnos de 100?')['reply'])

    def test_times_and_each(self):
        expected = say_make('e se eu fizer 10 turnos de 200?')['reply']
        self.assertIn('com mais R$ 2.000,00, faltariam R$ 430,00 no mês só com o recebido', expected)  # 3000-570-2000
        for text in ('e se eu fizer 10x 200?', 'e se eu fizer 10 x 200?', 'e se eu fizer dez vezes 200?', 'e se eu fizer dez turnos a 200?'):
            with self.subTest(text=text):
                self.assertEqual(say_make(text)['reply'], expected)

    def test_launch_hint(self):
        for text, hint in (('fiz vinte e dois turnos de 100 no bar exemplo', 'Se forem 22 × R$ 100,00, responda R$ 2.200,00'),
                           ('fiz 10x 200 no bar exemplo', 'Se forem 10 × R$ 200,00, responda R$ 2.000,00'),
                           ('fiz dez turnos a 200 no bar exemplo', 'Se forem 10 × R$ 200,00, responda R$ 2.000,00')):
            with self.subTest(text=text):
                result = say_make(text)
                self.assertIn(hint, result['reply'])
                self.assertIsNone(result['proposal'])


class SpokenCountIsNotACompanyTest(unittest.TestCase):
    """conversa-r2-09: "recebi 600 de dois freelas" não cria a empresa "Dois Freelas"; vale o mesmo de "de 3 turnos"."""

    def test_spoken_count_asks_the_company(self):
        expected = say('recebi 600 de 3 turnos')['reply']
        self.assertEqual(expected, 'Anotei: R$ 600,00. De qual empresa?')
        for text in ('recebi 600 de dois freelas', 'recebi 600 de tres turnos', 'recebi 600 de duas diárias', 'recebi 600 de duas diarias'):
            with self.subTest(text=text):
                result = say(text)
                self.assertEqual(result['reply'], expected)
                self.assertIsNone(result['draft'].get('source'))

    def test_with_a_place_the_place_is_the_source(self):
        self.assertEqual(say('recebi 600 de dois freelas na Pizzaria X')['draft']['source'], 'Pizzaria X')

    def test_name_with_a_number_word_is_still_a_name(self):
        self.assertEqual(say('recebi 600 do Bar Dois Irmãos')['draft']['source'], 'Bar Dois Irmãos')


class LikeWithExtraOrCountTest(unittest.TestCase):
    """conversa-r2-08: "lança igual ao de sexta com 10 a mais" ou "mais 50" não copiam com R$ 10,00 ou R$ 50,00; o Rei pergunta o
    valor. "com 3 turnos de 200" dá a mesma dica de valor de cada um do lançamento comum."""

    def test_extra_asks_the_value(self):
        for text in ('lança igual ao de sexta com 10 a mais', 'lança igual ao de sexta mais 50', 'lança igual ao de sexta com 20 a menos'):
            with self.subTest(text=text):
                result = say(text)
                self.assertNotIn('com o valor que você disse', result['reply'])
                self.assertTrue(result['reply'].endswith('Qual o valor?'), result['reply'])
                self.assertEqual(result['draft']['source'], 'Bar Exemplo')
                self.assertIsNone(result['draft'].get('amount'))

    def test_count_gives_the_total_hint(self):
        result = say('lança igual ao de sexta com 3 turnos de 200')
        self.assertIn('R$ 200,00 parece ser o valor de cada um', result['reply'])
        self.assertIn('Se forem 3 × R$ 200,00, responda R$ 600,00', result['reply'])
        self.assertIsNone(result['draft'].get('amount'))

    def test_answered_value_goes_on(self):
        result = say('lança igual ao de sexta com 10 a mais', '190')
        self.assertEqual((result['draft']['source'], result['draft']['amount']), ('Bar Exemplo', '190.00'))
        self.assertIsNone(result['proposal'])

    def test_plain_said_value_still_works(self):
        self.assertIn('com o valor que você disse', say('lança igual ao de sexta com 250')['reply'])


class CadastroQuitSaidOtherwiseTest(unittest.TestCase):
    """conversa-r2-11: "não quero mais esse cadastro", "não quero mais cadastrar ninguém", "deixa para depois", "outra hora" e
    "desiste" encerram o cadastro; "não sugerir mais esse local" (o texto do botão da D13) nunca vira nome."""

    def test_quit_sentences(self):
        for words in ('não quero mais esse cadastro', 'não quero fazer esse cadastro', 'não quero mais cadastrar ninguém',
                      'não quero mais cadastrar esse local', 'deixa para depois', 'outra hora', 'desiste'):
            for before in (('cadastrar freela',), ('cadastrar empresa', 'Freelance')):
                with self.subTest(words=words, before=before):
                    result = say(*before, words)
                    self.assertEqual((result['reply'], result['draft'], result['proposal']), ('Tudo bem. Nada foi cadastrado.', None, None))

    def test_quit_with_cadastro_in_a_later_step(self):
        result = say('cadastrar freela', 'Bar Zeta', 'por hora', 'não quero mais esse cadastro')
        self.assertEqual((result['reply'], result['draft']), ('Tudo bem. Nada foi cadastrado.', None))

    def test_button_text_is_never_a_name(self):
        for times in (1, 2):
            with self.subTest(times=times):
                result = say('cadastrar freela', *['não sugerir mais esse local'] * times)
                self.assertIn('não parece um nome', result['reply'])
                self.assertIsNone(result['draft']['name'])

    def test_other_name_with_nao_is_accepted_when_repeated(self):
        self.assertIsNone(say('cadastrar freela', 'Não Me Toque Bar')['draft']['name'])
        self.assertEqual(say('cadastrar freela', 'Não Me Toque Bar', 'Não Me Toque Bar')['draft']['name'], 'Não Me Toque Bar')


if __name__ == '__main__':
    unittest.main()
