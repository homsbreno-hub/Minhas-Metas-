"""Rei 3 (3.16.0), fatia S1a: conversa do Rei (docs/rei3/contratos.md, seções 3 e 6.1).

Pedido 1 ("Outra empresa" em toda lista de cadastros, com forma, valor e prazo da empresa nova), pedido 3 (o tipo citado filtra a
lista sem escolher nada), gancho do pedido 2 (``asks_progress``), C6 (tipo pelo cadastro e pelo histórico), tema B (incluir, lancei,
frase sem verbo, nome parcial nas consultas, como estou na meta, turnos, comissão, simulação com prazo, ritmo, quem é você,
consultas C4), D12 e "Editar" → "Corrigir". Dados fictícios; a data de referência é 23/12/2026 (quarta-feira), como em
``tests/test_chat_rules.py``. Nada aqui grava: ``chat_rules.interpret`` é puro.
"""
import copy
import os
import re
import sys
import time
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import chat_rules  # noqa: E402
from test_chat_rules import TODAY, make_state, row  # noqa: E402


def state(central_twin=False):
    """Retrato fictício: o de ``test_chat_rules`` com RT166 (por hora, com comissão) e Central Freela Exemplo (valor fixo)."""
    st = make_state()
    st['ledger'] = [row('e-rt', 'RT166', 20000, 'received', received_on='2026-12-20', work_on='2026-12-20', created='2026-12-20T10:00:00-03:00'),
                    row('e-cf', 'Central Freela Exemplo', 30000, 'received', received_on='2026-12-19', work_on='2026-12-19',
                        created='2026-12-19T23:00:00-03:00')] + st['ledger']
    st['workplaces'] += [{'id': 'rt', 'name': 'RT166', 'mode': 'hourly', 'amount_cents': 2500, 'commission_divisor': 33, 'category': 'freelance'},
                         {'id': 'cf', 'name': 'Central Freela Exemplo', 'mode': 'fixed', 'amount_cents': 30000, 'commission_divisor': None,
                          'category': 'freelance'}]
    if central_twin:
        st['workplaces'].append({'id': 'cc', 'name': 'Café Central', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None,
                                 'category': 'freelance'})
    return st


def say(*texts, st=None):
    """Conversa em sequência, levando o rascunho; devolve a última resposta."""
    st = st or state()
    result, draft = None, None
    for text in texts:
        result = chat_rules.interpret(text, st, draft)
        draft = result['draft']
    return result


def labels(result):
    return [o['label'] for o in result['options']]


PRINT = 'quero lançar um valor de freelance que recebi hoje de 40 reais'  # frase do print do dono (30/12), pedido 3


class OtherCompanyTest(unittest.TestCase):
    """Pedido 1: "Outra empresa" é sempre o último botão de toda lista de cadastros; nada é gravado sem o cartão."""

    def test_every_company_list_ends_with_other_and_has_at_most_eight_buttons(self):
        crowded = state()
        crowded['workplaces'] += [{'id': f'w{i}', 'name': f'Local Fictício {i}', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None}
                                  for i in range(12)]
        for st in (state(), crowded, state(central_twin=True)):
            for text in ('recebi 300', PRINT, 'agendar 200 para 10/01', 'Central 200 amanhã'):
                with self.subTest(text=text, places=len(st['workplaces'])):
                    asked = chat_rules.interpret(text, st, None)
                    if (asked['draft'] or {}).get('asked') != 'source':
                        continue
                    self.assertLessEqual(len(asked['options']), chat_rules.MAX_OPTIONS)
                    self.assertEqual(asked['options'][-1], {'label': 'Outra empresa', 'value': 'outra'})
                    self.assertEqual(asked['draft']['asked_options'][-1], {'label': 'Outra empresa', 'value': 'outra'})
        crowded_ask = chat_rules.interpret('recebi 300', crowded, None)
        self.assertEqual(len(crowded_ask['options']), 8)  # até 7 nomes e "Outra empresa"
        guided = say('fazer um registro', 'Freelance', st=crowded)
        self.assertEqual((len(guided['options']), guided['options'][-1]['label']), (8, 'Outra empresa'))

    def test_project_says_other_client(self):
        st = state()
        st['ledger'].insert(0, row('e-proj', 'Agencia Ômega', 50000, 'received', 'project', received_on='2026-12-21'))  # dois projetos: nenhum presumido
        asked = say('recebi 300 de projeto ontem', st=st)
        self.assertEqual(asked['options'][-1], {'label': 'Outro cliente', 'value': 'outra'})
        named = say('recebi 300 de projeto ontem', 'outro', 'Estúdio Fictício', st=st)
        self.assertTrue(named['reply'].endswith('“Estúdio Fictício” é novo. Paga por hora ou valor fixo por entrega?'), named['reply'])
        done = say('recebi 300 de projeto ontem', 'outro', 'Estúdio Fictício', 'valor fixo', '300', 'pular', st=st)
        self.assertEqual(done['proposal']['new_workplace'], {'mode': 'fixed', 'amount': '300.00'})
        self.assertIn('Cliente novo: valor fixo de R$ 300,00 por entrega. Entra no cadastro ao confirmar.', done['reply'])

    def test_other_typed_or_picked_opens_the_name_question(self):
        for answer in ('outra', 'Outra empresa', 'outro', 'outra empresa', 'empresa nova', 'o último', 'a última'):
            with self.subTest(answer=answer):
                typed = say(PRINT, answer)
                self.assertEqual((typed['proposal'], typed['draft']['asked'], typed['draft']['typing_source'], typed['options']), (None, 'source', True, []))
                self.assertTrue(typed['reply'].endswith('Qual o nome da empresa?'), typed['reply'])

    def test_fixed_path_reaches_the_card_with_the_new_place(self):
        mode = say(PRINT, 'outra', 'Padaria Nova')
        self.assertTrue(mode['reply'].endswith('“Padaria Nova” é nova. Paga por hora ou valor fixo por trabalho?'), mode['reply'])
        self.assertEqual(labels(mode), ['Por hora', 'Valor fixo por trabalho'])
        rate = say(PRINT, 'outra', 'Padaria Nova', 'Valor fixo por trabalho')
        self.assertTrue(rate['reply'].endswith('Qual o valor fixo por trabalho?'))
        self.assertEqual(labels(rate), ['R$ 40,00', 'Varia a cada trabalho'])
        term = say(PRINT, 'outra', 'Padaria Nova', 'valor fixo', 'o primeiro')
        self.assertTrue(term['reply'].endswith('Tem prazo combinado para pagar? Quantos dias depois do trabalho?'))
        self.assertEqual(labels(term), ['No mesmo dia', 'Pular'])
        done = say(PRINT, 'outra', 'Padaria Nova', 'valor fixo', 'o primeiro', 'Pular')
        self.assertEqual(done['proposal'], {'kind': 'payment', 'source': 'Padaria Nova', 'amounts': ['40.00'], 'income_category': 'freelance',
                                            'new_workplace': {'mode': 'fixed', 'amount': '40.00'}, 'date': TODAY,
                                            'label': 'Recebimento informado no chat'})
        self.assertIn('Local novo: valor fixo de R$ 40,00 por trabalho. Entra no cadastro ao confirmar.', done['reply'])
        self.assertIsNone(done['draft'])

    def test_hourly_path_keeps_the_amount_said_and_asks_the_hour(self):
        asked = say(PRINT, 'outra', 'Padaria Nova', 'por hora')
        self.assertTrue(asked['reply'].endswith('Qual o valor por hora?'))
        self.assertEqual(asked['options'], [])
        for refused in ('0', 'varia'):
            with self.subTest(refused=refused):
                again = say(PRINT, 'outra', 'Padaria Nova', 'por hora', refused)
                self.assertEqual((again['proposal'], again['draft']['asked']), (None, 'rate'))
        done = say(PRINT, 'outra', 'Padaria Nova', 'por hora', '20', '15')
        self.assertEqual((done['proposal']['amounts'], done['proposal']['new_workplace']), (['40.00'], {'mode': 'hourly', 'amount': '20.00', 'payment_days': 15}))
        self.assertNotIn('hours', done['proposal'])  # nenhum turno: o valor lançado é o dito
        self.assertIn('Local novo: por hora, R$ 20,00/h. O valor lançado é o que você disse (R$ 40,00); horas não registradas. '
                      'Prazo habitual: 15 dias depois do trabalho.', done['reply'])
        same_day = say(PRINT, 'outra', 'Padaria Nova', 'por hora', '20', 'no mesmo dia')
        self.assertEqual(same_day['proposal']['new_workplace']['payment_days'], 0)
        too_long = say(PRINT, 'outra', 'Padaria Nova', 'por hora', '20', '366')
        self.assertEqual((too_long['proposal'], too_long['draft']['asked']), (None, 'term'))
        self.assertIn('O prazo vai de 0 a 365 dias.', too_long['reply'])

    def test_known_name_after_other_uses_it_and_a_similar_one_is_asked(self):
        exact = say(PRINT, 'outra', 'central freela exemplo')
        self.assertEqual((exact['proposal']['source'], 'new_workplace' in exact['proposal']), ('Central Freela Exemplo', False))
        self.assertIn('“Central Freela Exemplo” já está cadastrado; usei o cadastro.', exact['reply'])
        job = say(PRINT, 'outra', 'bar exemplo', 'não')  # com trabalho em aberto, a pergunta "é desse trabalho?" vem antes; a nota fica
        self.assertIn('“Bar Exemplo” já está cadastrado; usei o cadastro.', job['reply'])
        history = say(PRINT, 'outra', 'evento alfa', 'não')
        self.assertIn('“Evento Alfa” já está no histórico; usei esse nome.', history['reply'])
        similar = say(PRINT, 'outra', 'Bar Exemplo Centro')
        self.assertEqual((similar['proposal'], similar['draft']['maybe']), (None, {'known': 'Bar Exemplo', 'typed': 'Bar Exemplo Centro'}))
        self.assertEqual(labels(similar), ['Bar Exemplo', 'Empresa nova'])
        new = say(PRINT, 'outra', 'Bar Exemplo Centro', 'Empresa nova')
        self.assertEqual((new['draft']['source'], new['draft']['asked']), ('Bar Exemplo Centro', 'mode'))
        kept = say(PRINT, 'outra', 'Bar Exemplo Centro', 'Bar Exemplo', 'não')
        self.assertEqual(kept['proposal']['source'], 'Bar Exemplo')

    def test_new_name_said_in_the_sentence_also_asks_how_it_pays(self):
        """D2: vale também quando o nome novo vem direto na frase."""
        asked = say('recebi 250 de freela da Padaria Zeta ontem')
        self.assertEqual((asked['proposal'], asked['draft']['asked']), (None, 'mode'))
        salary = say('recebi 2500 de salario da Firma Fictícia hoje')
        self.assertEqual((salary['proposal']['income_category'], 'new_workplace' in salary['proposal']), ('salary', False))  # salário não tem forma

    def test_counter_place_question_has_other_place(self):
        st = state()
        asked = chat_rules.interpret('entrei 18h10', st, None)
        self.assertEqual(asked['options'][-1], {'label': 'Outro local', 'value': 'outro local'})
        self.assertEqual([o['label'] for o in asked['options']], ['RT166', 'Outro local'])
        other = chat_rules.interpret('outro local', st, asked['draft'])
        self.assertEqual((other['proposal'], other['draft']), (None, None))
        self.assertIn('cadastrar empresa', other['reply'])
        self.assertIn('Nada foi gravado.', other['reply'])


