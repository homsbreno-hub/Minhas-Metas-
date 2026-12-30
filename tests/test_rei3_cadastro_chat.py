"""Rei 3 (3.16.0), fatia S1b: cadastro pelo Rei na conversa (pedido 5, D2, D3; docs/rei3/contratos.md, seções 3.1, 6.1 e 7.4).

O passo a passo vive no rascunho ``cadastro`` do ``chat_rules`` e termina num cartão kind 'workplace'. Nada é gravado aqui
(``interpret`` é puro): quem grava é o servidor, só no Confirmar. As conferências do nome, do valor, do prazo e do salário são da
S2 (``rei_cadastro``); enquanto o stub estiver no lugar, o ``chat_rules`` usa uma conferência mínima com os mesmos motivos e
textos. Os testes valem com o stub e com a S2 de verdade. Dados fictícios; data de referência 23/12/2026, como em
``tests/test_rei3_conversa.py``.
"""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import chat_rules  # noqa: E402
from test_rei3_conversa import state  # noqa: E402


def talk(*texts, st=None, draft=None):
    """Conversa em sequência, com o rascunho de uma resposta indo para a próxima; devolve todas as respostas."""
    st = st or state()
    results = []
    for text in texts:
        result = chat_rules.interpret(text, st, draft)
        draft = result['draft']
        results.append(result)
    return results


def last(*texts, st=None):
    return talk(*texts, st=st)[-1]


def labels(result):
    return [o['label'] for o in result['options']]


class StartTest(unittest.TestCase):
    """Pedido 5: o cadastro começa sem lançar valor, por qualquer um dos pedidos do dono."""

    def test_every_way_to_ask_starts_the_cadastro_without_a_card(self):
        for text in ('cadastrar empresa', 'nova empresa', 'novo cliente', 'novo local', 'quero cadastrar um cliente', 'Cadastrar empresa.',
                     'empresa nova', 'fazer um cadastro', 'como cadastro uma empresa?', 'quero cadastrar uma empresa nova'):
            with self.subTest(text=text):
                result = chat_rules.interpret(text, state(), None)
                self.assertIsNone(result['proposal'])
                self.assertEqual(result['draft']['intent'], 'cadastro')
                self.assertEqual(result['intent'], 'cadastro')
        asked = chat_rules.interpret('cadastrar empresa', state(), None)
        self.assertEqual(asked['reply'], 'Qual o tipo?')
        self.assertEqual(labels(asked), ['Freelance', 'Projeto', 'Salário'])
        self.assertEqual(chat_rules.interpret('novo local', state(), None)['reply'], 'Qual o nome do local?')

    def test_launches_and_other_records_are_never_a_cadastro(self):
        for text in ('recebi 200 da Central Freela Exemplo hoje', 'cadastrar um freela de 200', 'cadastrar recebimento de 200',
                     'cadastrar meta', 'lança 200 do Bar Exemplo', 'recebi 200 de um cliente novo', 'cadastrar um trabalho'):
            with self.subTest(text=text):
                result = chat_rules.interpret(text, state(), None)
                self.assertNotEqual((result['draft'] or {}).get('intent'), 'cadastro')
                self.assertNotEqual((result['proposal'] or {}).get('kind'), 'workplace')

    def test_empresa_nova_answers_the_name_question_of_a_launch_instead_of_starting_a_cadastro(self):
        asked = chat_rules.interpret('recebi 300', state(), None)
        typing = chat_rules.interpret('outra', state(), asked['draft'])
        named = chat_rules.interpret('Bar Exemplo Centro', state(), typing['draft'])
        self.assertIn('Já existe “Bar Exemplo”', named['reply'])
        answered = chat_rules.interpret('empresa nova', state(), named['draft'])
        self.assertNotEqual(answered['draft'].get('intent') if answered['draft'] else None, 'cadastro')
        self.assertEqual((answered['draft'] or {}).get('source'), 'Bar Exemplo Centro')

    def test_cadastrar_in_the_middle_of_a_launch_leaves_the_launch_aside(self):
        asked = chat_rules.interpret('recebi 300', state(), None)
        result = chat_rules.interpret('cadastrar empresa', state(), asked['draft'])
        self.assertEqual(result['draft']['intent'], 'cadastro')
        self.assertTrue(result['reply'].startswith('Deixei de lado o lançamento anterior, incompleto.'))


