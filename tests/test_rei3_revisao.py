"""Rei 3 (3.16.0): achados confirmados da terceira revisão (30/12/2026), um bloco por achado.

Cada classe trava um achado do registro de erros (``docs/registro-de-erros.md``). Dados fictícios; a conversa usa o retrato de
``tests/test_rei3_conversa.state()`` (23/12/2026) e o servidor usa ``Rei3Case`` (rotas de verdade e relógio fixado).
"""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import chat_rules  # noqa: E402
import rei_cadastro  # noqa: E402
import rei_names  # noqa: E402
from test_chat_rules import row  # noqa: E402
from test_rei2_revisao_linguagem import pending_card_state  # noqa: E402
from test_rei3_conversa import PRINT, labels, like_rows, say, state  # noqa: E402
from test_rei3_dados import Rei3Case  # noqa: E402

SALARY = {'key': 'empresa exemplo sa', 'name': 'Empresa Exemplo SA', 'amount_cents': 350000, 'pay_day': 5}


def with_salary(salary=SALARY):
    st = state()
    st['salary_sources'] = [dict(salary)]
    return st


class SavedSalaryIsAKnownNameTest(unittest.TestCase):
    """dados-01: o salário guardado pelo Rei é um nome conhecido, de tipo salário, em todos os caminhos do chat."""

    def test_written_freelance_with_the_salary_name_asks_instead_of_new(self):
        for texts in ((PRINT, 'outra', 'Empresa Exemplo SA'), ('fiz um freela de 200 na Empresa Exemplo SA hoje',)):
            with self.subTest(texts=texts):
                result = say(*texts, st=with_salary())
                self.assertNotIn('é nova', result['reply'])
                self.assertIn('Empresa Exemplo SA', result['reply'])
                self.assertIn('salário', result['reply'].lower())
                self.assertIsNone(result['proposal'])

    def test_free_sentence_uses_the_saved_salary_type(self):
        result = say('recebi 3500 da Empresa Exemplo SA hoje', st=with_salary())
        self.assertNotIn('Primeira vez que vejo', result['reply'])
        self.assertEqual((result['proposal'] or {}).get('income_category'), 'salary', result['reply'])
        self.assertNotIn('new_workplace', result['proposal'])

    def test_guided_freelance_refuses_the_salary_name(self):
        result = say('fazer um registro', 'Freelance', 'outra', 'Empresa Exemplo SA', st=with_salary())
        self.assertNotIn('é nova', result['reply'])
        self.assertIn('salário', result['reply'].lower())

    def test_salary_sentence_finds_the_saved_salary_even_with_a_type_word_in_the_name(self):
        """Pendência da integração: "recebi o salário da empresa salário exemplo" acha o salário guardado e oferece o valor (D3)."""
        st = with_salary({'key': 'empresa salario exemplo', 'name': 'Empresa Salário Exemplo', 'amount_cents': 280000, 'pay_day': 5})
        result = say('recebi o salário da empresa salário exemplo', st=st)
        self.assertEqual(result['draft'].get('source'), 'Empresa Salário Exemplo', result['reply'])
        self.assertEqual(labels(result)[0], 'R$ 2.800,00 (cadastro)')