class CitedTypeTest(unittest.TestCase):
    """Pedido 3: o tipo citado ("freelance") deixa só as empresas desse tipo; nada vem escolhido e não há cartão."""

    def test_print_phrase_filters_by_type_and_preselects_nothing(self):
        st = state()
        st['ledger'].insert(0, row('e-proj', 'Agencia Sigma', 50000, 'received', 'project', received_on='2026-12-21'))
        asked = chat_rules.interpret(PRINT, st, None)
        self.assertEqual((asked['proposal'], asked['draft']['source'], asked['draft']['category'], asked['draft']['asked']), (None, None, 'freelance', 'source'))
        self.assertEqual(asked['reply'], 'Anotei: R$ 40,00 · 23/12. De qual empresa?')  # sem Visão atual e sem empresa presumida
        self.assertEqual(labels(asked), ['RT166', 'Central Freela Exemplo', 'Bar Exemplo', 'Evento Alfa', 'Buffet Gama', 'Restaurante Delta', 'Outra empresa'])
        self.assertNotIn('Agencia Sigma', labels(asked))
        self.assertNotIn('Empresa Beta', labels(asked))


class TypeFromHistoryTest(unittest.TestCase):
    """C6: um nome que só existe como salário nunca vira freelance em silêncio."""

    def test_salary_name_in_a_freelance_launch_is_asked(self):
        asked = say('recebi 300 de freela da Empresa Beta hoje')
        self.assertEqual((asked['proposal'], asked['draft']['asked'], asked['reply']), (None, 'type_conflict', '“Empresa Beta” aparece como salário. É a mesma?'))
        self.assertEqual(labels(asked), ['Sim, é salário', 'Não, é outra'])
        same = say('recebi 300 de freela da Empresa Beta hoje', 'Sim, é salário')
        self.assertEqual((same['proposal']['source'], same['proposal']['income_category']), ('Empresa Beta', 'salary'))
        other = say('recebi 300 de freela da Empresa Beta hoje', 'não, é outra')
        self.assertEqual((other['proposal'], other['draft']['asked'], other['draft']['source']), (None, 'source', None))
        self.assertIn('Use um nome diferente de “Empresa Beta”.', other['reply'])

    def test_picked_from_the_list_in_a_freelance_draft_is_asked_too(self):
        asked = say('recebi 300 de freela hoje', 'Empresa Beta')
        self.assertEqual((asked['proposal'], asked['draft']['asked']), (None, 'type_conflict'))

    def test_history_type_from_the_names_resolver_wins_when_it_has_the_name(self):
        with patch('rei_names.sources_from_state', return_value=[{'name': 'Bar Exemplo', 'key': 'bar exemplo', 'category': 'freelance', 'origin': 'cadastro'},
                                                                 {'name': 'Evento Alfa', 'key': 'evento alfa', 'category': 'salary', 'origin': 'historico'}]):
            asked = say('recebi 300 de freela do Evento Alfa hoje')
        self.assertEqual(asked['reply'], '“Evento Alfa” aparece como salário. É a mesma?')

    def test_guided_flow_refuses_a_salary_name_typed_as_freelance(self):
        typed = say('fazer um registro', 'Freelance', 'Empresa Beta')
        self.assertEqual(typed['draft']['source'], None)
        self.assertIn('“Empresa Beta” aparece como salário no histórico.', typed['reply'])