class FreelanceAndProjectTest(unittest.TestCase):
    """D2: tipo, nome, forma (por hora ou fixo), valor e prazo com [Pular]; o cartão é kind 'workplace' e nenhum valor é lançado."""

    def test_freelance_by_the_hour_with_term(self):
        steps = talk('cadastrar empresa', 'Freelance', 'Bar Exemplo Centro', 'por hora', '80', '15')
        self.assertEqual([r['reply'] for r in steps[1:5]], ['Qual o nome do local?', 'Paga por hora ou valor fixo por trabalho?',
                                                            'Qual o valor por hora?',
                                                            'Tem prazo combinado para pagar? Quantos dias depois do trabalho?'])
        self.assertEqual(labels(steps[2]), ['Por hora', 'Valor fixo por trabalho'])
        self.assertEqual(labels(steps[4]), ['No mesmo dia', 'Pular'])
        self.assertEqual(steps[-1]['proposal'], {'kind': 'workplace', 'category': 'freelance', 'name': 'Bar Exemplo Centro', 'mode': 'hourly',
                                                 'amount': '80.00', 'payment_days': 15, 'pay_day': None})
        self.assertIsNone(steps[-1]['draft'])
        self.assertIn('nenhum valor é lançado', steps[-1]['reply'])
        for result in steps[:-1]:
            self.assertIsNone(result['proposal'])

    def test_project_fixed_varies_and_same_day(self):
        result = last('novo cliente', 'Projeto', 'Agencia Nova Exemplo', 'Valor fixo por entrega', 'varia', 'no mesmo dia')
        self.assertEqual(result['proposal'], {'kind': 'workplace', 'category': 'project', 'name': 'Agencia Nova Exemplo', 'mode': 'fixed',
                                              'amount': '0.00', 'payment_days': 0, 'pay_day': None})
        asked = talk('novo cliente', 'Projeto', 'Agencia Nova Exemplo', 'valor fixo')[-1]
        self.assertEqual((asked['reply'], labels(asked)), ('Qual o valor fixo por entrega?', ['Varia a cada entrega']))

    def test_skip_term_leaves_it_empty(self):
        result = last('cadastrar empresa', 'freela', 'Padaria Exemplo', 'valor fixo', '150', 'pular')
        self.assertEqual((result['proposal']['amount'], result['proposal']['payment_days']), ('150.00', None))

    def test_hourly_rate_is_required_and_above_zero(self):
        for answer in ('0', 'varia', 'zero'):
            with self.subTest(answer=answer):
                result = last('cadastrar empresa', 'freela', 'Padaria Exemplo', 'por hora', answer)
                self.assertIsNone(result['proposal'])
                self.assertEqual(result['draft']['step'], 'rate')
                self.assertIn('maior que zero', result['reply'])

    def test_term_above_365_is_refused(self):
        result = last('cadastrar empresa', 'freela', 'Padaria Exemplo', 'valor fixo', '150', '366')
        self.assertIsNone(result['proposal'])
        self.assertEqual(result['draft']['step'], 'term')
        self.assertIn('365', result['reply'])

    def test_shortcut_skips_what_the_sentence_already_said(self):
        steps = talk('cadastrar o bar exemplo centro, freela, 80 por hora', 'pular')
        self.assertEqual(steps[0]['draft']['step'], 'term')
        self.assertEqual(steps[-1]['proposal'], {'kind': 'workplace', 'category': 'freelance', 'name': 'Bar Exemplo Centro', 'mode': 'hourly',
                                                 'amount': '80.00', 'payment_days': None, 'pay_day': None})

    def test_shortcut_never_guesses_the_form_from_a_bare_value(self):
        asked = chat_rules.interpret('cadastrar o bar exemplo centro, freela, valor 80, fixo ou hora', state(), None)
        self.assertEqual(asked['draft']['step'], 'mode')
        self.assertIsNone(asked['draft']['rate'])

    def test_no_commission_question(self):
        for result in talk('cadastrar empresa', 'freela', 'Padaria Exemplo', 'por hora', '80', '15'):
            self.assertNotIn('comiss', result['reply'].lower())