class SalaryNameOnTheServerTest(Rei3Case):
    """dados-01: o servidor recusa cadastrar como cliente o nome de um salário guardado ativo (formulário e lançamento)."""

    def setUp(self):
        super().setUp()
        self.apply(self.propose({'kind': 'workplace', 'category': 'salary', 'name': 'Empresa Exemplo SA', 'mode': None,
                                 'amount': '3500.00', 'payment_days': None, 'pay_day': 5}))

    def test_form_refuses_the_salary_name(self):
        before = self.table('workplaces')
        status, body = self.post('/api/workplaces', {'name': 'empresa exemplo sa', 'mode': 'fixed', 'amount': '200', 'category': 'freelance'})
        self.assertEqual(status, 400, body)
        self.assertIn('Cada nome tem um tipo só', body['error'])
        self.assertEqual(self.table('workplaces'), before)

    def test_payment_with_new_workplace_refuses_the_salary_name(self):
        before = (self.table('workplaces'), self.table('ledger'))
        status, body = self.post('/api/propose', {'kind': 'payment', 'source': 'Empresa Exemplo SA', 'amounts': ['200.00'], 'date': self.today(),
                                                  'income_category': 'freelance', 'new_workplace': {'mode': 'fixed', 'amount': '200.00'},
                                                  'label': 'Freela fictício', 'request_key': 'k-salario-nome'})
        self.assertEqual(status, 400, body)
        self.assertIn('Cada nome tem um tipo só', body['error'])
        self.assertEqual((self.table('workplaces'), self.table('ledger')), before)

    def test_removed_salary_frees_the_name(self):
        key = 'empresa exemplo sa'
        self.ok('/api/salary-source', {'action': 'remove', 'key': key, 'request_key': 'k-remove'})
        status, body = self.post('/api/workplaces', {'name': 'Empresa Exemplo SA', 'mode': 'fixed', 'amount': '200', 'category': 'freelance'})
        self.assertEqual(status, 200, body)


class LikeFixedShiftTest(unittest.TestCase):
    """dados-02: "lança igual ao de sexta" decide pela forma do próprio trabalho; turno antigo de valor fixo não é por hora."""

    FRIDAY = '2026-12-18'

    def friday(self, **shift):
        job = row('e-cf', 'Central Freela Exemplo', 30000, 'received', received_on=self.FRIDAY, work_on=self.FRIDAY)
        job['shift_id'] = 'turno-antigo'
        job['shift_detail'] = {'rate_cents': 0, 'fixed_cents': 30000, 'hourly_cents': 0, **shift}
        return job

    def test_fixed_shift_copies_the_value(self):
        with like_rows(self.friday()):
            asked = say('lança igual ao de sexta passada na Central Freela Exemplo')
        self.assertNotIn('paga por hora', asked['reply'])
        self.assertEqual(asked['draft'].get('amount'), '300.00')
        self.assertTrue(asked['reply'].startswith('Copiei de Central Freela Exemplo · 18/12.'), asked['reply'])

    def test_hourly_shift_still_asks_the_value(self):
        with like_rows(self.friday(rate_cents=4000, fixed_cents=0, hourly_cents=30000)):
            asked = say('lança igual ao de sexta passada na Central Freela Exemplo')
        self.assertIn('esse trabalho foi por hora', asked['reply'])
        self.assertIsNone(asked['draft'].get('amount'))


class CadastroTypeWordInTheNameTest(unittest.TestCase):
    """conversa-02: o tipo vem da palavra de tipo dita antes do nome; palavra de tipo dentro do nome não troca o tipo nem corta o nome."""

    def test_freela_with_salary_word_in_the_name(self):
        result = say('cadastrar freela empresa salário exemplo')
        draft = result['draft']
        self.assertEqual(draft['category'], 'freelance', result['reply'])
        self.assertEqual(draft.get('name') or (draft.get('similar') or {}).get('typed'), 'Empresa Salário Exemplo', result['reply'])

    def test_company_named_empresa(self):
        result = say('cadastrar empresa Empresa Beta', 'Freelance')
        draft = result['draft']
        self.assertNotEqual(draft.get('name'), 'Beta', result['reply'])
        self.assertIn('Empresa Beta', result['reply'])
        self.assertNotIn('“Beta”', result['reply'])

    def test_salary_named_empresa_keeps_the_whole_name(self):
        result = say('cadastrar salário Empresa Gama dia 5 3500')
        self.assertNotIn('“Gama”', result['reply'])
        found = result['proposal'] or {}
        typed = found.get('name') or result['draft'].get('name') or (result['draft'].get('similar') or {}).get('typed')
        self.assertEqual(typed, 'Empresa Gama', result['reply'])

    def test_two_different_type_words_ask_the_type(self):
        result = say('cadastrar Padaria Exemplo, freela, salário')
        self.assertEqual(result['draft']['step'], 'category', result['reply'])