class OwnerPhrasesTest(unittest.TestCase):
    """A1: "incluir", "inclui", "lancei" e a frase sem verbo."""

    def test_include_and_launched_work_like_launch(self):
        for text in ('incluir 200 da central freela hoje', 'inclui 200 da central freela hoje', 'lancei 200 da central freela hoje', 'lança 200 da central freela hoje'):
            with self.subTest(text=text):
                asked = say(text)
                self.assertEqual((asked['proposal'], asked['draft']['source'], asked['draft']['amount'], asked['draft']['asked']),
                                 (None, 'Central Freela Exemplo', '200.00', 'intent'))

    def test_future_payment_date_is_never_a_receipt(self):
        card = say('incluir 200 reais hoje pela central freela, recebimento amanhã')
        self.assertEqual({k: card['proposal'].get(k) for k in ('kind', 'source', 'amounts', 'date', 'work_date')},
                         {'kind': 'pending', 'source': 'Central Freela Exemplo', 'amounts': ['200.00'], 'date': '2026-12-24', 'work_date': '2026-12-23'})

    def test_verbless_phrase_asks_the_situation(self):
        future = say('Central 200 amanhã')
        self.assertEqual((future['proposal'], future['draft']['asked'], future['draft']['source']), (None, 'intent', 'Central Freela Exemplo'))
        self.assertTrue(future['reply'].endswith('É um pagamento que cai amanhã ou um trabalho agendado para amanhã?'), future['reply'])
        self.assertEqual(labels(future), ['Vou receber amanhã', 'Trabalho agendado'])
        self.assertNotIn('já recebi', [o['value'] for o in future['options']])
        paid_later = say('Central 200 amanhã', 'Vou receber amanhã')
        self.assertEqual((paid_later['draft']['intent'], paid_later['draft']['date'], paid_later['draft'].get('work_date')), ('pending', '2026-12-24', None))
        booked = say('Central 200 amanhã', 'Trabalho agendado')
        self.assertEqual((booked['proposal']['kind'], booked['proposal']['work_date']), ('scheduled', '2026-12-24'))
        past = say('Bar Exemplo 180 ontem')
        self.assertEqual(labels(past), ['Já recebi', 'Vou receber depois'])
        plain = say('Freelance central freela 200 reais')
        self.assertEqual(labels(plain), ['Já recebi', 'Vou receber depois', 'É um trabalho agendado'])
        twin = say('Central 200 amanhã', st=state(central_twin=True))
        self.assertEqual((twin['draft']['asked'], labels(twin)), ('source', ['Central Freela Exemplo', 'Café Central', 'Outra empresa']))

    def test_written_future_date_never_offers_already_received(self):
        for text in ('lança 180 do bar exemplo amanhã', 'Central 200 dia 30/12', 'Bar Exemplo 180 sexta que vem'):
            with self.subTest(text=text):
                asked = say(text)
                self.assertEqual(asked['draft']['asked'], 'intent')
                self.assertNotIn('já recebi', [o['value'] for o in asked['options']])
        dated = say('Central 200 dia 30/12')
        self.assertTrue(dated['reply'].endswith('É um pagamento que cai dia 30/12 ou um trabalho agendado para dia 30/12?'), dated['reply'])
        self.assertEqual(labels(dated), ['Vou receber dia 30/12', 'Trabalho agendado'])

    def test_loose_numbers_or_unknown_names_are_not_a_launch(self):
        for text in ('Bar Exemplo 2026', 'Padaria Fictícia 200 amanhã', 'Bar Exemplo 3 turnos', 'Central 200 amanhã?'):
            with self.subTest(text=text):
                result = say(text)
                self.assertEqual(result['proposal'], None)
                self.assertNotEqual((result['draft'] or {}).get('asked'), 'intent')


class PartialNameQueryTest(unittest.TestCase):
    """A2: nome parcial nas consultas; "não achei" em vez do total geral calado."""

    def test_prefix_resolves(self):
        reply = say('quanto recebi da RT esse mês?')['reply']
        self.assertEqual(reply, 'De RT166 você recebeu R$ 200,00 em dezembro (1 lançamento).')

    def test_unknown_name_says_so_and_offers_the_total(self):
        st = state()
        st['workplaces'] = [p for p in st['workplaces'] if p['name'] != 'Bar Exemplo']
        st['ledger'] = [r for r in st['ledger'] if r['source'] != 'Bar Exemplo']
        for text, name in (('quanto recebi do bar?', 'bar'), ('quanto recebi do hotel?', 'Hotel'), ('quanto recebi da Padaria Fictícia?', 'Padaria Fictícia')):
            with self.subTest(text=text):
                result = say(text, st=st)
                self.assertEqual(result['intent'], 'q_unknown_source')
                self.assertEqual(result['reply'], f'Não achei “{name}” entre suas empresas e locais. Quer o total sem filtrar a empresa?')
                self.assertNotIn('Você recebeu', result['reply'])
                self.assertEqual(result['options'][0]['label'], 'Total do mês')
        period = say('quanto recebi da Padaria Fictícia em novembro?', st=st)
        self.assertEqual(period['options'], [{'label': 'Total do período', 'value': 'quanto recebi em novembro'}])
        receivable = say('o que tenho a receber do hotel?', st=st)
        self.assertEqual((receivable['intent'], receivable['options']), ('q_unknown_source', [{'label': 'Tudo a receber', 'value': 'o que tenho a receber?'}]))

    def test_two_names_with_the_same_word_ask_which(self):
        asked = say('quanto recebi da central?', st=state(central_twin=True))
        self.assertEqual((asked['intent'], asked['reply']), ('q_which', 'Qual delas: Central Freela Exemplo ou Café Central?'))
        self.assertEqual([o['value'] for o in asked['options']], ['quanto recebi da Central Freela Exemplo?', 'quanto recebi da Café Central?'])
        picked = say(asked['options'][1]['value'], st=state(central_twin=True))
        self.assertEqual(picked['intent'], 'q_received')
        self.assertIn('Café Central', picked['reply'])

    def test_periods_and_types_are_not_names(self):
        for text in ('quanto recebi esse mês?', 'quanto recebi de freela esse mes', 'quanto recebi em novembro', 'quanto recebi no mês passado',
                     'quanto recebi de 01/12 a 15/12', 'quanto falta pra eu receber tudo?', 'quanto recebi no total'):
            with self.subTest(text=text):
                self.assertNotEqual(say(text)['intent'], 'q_unknown_source')