class SalaryTest(unittest.TestCase):
    """D3: o Rei guarda o valor e o dia do salário; nada de forma de pagamento, previsão ou lembrete."""

    def test_salary_value_and_day(self):
        steps = talk('nova empresa', 'Salário', 'Empresa Exemplo Ltda', '3000', 'dia 5')
        self.assertEqual([r['reply'] for r in steps[1:4]], ['Qual o nome da empresa?', 'Qual o valor do salário por mês?',
                                                            'Em que dia do mês costuma cair?'])
        self.assertEqual(labels(steps[2]), ['Varia'])
        self.assertEqual(steps[-1]['proposal'], {'kind': 'workplace', 'category': 'salary', 'name': 'Empresa Exemplo Ltda', 'mode': None,
                                                 'amount': '3000.00', 'payment_days': None, 'pay_day': 5})
        for result in steps:
            self.assertNotIn('por hora', result['reply'].lower())

    def test_salary_varies(self):
        result = last('cadastrar empresa', 'salario', 'Empresa Exemplo Ltda', 'varia', 'varia')
        self.assertEqual((result['proposal']['amount'], result['proposal']['pay_day']), ('0.00', None))

    def test_day_out_of_range_repeats_the_question(self):
        result = last('cadastrar empresa', 'salario', 'Empresa Exemplo Ltda', '3000', 'dia 32')
        self.assertIsNone(result['proposal'])
        self.assertEqual(result['draft']['step'], 'pay_day')

    def test_salary_shortcut(self):
        result = chat_rules.interpret('cadastrar salário da Empresa Exemplo Ltda, 3000, dia 5', state(), None)
        self.assertEqual(result['proposal'], {'kind': 'workplace', 'category': 'salary', 'name': 'Empresa Exemplo Ltda', 'mode': None,
                                              'amount': '3000.00', 'payment_days': None, 'pay_day': 5})


class NameChecksTest(unittest.TestCase):
    """Conferências do nome iguais às do formulário (C6 incluído): nada vira outro tipo em silêncio."""

    def test_same_type_already_registered_offers_launch_or_other_name(self):
        result = last('cadastrar empresa', 'freela', 'Bar Exemplo')
        self.assertIsNone(result['proposal'])
        self.assertIn('“Bar Exemplo” já está cadastrado', result['reply'])
        self.assertEqual(labels(result), ['Lançar trabalho', 'Outro nome'])
        self.assertEqual(result['options'][0]['value'], 'lançar trabalho de Bar Exemplo')
        other = chat_rules.interpret('outro nome', state(), result['draft'])
        self.assertEqual(other['reply'], 'Qual o nome do local?')
        launch = chat_rules.interpret(result['options'][0]['value'], state(), result['draft'])
        self.assertNotEqual((launch['draft'] or {}).get('intent'), 'cadastro')
        self.assertEqual((launch['draft'] or {}).get('source'), 'Bar Exemplo')
        self.assertTrue(launch['reply'].startswith('Deixei de lado o cadastro, incompleto.'))

    def test_other_type_in_the_register_is_refused_with_the_form_message(self):
        result = last('cadastrar empresa', 'Projeto', 'Bar Exemplo')
        self.assertIsNone(result['proposal'])
        self.assertIn('Já existe um cadastro chamado “Bar Exemplo”. Cada nome tem um tipo só; use outro nome.', result['reply'])
        self.assertEqual(result['draft']['step'], 'name')

    def test_name_only_in_history_as_salary_asks_and_never_becomes_freelance(self):
        asked = last('cadastrar empresa', 'freela', 'Empresa Beta')
        self.assertEqual(asked['reply'], '“Empresa Beta” aparece como salário. É a mesma?')
        self.assertEqual(labels(asked), ['Sim, é salário', 'Não, é outra'])
        same = chat_rules.interpret('sim, é a mesma', state(), asked['draft'])
        self.assertEqual((same['draft']['category'], same['draft']['step']), ('salary', 'salary_amount'))
        other = chat_rules.interpret('não, é outra', state(), asked['draft'])
        self.assertEqual(other['draft']['name'], None)
        self.assertIn('Use um nome diferente de “Empresa Beta”.', other['reply'])

    def test_empty_reserved_and_long_names_repeat_the_question(self):
        for answer, part in (('hoje', 'não serve como nome'), ('Outra empresa', 'não serve como nome'), ('x' * 101, '100 caracteres')):
            with self.subTest(answer=answer[:20]):
                result = last('cadastrar empresa', 'freela', answer)
                self.assertIsNone(result['proposal'])
                self.assertEqual((result['draft']['step'], result['draft']['name']), ('name', None))
                self.assertIn(part, result['reply'])

    def test_duplicate_open_card_is_not_repeated(self):
        st = state()
        st['pending_proposals'] = [{'id': 'p1', 'kind': 'workplace', 'category': 'freelance', 'name': 'Padaria Exemplo', 'status': 'pending'}]
        result = last('cadastrar empresa', 'freela', 'Padaria Exemplo', 'valor fixo', '150', 'pular', st=st)
        self.assertIsNone(result['proposal'])
        self.assertIn('Já existe um cartão aberto para esse cadastro', result['reply'])