class CadastroShortcutValueTest(unittest.TestCase):
    """conversa-01: o atalho do cadastro lê o valor como o resto do chat; número do nome não vira valor e valor solto não é presumido."""

    def test_number_inside_the_name(self):
        result = say('cadastrar salário Loja 2 Irmãos 3500 dia 5')
        self.assertEqual(result['proposal'], {'kind': 'workplace', 'category': 'salary', 'name': 'Loja 2 Irmãos', 'mode': None,
                                              'amount': '3500.00', 'payment_days': None, 'pay_day': 5})

    def test_hours_in_the_name_and_the_hour_value(self):
        result = say('cadastrar freela Padaria 24 horas por hora 30', 'pular')
        self.assertEqual((result['proposal']['name'], result['proposal']['mode'], result['proposal']['amount']), ('Padaria 24 horas', 'hourly', '30.00'))

    def test_cents_are_cents(self):
        result = say('cadastrar freela Doceria Fictícia por hora 30 centavos', 'pular')
        self.assertEqual(result['proposal']['amount'], '0.30')

    def test_thousand_comma_is_asked(self):
        result = say('cadastrar freela Doceria Fictícia 1,200 por hora')
        self.assertEqual((result['draft']['step'], result['draft']['rate']), ('rate', None), result['reply'])

    def test_two_loose_numbers_are_not_guessed(self):
        result = say('cadastrar salário Loja Fictícia 3500 4000 dia 5')
        self.assertIsNone(result['proposal'])
        self.assertEqual(result['draft']['step'], 'salary_amount')


class CadastroThousandCommaTest(unittest.TestCase):
    """conversa-03: "1,200" no passo a passo do cadastro não vira R$ 1,20: o Rei pede o valor de novo, como no lançamento."""

    def test_checks_refuse_the_thousand_comma(self):
        for found in (rei_cadastro.check_rate('hourly', '1,200'), rei_cadastro.check_rate('fixed', '1,200'),
                      rei_cadastro.check_salary('1,200', None), rei_cadastro.check_rate('fixed', 'R$ 2,500 por trabalho'), rei_cadastro.check_rate('hourly', '1,250')):
            self.assertFalse(found['ok'], found)
            self.assertTrue(found['message'], found)
        self.assertEqual(rei_cadastro.check_rate('hourly', '1,20')['cents'], 120)
        self.assertEqual(rei_cadastro.check_rate('hourly', '80,555')['message'], 'Use no máximo duas casas decimais.')
        self.assertEqual(rei_cadastro.check_salary('1.200', None)['cents'], 120000)

    def test_steps_ask_again(self):
        for texts, step in ((('cadastrar empresa', 'Freelance', 'Doceria Fictícia', 'por hora', '1,200'), 'rate'),
                            (('cadastrar empresa', 'Freelance', 'Doceria Fictícia', 'valor fixo', '1,200'), 'rate'),
                            (('cadastrar empresa', 'Salário', 'Empresa Nova Fictícia', '1,200'), 'salary_amount')):
            with self.subTest(texts=texts):
                result = say(*texts)
                self.assertIsNone(result['proposal'])
                self.assertEqual(result['draft']['step'], step, result['reply'])
                self.assertIsNone(result['draft']['rate'] if step == 'rate' else result['draft']['salary_amount'])