class GoalQuestionsTest(unittest.TestCase):
    """A3, D12, A10 e B2: perguntas de meta, sempre com o cálculo do retrato."""

    def test_how_am_i_on_the_goal(self):
        for text in ('como estou na meta?', 'como tá minha meta?', 'como to indo na meta?', 'como está a meta?'):
            with self.subTest(text=text):
                result = say(text)
                self.assertEqual(result['intent'], 'q_progress')
                self.assertEqual(result['reply'], 'Você está em 19% da meta de dezembro: R$ 570,00 recebidos de R$ 3.000,00. '
                                                  'Faltam R$ 2.430,00; contando o que está a receber, R$ 2.150,00.')
        self.assertTrue(say('meta batida?')['reply'].startswith('Ainda não. Você está em 19%'))
        done = state()
        done.update(monthly_received_cents=310000)
        self.assertEqual(say('bati a meta?', st=done)['reply'], 'Sim! Meta de dezembro batida: R$ 3.100,00 recebidos de R$ 3.000,00.')

    def test_how_much_is_missing_puts_received_first(self):
        reply = say('quanto falta?')['reply']
        self.assertIn('Faltam R$ 2.430,00 só com o recebido, ou R$ 2.150,00 contando o programado.', reply)
        self.assertIn('Meta geral: faltam R$ 25.010,00 só com o recebido (R$ 24.730,00 contando o programado)', reply)

    def test_turns_use_the_panel_math(self):
        with patch('rei_habits.ticket', return_value=18000):
            reply = say('quanto falta em turnos?')['reply']
        # insights.js: turns_remaining = ceil(gap_cents / average_cents) = ceil(2.473.000 / 18.000) = 138
        self.assertEqual(reply, 'Para a meta geral faltam R$ 24.730,00, contando o programado: 138 turnos pelo seu ticket médio de R$ 180,00.')
        with patch('rei_habits.ticket', return_value=None):
            self.assertIn('Ainda não há trabalhos de freela com data', say('quantos turnos faltam?')['reply'])
        covered = state()
        covered.update(gap_cents=0)
        with patch('rei_habits.ticket', return_value=18000):
            self.assertEqual(say('quanto falta em turnos?', st=covered)['reply'], 'A meta geral já está coberta pelo recebido e pelo programado.')

    def test_pace(self):
        for text in ('qual meu ritmo?', 'quanto preciso por mês?', 'quanto eu preciso fazer por mes pra meta?'):
            with self.subTest(text=text):
                result = say(text)
                self.assertEqual(result['intent'], 'q_pace')
                self.assertIn('faltam R$ 25.010,00 só com o recebido', result['reply'])
                self.assertIn('Meta de dezembro: faltam R$ 2.430,00, R$ 270,00 por dia em 9 dias.', result['reply'])
        longer = state()
        longer.update(deadline='2027-04-30')
        self.assertIn('R$ 6.252,50 por mês (de janeiro a abril)', say('qual meu ritmo?', st=longer)['reply'])


class SimulationTest(unittest.TestCase):
    """B1: simulação com prazo. Antes, "e se eu quiser 30 mil até abril?" dizia "faltariam R$ 0,00"."""

    def test_target_with_deadline(self):
        reply = say('e se eu quiser 30 mil até abril?')['reply']
        self.assertNotIn('faltariam R$ 0,00', reply)
        self.assertEqual(reply, 'Para chegar a R$ 30.000,00 até 30/04/2027, com R$ 4.990,00 já recebidos na meta geral, faltam R$ 25.010,00: '
                                'R$ 6.252,50 por mês (de janeiro a abril) ou R$ 193,88 por dia em 129 dias. Só simulei; sua meta continua a mesma.')
        more = say('e se eu quiser mais 8 mil até fevereiro?')['reply']
        self.assertTrue(more.startswith('Para juntar mais R$ 8.000,00 até 28/02/2027: R$ 4.000,00 por mês (de janeiro a fevereiro)'), more)
        covered = say('e se eu quiser 4 mil até março?')['reply']
        self.assertEqual(covered, 'Com R$ 4.990,00 já recebidos na meta geral, R$ 4.000,00 já estão cobertos. Só simulei; sua meta continua a mesma.')
        goal = say('e se eu quiser bater a meta até abril?')['reply']
        self.assertIn('Para chegar a R$ 30.000,00 até 30/04/2027', goal)

    def test_other_simulations_keep_working(self):
        self.assertIn('com mais R$ 500,00', say('e se eu receber 500?')['reply'])
        self.assertIn('por dia', say('quanto preciso ganhar por dia pra chegar em 5 mil?')['reply'])
        for text in ('e se eu quiser 30 mil até abril?', 'e se eu receber 500?'):
            self.assertIsNone(say(text)['proposal'])


class CommissionTest(unittest.TestCase):
    """A11 (parte P): a comissão dita junto com o valor vira pergunta; o Rei não decide se ela está dentro."""

    def test_commission_is_asked(self):
        asked = say('recebi 200 da rt e 20 de comissão')
        self.assertEqual((asked['proposal'], asked['draft']['source'], asked['draft']['asked']), (None, 'RT166', 'amount'))
        self.assertTrue(asked['reply'].endswith('Os R$ 20,00 de comissão estão dentro dos R$ 200,00?'), asked['reply'])
        self.assertEqual(asked['options'], [{'label': 'Sim, R$ 200,00 no total', 'value': 'R$ 200,00'}, {'label': 'Não, R$ 220,00 no total', 'value': 'R$ 220,00'}])
        for answer, total in (('sim', '200.00'), ('não', '220.00'), ('R$ 220,00', '220.00'), ('o primeiro', '200.00')):
            with self.subTest(answer=answer):
                done = say('recebi 200 da rt e 20 de comissão', answer)
                self.assertEqual((done['proposal']['kind'], done['proposal']['amounts'], done['proposal']['source']), ('payment', [total], 'RT166'))
                self.assertIn('Comissão de R$ 20,00 incluída no total.', done['reply'])


class SmallTalkAndNewQueriesTest(unittest.TestCase):
    def test_who_are_you(self):
        for text in ('quem é você?', 'quem é vc', 'rei, quem é você?', 'o que é você?'):
            with self.subTest(text=text):
                result = say(text)
                self.assertEqual(result['intent'], 'who')
                self.assertTrue(result['reply'].startswith('Sou o Rei, parceiro das suas metas.'))
                self.assertIn('Nada é gravado sem você confirmar.', result['reply'])
                self.assertNotIn('sem IA', result['reply'])  # a IA pode estar configurada no servidor

    def test_c4_queries(self):
        self.assertEqual(say('qual meu melhor mês?')['reply'],
                         'Seu melhor mês em freela foi dezembro (até hoje): R$ 1.070,00 recebidos. Contei os meses desde o início da meta geral.')
        where = say('onde eu mais trabalho?')['reply']
        self.assertEqual(where.split('\n')[:2], ['Onde você mais trabalha (freela com data):', 'Bar Exemplo: 2 trabalhos'])
        with patch('rei_habits.ticket', return_value=21000):
            self.assertEqual(say('quanto ganho por turno?')['reply'], 'Em média, R$ 210,00 por trabalho de freela (a mesma média do painel).')
        self.assertEqual(say('quantos turnos fiz esse mês?')['reply'], 'Em dezembro até hoje: 4 trabalhos de freela com data, R$ 930,00 no total.')
        for text in ('qual meu melhor mês?', 'onde eu mais trabalho?', 'quantos turnos fiz esse mês?'):
            self.assertTrue(say(text)['understood'])