class ConversationTest(unittest.TestCase):
    def test_give_up_back_and_aside(self):
        self.assertEqual(last('cadastrar empresa', 'freela', 'deixa pra lá')['reply'], 'Tudo bem. Nada foi cadastrado.')
        self.assertIsNone(last('cadastrar empresa', 'freela', 'deixa pra lá')['draft'])
        back = last('cadastrar empresa', 'freela', 'Padaria Exemplo', 'voltar')
        self.assertEqual((back['draft']['step'], back['draft']['name']), ('name', None))
        self.assertTrue(back['reply'].startswith('Voltei uma pergunta.'))
        aside = last('cadastrar empresa', 'freela', 'quanto falta?')
        self.assertTrue(aside['reply'].endswith('Seu cadastro continua. Qual o nome do local?'))
        self.assertEqual(aside['draft']['step'], 'name')

    def test_ordinal_picks_the_type_button(self):
        result = last('cadastrar empresa', 'o segundo')
        self.assertEqual((result['draft']['category'], result['reply']), ('project', 'Qual o nome do cliente?'))

    def test_three_misses_stop_without_writing(self):
        result = last('cadastrar empresa', 'xyz', 'abc', 'qwe')
        self.assertIsNone(result['draft'])
        self.assertIn('Nada foi gravado', result['reply'])

    def test_interpret_is_pure_and_the_draft_is_small(self):
        st = state()
        before = copy.deepcopy(st)
        draft = None
        for text in ('cadastrar o bar exemplo centro, freela, 80 por hora', '15'):
            frozen = copy.deepcopy(draft)
            result = chat_rules.interpret(text, st, draft)
            self.assertEqual(draft, frozen)
            draft = result['draft']
            if draft:
                self.assertLess(len(str(draft)), 1800)
        self.assertEqual(st, before)

    def test_old_or_broken_cadastro_drafts_are_ignored(self):
        broken = {**chat_rules._cadastro_new(state()), 'step': 'nada'}
        self.assertIsNone(chat_rules._valid_draft(broken, state()))
        other_day = {**chat_rules._cadastro_new(state()), 'day': '2026-12-22'}
        self.assertIsNone(chat_rules._valid_draft(other_day, state()))

    def test_workplace_cards_pass_the_interpret_filter(self):
        self.assertIn('workplace', chat_rules.PROPOSAL_KINDS)


class OutraNoPassoAPassoTest(unittest.TestCase):
    """Pedido 1 no passo a passo: "Outra empresa"/"Outro cliente" e as etapas de forma e valor do cliente novo."""

    def test_guided_new_place_keeps_the_mode_and_rate_steps_of_today(self):
        """O passo a passo de um lançamento com cliente novo segue com as etapas de forma e valor de hoje (contrato 3.1, P1); o
        prazo combinado (D2) fica no cadastro pelo Rei e no lançamento escrito, sem mudar o passo a passo do PR #34/#45."""
        steps = talk('fazer um registro', 'Freelance', 'Outra empresa', 'Padaria Exemplo', 'por hora', '40', 'Já recebi', 'R$ 120', 'hoje',
                     'sem descrição')
        self.assertEqual(steps[5]['reply'], 'Qual a situação desse valor?')
        self.assertEqual(steps[-1]['proposal']['new_workplace'], {'mode': 'hourly', 'amount': '40.00'})

    def test_guided_project_says_other_client(self):
        st = state()
        asked = last('fazer um registro', 'Projeto', st=st)
        self.assertEqual(asked['options'][-1]['label'], 'Outro cliente')
        typing = chat_rules.interpret('Outro cliente', st, asked['draft'])
        self.assertEqual(typing['reply'], 'Qual o nome do cliente?')

    def test_registered_place_is_never_asked_the_term(self):
        steps = talk('fazer um registro', 'Freelance', 'Bar Exemplo', 'valor fixo')
        self.assertNotIn('prazo', steps[-1]['reply'])


if __name__ == '__main__':
    unittest.main()