class FreelaSpellingTest(unittest.TestCase):
    """conversa-06: "frela" e "frila" são a palavra de tipo, nunca um nome parecido com "Central Freela Exemplo" nem um apelido."""

    def test_type_word_variants_never_ask_did_you_mean(self):
        for word in ('frela', 'frila', 'freella', 'freelancer'):
            with self.subTest(word=word):
                result = say(f'recebi 200 do {word} hoje')
                self.assertNotIn('Você quis dizer', result['reply'])
                self.assertNotIn('Sim, sempre', labels(result))
                self.assertNotIn('Primeira vez que vejo', result['reply'])
                self.assertEqual(result['draft'].get('category'), 'freelance', result['reply'])

    def test_names_module_refuses_type_word_variants(self):
        sources = rei_names.sources_from_state(state())
        for word in ('frela', 'frila', 'frelas', 'freelancer', 'salarios', 'projetu'):
            with self.subTest(word=word):
                self.assertNotEqual(rei_names.resolve(word, sources, [])['kind'], 'approx')
                self.assertFalse(rei_names.alias_ok(word))
        # O nome de verdade continua aproximado pela palavra distintiva.
        self.assertEqual(rei_names.resolve('centrall', sources, [])['match']['name'], 'Central Freela Exemplo')

    def test_saved_type_word_alias_is_ignored(self):
        st = state()
        st['aliases'] = [{'key': 'frela', 'alias': 'Frela', 'target': 'Central Freela Exemplo', 'target_key': 'central freela exemplo'}]
        result = say('recebi 300 de frela ontem', st=st)
        self.assertIsNone(result['proposal'])
        self.assertNotEqual(result['draft'].get('source'), 'Central Freela Exemplo', result['reply'])


class CadastroQuitTest(unittest.TestCase):
    """conversa-10: "não quero mais", "para" e "sair" encerram o cadastro em qualquer etapa; nunca viram nome de empresa."""

    def test_quit_words_end_the_cadastro(self):
        steps = (('cadastrar empresa', 'Freelance'), ('cadastrar empresa', 'Freelance', 'Padaria Fictícia'),
                 ('cadastrar empresa', 'Freelance', 'Padaria Fictícia', 'valor fixo'))
        for words in ('não quero mais', 'não quero', 'para', 'parar', 'sair', 'cancelar'):
            for before in steps:
                with self.subTest(words=words, step=len(before)):
                    result = say(*before, words)
                    self.assertEqual((result['reply'], result['draft'], result['proposal']), ('Tudo bem. Nada foi cadastrado.', None, None))


class OrphanAnswerNamesTheRealButtonTest(unittest.TestCase):
    """tela-chat-aponta-botao-cancelar-inexistente: "não" e "sim" com o cartão esperando citam os botões que o cartão mostra
    (``static/assistant.js``: [Confirmar] ou [Confirmar lançamento], [Corrigir] e o link "Descartar")."""

    def card(self, **extra):
        st = copy.deepcopy(pending_card_state())
        st['messages'][-1]['proposal'] = {**st['messages'][-1]['proposal'], **extra}
        return st

    def test_no_points_to_discard_on_every_card(self):
        for extra in ({}, {'guided': True}, {'kind': 'workplace', 'guided': True}, {'kind': 'workplace'}):
            with self.subTest(extra=extra):
                reply = chat_rules.interpret('não', self.card(**extra), None)['reply']
                self.assertIn('“Descartar” no cartão', reply)
                self.assertNotIn('“Cancelar”', reply)
                self.assertNotIn('“Desfazer”', reply)

    def test_yes_names_the_confirm_button_of_the_card(self):
        self.assertIn('“Confirmar lançamento”', chat_rules.interpret('sim', self.card(guided=True), None)['reply'])
        self.assertIn('“Confirmar” no cartão', chat_rules.interpret('sim', self.card(kind='workplace', guided=True), None)['reply'])
        self.assertIn('“Confirmar” no cartão', chat_rules.interpret('sim', self.card(), None)['reply'])

    def test_client_labels_match(self):
        client = open(os.path.join(ROOT, 'static', 'assistant.js'), encoding='utf-8').read()
        self.assertIn("function discardLink(p,label='Descartar')", client)
        self.assertIn("centralButton('Confirmar lançamento'", client)