class AsksProgressTest(unittest.TestCase):
    """Gancho do pedido 2 (D4): ``asks_progress`` é puro e só aceita perguntas de meta."""

    def test_goal_questions(self):
        for text in ('quanto falta?', 'Quanto falta?', 'qto falta pra meta', 'como estou na meta?', 'como tá minha meta?', 'meta batida?',
                     'bati a meta?', 'quanto falta em turnos?', 'quanto falta pra meta geral', 'falta quanto?'):
            with self.subTest(text=text):
                self.assertTrue(chat_rules.asks_progress(text))

    def test_never_a_launch_or_a_receivable(self):
        for text in ('lança 200 da central hoje', 'recebi 180 do bar exemplo ontem, quanto falta?', 'quanto falta receber?', 'quanto falta o bar me pagar?',
                     'e se eu receber 500, quanto falta?', 'oi', '', 'cancela o último', 'quanto recebi esse mês?', None, 42):
            with self.subTest(text=text):
                self.assertFalse(chat_rules.asks_progress(text))

    def test_matches_what_interpret_answers_with_the_goal(self):
        for text in ('quanto falta?', 'como estou na meta?', 'meta batida?', 'quanto falta em turnos?'):
            with self.subTest(text=text):
                self.assertIn(say(text)['intent'], ('q_month_gap', 'q_goal_gap', 'q_progress', 'q_turns'))


class PurityAndTextsTest(unittest.TestCase):
    PHRASES = (PRINT, 'outra', 'Padaria Nova', 'por hora', '20', 'pular', 'Central 200 amanhã', 'quanto recebi do bar?', 'como estou na meta?',
               'e se eu quiser 30 mil até abril?', 'recebi 200 da rt e 20 de comissão', 'quem é você?', 'qual meu melhor mês?',
               'recebi 300 de freela da Empresa Beta hoje', 'entrei 18h10', 'outro local')

    def test_interpret_never_changes_state_or_draft(self):
        st, draft = state(), None
        for text in self.PHRASES:
            with self.subTest(text=text):
                before_state, before_draft = copy.deepcopy(st), copy.deepcopy(draft)
                result = chat_rules.interpret(text, st, draft)
                self.assertEqual((st, draft), (before_state, before_draft))
                self.assertLessEqual(len(result['reply']), chat_rules.REPLY_LIMIT)
                self.assertLessEqual(len(result['options']), chat_rules.MAX_OPTIONS)
                self.assertNotRegex(result['reply'], '[~≈]')
                draft = result['draft']

    def test_card_texts_say_fix_not_edit(self):
        with open(chat_rules.__file__, encoding='utf-8') as handle:
            source = handle.read()
        self.assertNotIn('toque em Editar', source)
        self.assertNotIn('“Editar”', source)
        self.assertIn('Se foi outro dia, toque em Corrigir.', say('recebi 200 da central freela')['reply'])

    def test_five_thousand_rows_stay_fast(self):
        """Medido em 30/12/2026: mesmo tempo da 3.15.0 (dd89b60) com 5 mil linhas. O limite aqui é largo, para máquina lenta."""
        st = state()
        st['ledger'] = [row(f'x{i}', f'Local Fictício {i % 40}', 10000 + i, 'received', received_on='2026-12-%02d' % (i % 23 + 1),
                            work_on='2026-12-%02d' % (i % 23 + 1)) for i in range(5000)] + st['ledger']
        start = time.perf_counter()
        for text in ('recebi 180 do bar exemplo ontem', 'quanto recebi do local fictício 3 esse mês?', 'quanto falta?', 'Local Fictício 7 200 amanhã'):
            chat_rules.interpret(text, st, None)
        self.assertLess(time.perf_counter() - start, 8.0)



# ---------------------------------------------------------------------------------------------------------------------------
# Fatia S1b: ajuda em níveis (C1), [Ainda não] dos pagamentos do dia (D6), rascunho pela metade (C3), nomes (D9, A4, pela S2),
# hábitos (D10, D3, pela S3), "igual ao de sexta passada" (A6), "oi rei" e "quase lá" (A9). As funções das outras fatias são
# trocadas por imitações (patch) para testar a fiação pelo contrato com ou sem o código delas; os testes que dependem do código
# real ficam marcados com skipUnless e rodam depois da integração.

def assistant(text):
    return {'id': 1, 'role': 'assistant', 'text': text, 'photo_ids': [], 'proposal': None}


def user(text):
    return {'id': 1, 'role': 'user', 'text': text, 'photo_ids': [], 'proposal': None}


def source_of(name, key=None, category='freelance', origin='cadastro'):
    return {'name': name, 'key': key or chat_rules._key(name), 'category': category, 'origin': origin}


class HelpLevelsTest(unittest.TestCase):
    """C1: o nível vem das respostas "não entendi" seguidas do Rei (state["messages"]), sem relógio e sem gravar."""

    def asked(self, *history):
        st = state()
        st['messages'] = list(history)
        return chat_rules.interpret('blablá xyz', st, None)

    def test_first_time_is_a_short_question(self):
        result = self.asked()
        self.assertEqual(result['reply'], 'Ainda não sei responder isso. Você quer lançar um valor, saber quanto falta ou cancelar um '
                                          'lançamento? Nada é gravado sem você confirmar no cartão.')
        self.assertEqual(labels(result), ['Fazer um registro', 'Quanto falta?'])
        self.assertFalse(result['understood'])

    def test_second_time_in_a_row_shows_examples_with_real_names(self):
        first = self.asked()
        result = self.asked(user('blablá'), assistant(first['reply']))
        self.assertTrue(result['reply'].startswith('Ainda não entendi. Tente assim'))
        self.assertEqual(result['options'][0], {'label': 'Recebi de Bar Exemplo hoje', 'value': 'recebi de Bar Exemplo hoje'})
        self.assertEqual(labels(result)[-2:], ['Quanto falta?', 'Fazer um registro'])
        # O exemplo clicável nunca traz valor inventado: o Rei pergunta o valor, e o cartão continua obrigatório.
        followed = chat_rules.interpret(result['options'][0]['value'], state(), None)
        self.assertIsNone(followed['proposal'])
        self.assertEqual(followed['draft']['asked'], 'amount')

    def test_third_time_offers_the_form_and_stays_there(self):
        first = self.asked()
        second = self.asked(user('a'), assistant(first['reply']))
        third = self.asked(user('a'), assistant(first['reply']), user('b'), assistant(second['reply']))
        self.assertTrue(third['reply'].startswith('Ainda não entendi. Pelo formulário'))
        self.assertEqual(third['options'], [{'label': 'Abrir formulário', 'value': chat_rules.FORM_LINK},
                                            {'label': 'Fazer um registro', 'value': 'fazer um registro'}])
        fourth = self.asked(user('a'), assistant(first['reply']), user('b'), assistant(second['reply']), user('c'), assistant(third['reply']))
        self.assertTrue(fourth['reply'].startswith('Ainda não entendi. Pelo formulário'))

    def test_an_understood_answer_in_between_resets_the_level(self):
        first = self.asked()
        result = self.asked(user('a'), assistant(first['reply']), user('quanto falta?'), assistant('Faltam R$ 100,00.'))
        self.assertTrue(result['reply'].startswith('Ainda não sei responder isso.'))

    def test_form_link_typed_is_answered_without_writing(self):
        result = chat_rules.interpret(chat_rules.FORM_LINK, state(), None)
        self.assertEqual((result['reply'], result['proposal']), (chat_rules.FORM_FALLBACK, None))
        self.assertTrue(chat_rules.FORM_LINK.startswith('#') and len(chat_rules.FORM_LINK) <= 40)


