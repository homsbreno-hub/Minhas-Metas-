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


if __name__ == '__main__':
    unittest.main()