class NotYetOnGoodMorningTest(unittest.TestCase):
    """tempo-ainda-nao-bom-dia: o [Ainda não] do vencido no bom dia não promete perguntar de novo (o horário seguinte só fala dos
    pagamentos de hoje); o da mensagem dos pagamentos do dia continua dizendo o próximo horário (D6)."""

    def answer(self, last_key):
        st = state()
        st['rei'] = {'payday': {'date': '2026-12-23', 'next_slot': '09', 'items': ['e-sol']}}
        st['messages'] = [{'id': 1, 'role': 'assistant', 'text': 'Bom dia. Tem R$ 150,00 de Bar Exemplo previsto para 11/12. Já caiu?',
                           'request_key': last_key, 'proposal': None},
                          {'id': 2, 'role': 'user', 'text': 'ainda não recebi', 'request_key': 'k-user', 'proposal': None}]
        return chat_rules.interpret('ainda não recebi', st, None)['reply']

    def test_good_morning_promises_nothing(self):
        self.assertEqual(self.answer('day-open:2026-12-23'), 'Certo, nada foi lançado.')

    def test_payday_message_still_says_the_next_slot(self):
        self.assertEqual(self.answer('payday:2026-12-23:09'), 'Certo, nada foi lançado. Pergunto de novo às 9h.')


def clinics():
    """Retrato com Clínica Sol (recebido em 21/12) e Clínica Lua (a receber), como nos roteiros da revisão."""
    st = state()
    st['workplaces'] += [{'id': 'cs', 'name': 'Clínica Sol', 'mode': 'fixed', 'amount_cents': 20000, 'commission_divisor': None, 'category': 'freelance'},
                         {'id': 'cl', 'name': 'Clínica Lua', 'mode': 'fixed', 'amount_cents': 15000, 'commission_divisor': None, 'category': 'freelance'}]
    st['ledger'] = [row('e-cs', 'Clínica Sol', 20000, 'received', received_on='2026-12-21', work_on='2026-12-21', created='2026-12-21T10:00:00-03:00'),
                    row('e-cl', 'Clínica Lua', 15000, 'pending', due_on='2026-12-30', work_on='2026-12-20', created='2026-12-20T10:00:00-03:00')] + st['ledger']
    return st


class QueryWhichTypedTest(unittest.TestCase):
    """conversa-09: o "Qual delas?" da consulta aceita o nome digitado, parte dele e o ordinal, e refaz a consulta inteira."""

    def test_typed_answers_redo_the_query(self):
        asked = say('quanto recebi da clinica em dezembro?', st=clinics())
        self.assertTrue(asked['reply'].startswith('Qual delas'), asked['reply'])
        self.assertTrue(all('dezembro' in o['value'] for o in asked['options']), asked['options'])
        by_button = say('quanto recebi da Clínica Sol em dezembro?', st=clinics())['reply']
        first = labels(asked)[0]
        for typed in ('Clínica Sol', 'sol', 'clinica sol'):
            with self.subTest(typed=typed):
                self.assertEqual(say('quanto recebi da clinica em dezembro?', typed, st=clinics())['reply'], by_button)
        ordinal = say('quanto recebi da clinica em dezembro?', 'a primeira', st=clinics())['reply']
        self.assertEqual(ordinal, say(asked['options'][0]['value'], st=clinics())['reply'])
        self.assertIn(first, ordinal)

    def test_other_message_drops_the_question(self):
        result = say('quanto recebi da clinica em dezembro?', 'quanto falta?', st=clinics())
        self.assertIn('alta', result['reply'])
        self.assertIsNone(result['draft'])