class NotYetTest(unittest.TestCase):
    """D6: [Ainda não] não grava nada; com pagamento de hoje pendente e outro horário pela frente, diz quando pergunta de novo."""

    def answer(self, payday, last_key='payday:2026-12-23:09'):
        st = state()
        st['rei'] = {'payday': payday}
        # A promessa só vale para o [Ainda não] da mensagem dos pagamentos do dia (tempo-ainda-nao-bom-dia).
        st['messages'] = [{'id': 1, 'role': 'assistant', 'text': 'Hoje tem R$ 200,00 de Clínica Sol para receber. Já caiu?',
                           'request_key': last_key, 'proposal': None}]
        return chat_rules.interpret('ainda não recebi', st, None)

    def test_next_slot_is_said(self):
        for slot, said in (('13', 'Certo, nada foi lançado. Pergunto de novo às 13h.'), ('19', 'Certo, nada foi lançado. Pergunto de novo às 19h.')):
            with self.subTest(slot=slot):
                result = self.answer({'date': '2026-12-23', 'next_slot': slot, 'items': ['e-1']})
                self.assertEqual((result['reply'], result['proposal'], result['draft']), (said, None, None))

    def test_without_item_or_slot_nothing_is_promised(self):
        for payday in ({'next_slot': None, 'items': ['e-1']}, {'next_slot': '13', 'items': []}, None):
            with self.subTest(payday=payday):
                self.assertEqual(self.answer(payday)['reply'], 'Certo, nada foi lançado.')
        self.assertEqual(chat_rules.interpret('ainda não recebi', state(), None)['reply'], 'Certo, nada foi lançado.')


class HalfDraftTest(unittest.TestCase):
    """C3: resumo, texto do aviso e retomada do rascunho parado. Nada é gravado; o servidor decide quando o rascunho está parado."""

    def draft(self, *texts):
        return say(*texts)['draft']

    def test_summary_and_text(self):
        d = self.draft('lança 200 da Central Freela Exemplo')
        self.assertEqual(chat_rules.draft_summary(d, state()), 'R$ 200,00 de Central Freela Exemplo')
        self.assertEqual(chat_rules.half_draft_text(d, state()),
                         'Aquele lançamento de R$ 200,00 de Central Freela Exemplo ficou pela metade. Quer terminar?')
        only_amount = self.draft('recebi 300')
        self.assertEqual(chat_rules.draft_summary(only_amount, state()), 'R$ 300,00')
        cadastro = self.draft('cadastrar empresa', 'freela', 'Padaria Exemplo')
        self.assertEqual(chat_rules.half_draft_text(cadastro, state()), 'Aquele cadastro de “Padaria Exemplo” ficou pela metade. Quer terminar?')

    def test_nothing_to_summarize(self):
        for draft in (None, {}, chat_rules._new_draft(None, state()), {'intent': 'cancel_pick', 'candidates': ['x']}, 'texto'):
            with self.subTest(draft=draft):
                self.assertIsNone(chat_rules.draft_summary(draft, state()))
                self.assertIsNone(chat_rules.half_draft_text(draft, state()))

    def test_resume_asks_the_open_question_again(self):
        d = self.draft('lança 200 da Central Freela Exemplo')
        resumed = chat_rules.resume_draft(d, state())
        self.assertTrue(resumed['reply'].startswith('Vamos terminar. Anotei: Central Freela Exemplo · R$ 200,00.'))
        self.assertEqual(resumed['draft']['asked'], d['asked'])
        self.assertEqual(resumed['options'], chat_rules.interpret('lança 200 da Central Freela Exemplo', state(), None)['options'])
        self.assertEqual(resumed['draft']['asked_options'], chat_rules._clean_asked_options(resumed['options']))
        self.assertIsNone(resumed['proposal'])
        guided = chat_rules.resume_draft(self.draft('fazer um registro', 'Freelance', 'Bar Exemplo'), state())
        self.assertTrue(guided['reply'].startswith('Vamos terminar. Valor fixo ou por hora?'))
        cadastro = chat_rules.resume_draft(self.draft('cadastrar empresa', 'freela', 'Padaria Exemplo'), state())
        self.assertEqual(cadastro['reply'], 'Vamos terminar. Paga por hora ou valor fixo por trabalho?')

    def test_resume_without_a_valid_draft(self):
        for draft in (None, {'intent': 'cancel_pick'}, {**chat_rules._new_draft(None, state()), 'day': '2026-12-22', 'amount': '200.00'}):
            with self.subTest(draft=draft):
                result = chat_rules.resume_draft(draft, state())
                self.assertEqual((result['reply'], result['proposal'], result['draft']), (chat_rules.NO_HALF_DRAFT, None, None))

    def test_buttons_reaching_the_interpreter(self):
        for value in (chat_rules.RESUME_VALUE, chat_rules.DROP_HALF_VALUE):
            with self.subTest(value=value):
                self.assertEqual(chat_rules.interpret(value, state(), None)['reply'], 'Não há lançamento pela metade agora.')
        d = self.draft('lança 200 da Central Freela Exemplo')
        dropped = chat_rules.interpret(chat_rules.DROP_HALF_VALUE, state(), d)
        self.assertEqual((dropped['reply'], dropped['draft']), ('Certo, deixei de lado. Nada foi lançado.', None))
        resumed = chat_rules.interpret(chat_rules.RESUME_VALUE, state(), d)
        self.assertTrue(resumed['reply'].startswith('Vamos terminar.'))

    def test_pure(self):
        d = self.draft('lança 200 da Central Freela Exemplo')
        st, frozen = state(), copy.deepcopy(d)
        before = copy.deepcopy(st)
        chat_rules.resume_draft(d, st)
        chat_rules.half_draft_text(d, st)
        self.assertEqual((d, st), (frozen, before))


class FakeNames:
    """Imitação do contrato 6.2 (rei_names): "hospital exmplo" e "bar exemplu" são aproximados; "barzinho" é apelido."""

    @staticmethod
    def resolve(term, sources, aliases):
        key = chat_rules._key(term)
        targets = {'bar exemplu': 'Bar Exemplo', 'restaurante dleta': 'Restaurante Delta', 'clinica sel': 'Bar Exemplo'}
        if key in targets:
            match = source_of(targets[key])
            return {'kind': 'approx', 'match': match, 'candidates': [match]}
        if key == 'barzinho' and aliases:
            match = source_of('Bar Exemplo')
            return {'kind': 'alias', 'match': match, 'candidates': [match]}
        if key == 'centrl':
            found = [source_of('Café Central'), source_of('Central Freela Exemplo')]
            return {'kind': 'ambiguous', 'match': None, 'candidates': found}
        return {'kind': 'none', 'match': None, 'candidates': []}

    @staticmethod
    def learnable(term, match):
        return chat_rules._key(term) != 'clinica sel'


def fake_names():
    return patch.multiple(chat_rules.rei_names, resolve=FakeNames.resolve, learnable=FakeNames.learnable, create=True)


class NamesWiringTest(unittest.TestCase):
    """D9 e A4 pela S2: o aproximado sempre pergunta; [Sim, sempre] leva o apelido no cartão (gravado só no Confirmar)."""

    def test_approx_asks_and_never_goes_to_the_card(self):
        with fake_names():
            asked = say('recebi 150 do restaurante dleta hoje')
        self.assertIsNone(asked['proposal'])
        self.assertEqual(asked['draft']['asked'], 'approx')
        self.assertIn('Você quis dizer Restaurante Delta?', asked['reply'])
        self.assertEqual(asked['options'], [{'label': 'Sim, sempre', 'value': 'sim, sempre'}, {'label': 'Só dessa vez', 'value': 'só dessa vez'},
                                            {'label': 'Empresa nova', 'value': 'empresa nova'}])

    def test_always_takes_the_alias_to_the_card(self):
        with fake_names():
            card = say('recebi 150 do restaurante dleta hoje', 'sim, sempre')
        self.assertEqual(card['proposal']['source'], 'Restaurante Delta')
        self.assertEqual(card['proposal']['alias'], {'term': 'restaurante dleta', 'target': 'Restaurante Delta', 'target_key': 'restaurante delta',
                                                     'workplace_id': None})
        self.assertIn('Da próxima vez, “restaurante dleta” será Restaurante Delta. Dá para remover em Ajustes.', card['reply'])

    def test_just_once_and_new_company(self):
        with fake_names():
            once = say('recebi 150 do restaurante dleta hoje', 'só dessa vez')
            new = say('recebi 150 do restaurante dleta hoje', 'empresa nova')
            ordinal = say('recebi 150 do restaurante dleta hoje', 'o segundo')
        self.assertEqual(once['proposal']['source'], 'Restaurante Delta')
        self.assertNotIn('alias', once['proposal'])
        self.assertEqual(ordinal['proposal']['source'], 'Restaurante Delta')
        self.assertNotIn('alias', ordinal['proposal'])
        self.assertIsNone(new['proposal'])
        self.assertEqual((new['draft']['source'], new['draft']['asked']), ('Restaurante Dleta', 'category'))

    def test_short_word_changed_has_no_always(self):
        with fake_names():
            asked = say('recebi 150 da clinica sel hoje')
        self.assertEqual(labels(asked), ['Só dessa vez', 'Empresa nova'])

    def test_known_alias_is_used_and_said(self):
        st = state()
        st['aliases'] = [{'key': 'barzinho', 'alias': 'barzinho', 'target': 'Bar Exemplo', 'target_key': 'bar exemplo', 'workplace_id': 'bar-exemplo',
                          'created_at': '2026-12-20T10:00:00-03:00'}]
        with fake_names():
            result = say('recebi 150 do barzinho hoje', 'não', st=st)
        self.assertEqual(result['proposal']['source'], 'Bar Exemplo')
        self.assertNotIn('alias', result['proposal'])
        self.assertIn('Usei Bar Exemplo, o nome que o Rei conhece por “Barzinho”.', result['reply'])

    def test_two_close_names_ask_which(self):
        with fake_names():
            asked = say('recebi 150 do centrl hoje')
        self.assertIsNone(asked['proposal'])
        self.assertIn('Qual delas: Café Central ou Central Freela Exemplo?', asked['reply'])
        self.assertEqual(labels(asked)[-1], 'Outra empresa')

    def test_typo_after_other_company_asks_too(self):
        with fake_names():
            asked = say('recebi 300', 'outra', 'bar exemplu')
        self.assertIn('Já existe “Bar Exemplo”. É ela ou uma empresa nova, “Bar Exemplu”?', asked['reply'])

    def test_query_with_typo_asks_and_resends_the_whole_question(self):
        with fake_names():
            asked = say('quanto recebi do restaurante dleta esse mês?')
        self.assertIsNone(asked['proposal'])
        self.assertEqual(asked['reply'], 'Não achei “Restaurante Dleta”. Você quis dizer Restaurante Delta?')
        self.assertEqual(asked['options'][0], {'label': 'Restaurante Delta', 'value': 'quanto recebi do Restaurante Delta esse mês?'})
        self.assertIn('Restaurante Delta você recebeu', say(asked['options'][0]['value'])['reply'])

    def test_stub_or_error_keeps_the_conversation(self):
        def broken(*args):
            raise RuntimeError('falha fictícia')
        with patch.object(chat_rules.rei_names, 'resolve', broken):
            result = say('recebi 150 do restaurante dleta hoje')
        self.assertNotEqual((result['draft'] or {}).get('asked'), 'approx')

    @unittest.skipUnless(chat_rules._resolve_name('restaurante dleta', state())['kind'] == 'approx', 'resolvedor da S2 ainda é o stub')
    def test_real_resolver(self):
        asked = say('recebi 150 do restaurante dleta hoje')
        self.assertEqual(asked['draft']['asked'], 'approx')
        card = say('recebi 150 do restaurante dleta hoje', 'sim, sempre')
        self.assertEqual(card['proposal']['alias']['target'], 'Restaurante Delta')


class HabitsWiringTest(unittest.TestCase):
    """D10 e D3 pela S3: valor e prazo de costume (e o salário guardado) só como primeiro botão; nada é presumido em silêncio."""

    def habit(self, amount=None, term=None, term_from=None):
        return patch.object(chat_rules.rei_habits, 'compute', lambda st, source: {'amount_cents': amount, 'amount_samples': 3 if amount else 0,
                                                                                  'term_days': term, 'term_from': term_from})

    def test_usual_amount_is_the_first_button(self):
        with self.habit(amount=27500):
            asked = say('fiz um freela no Bar Exemplo ontem, vão me pagar')
        self.assertEqual(asked['draft']['asked'], 'amount')
        self.assertEqual(asked['options'][0], {'label': 'R$ 275,00 (de costume)', 'value': 'R$ 275,00'})
        self.assertEqual(labels(asked)[-1], 'Outro valor')
        self.assertLessEqual(len(asked['options']), chat_rules.MAX_OPTIONS)

    def test_usual_term_is_the_first_date_button_and_goes_to_the_card_note(self):
        with self.habit(term=10, term_from='acordo'):
            asked = say('fiz um freela de 275 no Bar Exemplo ontem, vão me pagar')
            self.assertEqual(asked['draft']['asked'], 'date')
            self.assertEqual(asked['options'][0], {'label': '01/01 (prazo do acordo)', 'value': '01/01'})
            card = say('fiz um freela de 275 no Bar Exemplo ontem, vão me pagar', '01/01')
        self.assertEqual(card['proposal']['date'], '2027-01-01')
        self.assertIn('Usei o prazo do acordo com Bar Exemplo: 10 dias depois do trabalho.', card['reply'])
        with self.habit(term=10, term_from='historico'):
            other = say('fiz um freela de 275 no Bar Exemplo ontem, vão me pagar', 'amanhã')
        self.assertNotIn('prazo', other['reply'])

    def test_past_term_is_not_offered(self):
        with self.habit(term=0, term_from='historico'):
            asked = say('fiz um freela de 275 no Bar Exemplo dia 10/12, vão me pagar')
        self.assertNotIn('prazo', ' '.join(labels(asked)))

    def test_saved_salary_becomes_buttons(self):
        st = state()
        st['salary_sources'] = [{'key': 'empresa beta', 'name': 'Empresa Beta', 'amount_cents': 250000, 'pay_day': 5, 'created_at': 'x'}]
        asked = say('recebi o salário da Empresa Beta', st=st)
        self.assertEqual(asked['options'][0], {'label': 'R$ 2.500,00 (cadastro)', 'value': 'R$ 2.500,00'})
        later = say('vou receber o salário da Empresa Beta de 2500', st=st)
        self.assertEqual(later['draft']['asked'], 'date')
        self.assertEqual(later['options'][0], {'label': '05/01 (dia de costume)', 'value': '05/01'})

    def test_pay_day_dates(self):
        self.assertEqual(chat_rules._pay_day_date('2026-12-23', 5, past=True).isoformat(), '2026-12-05')
        self.assertEqual(chat_rules._pay_day_date('2026-12-23', 5, past=False).isoformat(), '2027-01-05')
        self.assertEqual(chat_rules._pay_day_date('2027-02-10', 31, past=False).isoformat(), '2027-02-28')
        self.assertEqual(chat_rules._pay_day_date('2027-01-03', 5, past=True).isoformat(), '2026-12-05')