class TurnQueriesUseThePlaceAndPeriodTest(unittest.TestCase):
    """conversa-04: as consultas C4 ("quantos turnos fiz…", "quanto ganho por turno…") usam o local e o período ditos; nunca o
    total geral calado. Somas feitas à mão sobre ``clinics()`` (23/12/2026)."""

    def test_count_by_place(self):
        self.assertEqual(say('quantos turnos fiz na clínica sol?', st=clinics())['reply'],
                         'Em dezembro até hoje, em Clínica Sol: 1 trabalho de freela com data, R$ 200,00 no total.')

    def test_count_by_month_and_place(self):
        st = clinics()
        bar = [r for r in st['ledger'] if r['source'] == 'Bar Exemplo' and r.get('work_on', '')[:7] == '2026-12' and r['status'] in ('received', 'pending')]
        reply = say('quantos trabalhos fiz no bar exemplo em dezembro?', st=st)['reply']
        self.assertTrue(reply.startswith('Em dezembro até hoje, em Bar Exemplo:') or reply.startswith('Nenhum trabalho'), reply)
        self.assertNotIn('R$ 1.', reply)
        self.assertIn(str(len(bar)) if bar else 'Nenhum', reply)

    def test_count_by_named_month_week_and_yesterday(self):
        self.assertEqual(say('quantos trabalhos fiz em novembro?', st=clinics())['reply'], 'Nenhum trabalho de freela com data em novembro.')
        week = say('quantos turnos fiz essa semana?', st=clinics())['reply']
        self.assertTrue(week.startswith('Nesta semana, de 21/12 a 23/12: '), week)
        self.assertIn('1 trabalho de freela com data, R$ 200,00 no total.', week)  # só Clínica Sol, em 21/12
        yesterday = say('quantos freelas fiz ontem?', st=clinics())['reply']
        self.assertTrue(yesterday.startswith('Nenhum trabalho de freela com data ontem'), yesterday)

    def test_unknown_place_says_not_found(self):
        reply = say('quantos turnos fiz na padaria fictícia?', st=clinics())['reply']
        self.assertNotIn('Em dezembro até hoje:', reply)
        self.assertIn('Não achei', reply)

    def test_ambiguous_place_asks(self):
        self.assertTrue(say('quantos turnos fiz na clínica?', st=clinics())['reply'].startswith('Qual delas'))

    def test_average_by_place_and_period(self):
        self.assertEqual(say('quanto ganho por turno na central?', st=clinics())['reply'],
                         'Em média, R$ 300,00 por trabalho de freela em Central Freela Exemplo (1 trabalho).')
        self.assertEqual(say('quanto ganho por turno em novembro?', st=clinics())['reply'],
                         'Nenhum trabalho de freela com data em novembro para calcular a média.')

    def test_without_place_or_period_nothing_changes(self):
        self.assertEqual(say('quanto ganho por turno?', st=clinics())['reply'], 'Em média, R$ 213,33 por trabalho de freela (a mesma média do painel).')
        self.assertEqual(say('quantos turnos fiz esse mês?', st=clinics())['reply'],
                         'Em dezembro até hoje: 6 trabalhos de freela com data, R$ 1.280,00 no total.')


class SimulationSeparatesThePlannedTest(unittest.TestCase):
    """conversa-08: a simulação segue a D12, como "quanto falta?": primeiro só com o recebido, depois contando o programado. Retrato de
    ``test_chat_rules.make_state``: meta do mês R$ 3.000,00, recebido R$ 570,00, programado R$ 280,00 (somas à mão)."""

    def test_ten_turns(self):
        self.assertIn('faltariam R$ 430,00 no mês só com o recebido (R$ 150,00 contando o programado)',  # 3000-570-2000 e -280
                      say('e se eu fizer 10 turnos de 200?')['reply'])

    def test_how_much_is_missing_if(self):
        reply = say('quanto falta pra bater a meta se eu receber 200?')['reply']
        self.assertIn('faltariam R$ 2.230,00 no mês só com o recebido (R$ 1.950,00 contando o programado)', reply)  # 3000-570-200 e -280

    def test_covered_only_with_the_planned(self):
        reply = say('e se eu receber 2300?')['reply']  # 2430-2300 = 130 só com o recebido; 2150-2300 < 0 contando o programado
        self.assertIn('você cobre a meta do mês contando o programado (só com o recebido, faltariam R$ 130,00)', reply)
        self.assertNotIn('R$ 0,00', reply)

    def test_salary_keeps_the_month_with_both_numbers(self):
        reply = say('suponha que eu receba 900 da empresa beta')['reply']
        self.assertIn('continuaria com R$ 2.430,00 faltando só com o recebido (R$ 2.150,00 contando o programado)', reply)