def like_rows(*rows):
    return patch.object(chat_rules.rei_habits, 'like_entries', lambda st, day, key=None: [r for r in rows if r['work_on'] == day
                                                                                         and (key is None or chat_rules._key(r['source']) == key)])


class LikeLastFridayTest(unittest.TestCase):
    """A6, regra da S0 (seção 6.4): copia só a origem e o valor de UM trabalho; situação e data sempre perguntadas."""

    FRIDAY = '2026-12-18'  # a sexta passada de quarta, 23/12/2026

    def test_copies_source_and_amount_and_asks_the_rest(self):
        with like_rows(row('e-bar-180', 'Bar Exemplo', 18000, 'received', received_on=self.FRIDAY, work_on=self.FRIDAY)):
            asked = say('lança igual ao de sexta passada')
            self.assertIsNone(asked['proposal'])
            self.assertEqual(asked['draft']['asked'], 'intent')
            self.assertTrue(asked['reply'].startswith('Copiei de Bar Exemplo · 18/12.'))
            self.assertEqual(labels(asked), ['Já recebi', 'Vou receber depois', 'É um trabalho agendado'])
            received = say('lança igual ao de sexta passada', 'já recebi')
            self.assertEqual(received['draft']['asked'], 'date')  # recebido: o dia também é perguntado
            card = say('lança igual ao de sexta passada', 'já recebi', 'hoje', 'não')
        self.assertEqual((card['proposal']['kind'], card['proposal']['source'], card['proposal']['amounts'], card['proposal']['date']),
                         ('payment', 'Bar Exemplo', ['180.00'], '2026-12-23'))
        self.assertIn('Copiei de Bar Exemplo · 18/12.', card['reply'])

    def test_hourly_or_commission_never_copies_the_value(self):
        with like_rows(row('e-rt', 'RT166', 20000, 'received', received_on='2026-12-20', work_on='2026-12-20')):
            counter = say('lança igual ao de domingo')
        self.assertIsNone(counter['proposal'])
        self.assertIn('use o contador', counter['reply'])
        st = state()
        st['workplaces'].append({'id': 'h', 'name': 'Hotel Exemplo', 'mode': 'hourly', 'amount_cents': 4000, 'commission_divisor': None})
        with like_rows(row('e-h', 'Hotel Exemplo', 16000, 'received', received_on=self.FRIDAY, work_on=self.FRIDAY)):
            hourly = say('lança igual ao de sexta', st=st)
        self.assertIsNone(hourly['draft'].get('amount'))
        self.assertEqual(hourly['draft']['asked'], 'amount')

    def test_none_and_several(self):
        with like_rows():
            none = say('lança igual ao de sexta passada')
        self.assertEqual((none['reply'], none['proposal'], none['draft']), ('Não achei trabalho em 18/12. Nada foi lançado.', None, None))
        rows = (row('a', 'Bar Exemplo', 18000, 'received', work_on=self.FRIDAY), row('b', 'Evento Alfa', 30000, 'received', work_on=self.FRIDAY))
        with like_rows(*rows):
            asked = say('lança igual ao de sexta passada')
            self.assertEqual(asked['reply'], 'Em 18/12 há 2 trabalhos. Qual deles?')
            self.assertEqual(asked['options'], [{'label': 'R$ 180,00 · Bar Exemplo', 'value': '1'}, {'label': 'R$ 300,00 · Evento Alfa', 'value': '2'}])
            st = state()
            st['ledger'] += [dict(r) for r in rows]
            picked = say('lança igual ao de sexta passada', 'o segundo', st=st)
            only_bar = say('repete o de sexta do Bar Exemplo')
        self.assertTrue(picked['reply'].startswith('Copiei de Evento Alfa · 18/12.'))
        self.assertTrue(only_bar['reply'].startswith('Copiei de Bar Exemplo · 18/12.'))

    def test_same_work_twice_is_one_choice(self):
        rows = (row('a', 'Bar Exemplo', 18000, 'received', work_on=self.FRIDAY), row('b', 'Bar Exemplo', 18000, 'pending', work_on=self.FRIDAY))
        with like_rows(*rows):
            self.assertTrue(say('lança igual ao de sexta passada')['reply'].startswith('Copiei de Bar Exemplo · 18/12.'))

    def test_not_a_copy(self):
        for text in ('recebi 200 igual ao de sexta', 'é igual?', 'recebi 200 no mesmo lugar', 'igual ao de amanhã'):
            with self.subTest(text=text):
                self.assertNotIn('Copiei de', say(text)['reply'])

    def test_last_weekday_is_strictly_before(self):
        self.assertEqual(chat_rules.rei_habits.last_weekday('2026-12-23', 4), '2026-12-18')
        self.assertEqual(chat_rules.rei_habits.last_weekday('2026-12-25', 4), '2026-12-18')


class VoiceTest(unittest.TestCase):
    """A9: "oi rei" com o nome e o progresso e "quase lá", pelo catálogo da S3; sem catálogo, o texto de sempre."""

    def test_greeting_with_catalog(self):
        picks = {'greeting': 'Oi, Pessoa!', 'progress': 'Dezembro está em 19%: faltam R$ 2.430,00. Bora fechar? 📈'}
        with patch.object(chat_rules.rei_voice, 'pick', lambda kind, day, ctx=None, salt='': picks.get(kind, '')), \
                patch.object(chat_rules.rei_voice, 'near_goal', lambda st: False):
            result = say('oi rei')
        self.assertEqual(result['reply'], 'Oi, Pessoa! Dezembro está em 19%: faltam R$ 2.430,00. Bora fechar? 📈')
        self.assertEqual(result['intent'], 'greeting')

    def test_greeting_without_catalog(self):
        with patch.object(chat_rules.rei_voice, 'pick', lambda *a, **k: ''):
            self.assertEqual(say('oi rei')['reply'], 'Olá! Posso lançar um trabalho, cancelar o último lançamento ou dizer quanto falta.')

    def test_near_goal_in_the_goal_answer(self):
        with patch.object(chat_rules.rei_voice, 'pick', lambda kind, day, ctx=None, salt='': 'Quase lá!' if kind == 'near' else ''), \
                patch.object(chat_rules.rei_voice, 'near_goal', lambda st: True):
            self.assertTrue(say('como estou na meta?')['reply'].endswith(' Quase lá!'))
        with patch.object(chat_rules.rei_voice, 'near_goal', lambda st: False):
            self.assertNotIn('Quase', say('como estou na meta?')['reply'])

    def test_who_never_says_without_ai(self):
        with patch.object(chat_rules.rei_voice, 'pick', lambda *a, **k: 'Sou o Rei. Funciono por regras, sem IA.'):
            self.assertEqual(say('quem é você?')['reply'], chat_rules.WHO_TEXT)


if __name__ == '__main__':
    unittest.main()