class SimulationDeadlineTest(unittest.TestCase):
    """conversa-05: "receber", "ganhar" e "fazer" com prazo ou em outro mês respeitam o prazo; nunca "faltariam R$ 0,00"."""

    def test_never_zero(self):
        for text in ('e se eu ganhar 30 mil até dezembro?', 'e se eu fizer 30 mil?', 'e se eu receber 30 mil?'):
            with self.subTest(text=text):
                reply = say(text)['reply']
                self.assertNotIn('R$ 0,00', reply)
                self.assertIn('você cobre a meta do mês', reply)

    def test_deadline_after_the_month(self):
        reply = say('e se eu receber 2500 até dia 10/01?')['reply']
        self.assertNotIn('com mais R$ 2.500,00, você cobre a meta do mês', reply)
        self.assertIn('na meta de dezembro só conta o que entrar até 31/12', reply)
        self.assertIn('Na meta geral, só conta o que entrar até 31/12/2026', reply)

    def test_other_month_does_not_touch_this_month(self):
        reply = say('se eu fizer 3 turnos de 200 em janeiro?')['reply']
        self.assertIn('R$ 600,00 em janeiro de 2027 não mexem na meta de dezembro', reply)
        self.assertIn('R$ 2.430,00 faltando só com o recebido', reply)  # 3000 - 570, sem os R$ 600,00
        self.assertNotIn('R$ 1.830,00', reply)

    def test_past_deadline(self):
        self.assertEqual(say('e se eu fizer 10 turnos de 200 até 20/12?')['reply'], 'Esse prazo (20/12/2026) já passou. Só simulação, nada lançado.')

    def test_deadline_inside_the_month_keeps_the_usual_math(self):
        self.assertEqual(say('e se eu receber 500 até 28/12?')['reply'], say('e se eu receber 500?')['reply'])


class NearNameAsksTest(unittest.TestCase):
    """conversa-07: nome novo que divide só uma palavra com um cadastro e tem outra palavra de tipo de lugar ("evento beta" e
    Empresa Beta) pergunta "Você quis dizer…?" (sem [Sim, sempre]) ou é lido como nome novo; nunca vai direto ao cartão."""

    def test_launch_asks(self):
        for text, known in (('recebi 200 do evento beta hoje', 'Empresa Beta'), ('recebi 200 do buffet delta hoje', 'Restaurante Delta'),
                            ('recebi 200 do restaurante alfa hoje', 'Evento Alfa')):
            with self.subTest(text=text):
                result = say(text)
                self.assertIsNone(result['proposal'])
                self.assertIn(f'Você quis dizer {known}?', result['reply'])
                self.assertEqual(labels(result), ['Só dessa vez', 'Empresa nova'])
        new = say('recebi 200 do evento beta hoje', 'empresa nova')
        self.assertIn('“Evento Beta”', new['reply'])
        self.assertEqual(say('recebi 200 do evento beta hoje', 'só dessa vez')['proposal']['source'], 'Empresa Beta')

    def test_verbless_and_query_do_not_jump_to_the_known_name(self):
        verbless = say('evento beta 200 hoje')
        self.assertNotIn('Empresa Beta', verbless['reply'])
        self.assertIsNone(verbless['draft'])
        query = say('quanto recebi do evento beta?')['reply']
        self.assertNotIn('De Empresa Beta', query)
        self.assertIn('Não achei “Evento Beta”', query)

    def test_same_place_word_still_matches(self):
        self.assertIn('Central Freela Exemplo', say('central 200 amanhã')['reply'])
        self.assertTrue(say('quanto recebi da central?')['reply'].startswith('De Central Freela Exemplo'))


class AliasAsTypedTest(unittest.TestCase):
    """Pendência da integração: o apelido é guardado e mostrado como a pessoa digitou, sem trocar a inicial."""

    def test_alias_keeps_the_typed_case(self):
        for typed in ('centrl freela', 'Centrl freela', 'CENTRL'):
            with self.subTest(typed=typed):
                result = say(f'recebi 200 do {typed} hoje', 'sim, sempre')
                self.assertEqual(result['proposal']['alias']['term'], typed)
                self.assertIn(f'“{typed}” será Central Freela Exemplo', result['reply'])


if __name__ == '__main__':
    unittest.main()
