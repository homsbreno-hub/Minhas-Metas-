"""Rei 2 (3.15.0), fatia S1b: o corpus rei2-corpus-2 contra ``chat_rules.interpret`` e a integração da linguagem do Rei.

Dados fictícios. O retrato é montado como o de ``tests/test_chat_rules.make_state`` e os campos monthly_* saem do cálculo oficial
(``calculations.goal_totals``), nunca à mão. Os casos de servidor (R10, R11 e R13: rascunho parado, asked_message_id e mensagem de
sistema do painel) são da S2. Onde o esperado do corpus pede uma regra de negócio que não existe, o teste confere o
comportamento atual e o motivo fica em ``DIVERGENCIAS`` (relatado à coordenação).
"""
import copy
import json
import os
import re
import sys
import unittest
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import calculations  # noqa: E402
import chat_rules  # noqa: E402
from chat_rules import interpret  # noqa: E402

with open(os.path.join(ROOT, 'tests', 'fixtures', 'rei2_corpus.json'), encoding='utf-8') as handle:
    CORPUS = json.load(handle)
FIXTURE = CORPUS['fixture']
TODAY = FIXTURE['date']
SERVIDOR = {'R10', 'R11', 'R13'}  # S2: dependem do servidor (DRAFT_IDLE, asked_message_id, mensagens de sistema)

# Esperado do corpus que pede regra nova (não inventada aqui). Cada item troca o "esperado" do caso pelo que o código faz, com o motivo.
DIVERGENCIAS = {
    'I04': ('Trabalho a receber de freelance pergunta o dia do trabalho antes do dia do pagamento (_missing_fields); trocar a ordem não '
            'está no plano. A pergunta da data vem depois, com os botões de data.',
            {'proposta': None, 'pergunta': 'work_date', 'botoes_rotulo_regex': r'^(Hoje|Ontem|Anteontem) \(\d{2}/\d{2}\)$'}),
    'R05': ('Mesmo motivo de I04: com a data do pagamento respondida, o Rei ainda pergunta o dia do trabalho (ou "pular").',
            {'proposta': None, 'pergunta': 'work_date', 'rascunho': {'date': '2026-12-30', 'intent': 'pending'}}),
    'R07': ('"não" a "Já recebi?" vale como "ainda não" (a receber), mas o trabalho a receber de freelance ainda pergunta o dia do '
            'trabalho, então não há cartão neste passo. Nunca vira recebimento.',
            {'proposta': None, 'pergunta': 'work_date', 'rascunho': {'intent': 'pending'}, 'nunca_kind': ['payment']}),
    'M01': ('chat_memory (contrato 2) não traz o tipo do último lançamento, e "e amanhã mais 150" não tem verbo: o Rei usa o lugar '
            'guardado e pergunta a situação, em vez de presumir recebido, a receber ou agendado.',
            {'proposta': None, 'pergunta': 'intent', 'resposta_contem': ['Clínica Sol'],
             'rascunho': {'source': 'Clínica Sol', 'amount': '150.00', 'work_date': '2026-12-30'}}),
}


def _row(row):
    base = {'label': 'Registro fictício', 'received_on': None, 'due_on': None, 'work_on': None, 'shift_id': None,
            'created_at': '2026-12-01T10:00:00-03:00', 'request_key': 'k-' + row['id'], 'revision': 0, 'notes': '',
            'received_date_exact': True}
    base.update(row)
    base['income_category'] = row.get('category', 'freelance')
    return base


def corpus_state(case=None, memory=False):
    """Retrato fictício do corpus (terça, 29/12/2026), com os acréscimos do caso."""
    ctx = (case or {}).get('contexto') or {}
    ledger = [_row(r) for r in FIXTURE['ledger'] + ctx.get('ledger_extra', [])]
    totals = calculations.goal_totals(ledger, TODAY, '2026-10-01', '2026-12-31', 3000000, FIXTURE['monthly_target_cents'])
    state = {'date': TODAY, 'month': FIXTURE['month'], 'month_end': '2026-12-31', 'owner': FIXTURE['owner'], 'due': [],
             'workplaces': [{'id': 'w%d' % i, 'name': n, 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None}
                            for i, n in enumerate(FIXTURE['workplaces'])],
             'schedule': [], 'pending_proposals': [], 'goal_id': 'base', 'goal_cents': 3000000, 'goal_start': '2026-10-01',
             'goal_start_estimated': False, 'deadline': '2026-12-31', 'goal_days_remaining': 2, 'goal_days_elapsed': 89,
             'monthly_target_cents': FIXTURE['monthly_target_cents'], 'ledger': ledger, 'active_shift': None, 'messages': [],
             'monthly_goals': {FIXTURE['month']: FIXTURE['monthly_target_cents']}, 'chat_memory': None}
    state.update(totals)
    last = ctx.get('ultima_mensagem_do_rei')
    if last:
        card = dict(last['proposta'])
        state['messages'] = [{'id': 11, 'role': 'user', 'text': 'Mensagem fictícia.', 'photo_ids': [], 'proposal': None},
                             {'id': 12, 'role': 'assistant', 'text': 'Confira o cartão.', 'photo_ids': [], 'proposal': card}]
        state['pending_proposals'] = [card]
    if 'chat_memory' in ctx and ctx['chat_memory'] is not None:
        mem = ctx['chat_memory']
        # O servidor (S2) devolve null depois do DRAFT_IDLE (30 min): o caso com "min_atras" 31 chega aqui como null.
        if mem.get('min_atras', 0) < 30:
            state['chat_memory'] = {'source': mem['source'], 'source_key': chat_rules._key(mem['source']), 'date': mem['date'],
                                    'amount_cents': mem['amount_cents'], 'at': '2026-12-29T09:55:00-03:00'}
    return state


def rei3_expected(case_id):
    """Rei 3 (D9, S2): com o resolvedor de nomes da S2 no lugar, "hospital exmplo" (T02) vira a pergunta "Você quis dizer Hospital
    Exemplo?", sem cartão (o aproximado nunca vai direto ao cartão). Com o stub, segue o esperado da Rei 2 (pergunta o tipo)."""
    if case_id == 'T02' and chat_rules._resolve_name('hospital exmplo', corpus_state())['kind'] == 'approx':
        return {'proposta': None, 'pergunta': 'approx', 'nunca_amount_cents': [100], 'resposta_contem': ['Você quis dizer Hospital Exemplo?']}
    return None


def corpus_draft(ctx, state):
    """O rascunho do corpus no formato gravado (valor em texto, como chat_rules._money_str)."""
    if ctx is None:
        return None
    draft = chat_rules._new_draft(ctx.get('intent'), state)
    draft.update(copy.deepcopy(ctx))
    if isinstance(draft.get('amount'), int):
        draft['amount'] = chat_rules._money_str(draft['amount'])
    return draft


def run_case(case):
    state = corpus_state(case)
    draft = corpus_draft((case.get('contexto') or {}).get('rascunho'), state)
    before = (copy.deepcopy(state), copy.deepcopy(draft))
    result = interpret(case['entrada'], state, draft)
    return result, state, before, (state, draft)


def cents(value):
    return int(Decimal(str(value)) * 100) if isinstance(value, str) else value


def amount_of(proposal, state):
    if proposal.get('amounts'):
        return cents(proposal['amounts'][0])
    if proposal.get('kind') == 'receive':
        return next((r['amount_cents'] for r in state['ledger'] if r['id'] == proposal.get('entry_id')), None)
    return proposal.get('amount_cents')


def problems(case, expected, result, state):
    """O que diverge do esperado (lista vazia quando bate)."""
    errors, proposal = [], result['proposal']
    labels = [o['label'] for o in result['options']]
    values = [o['value'] for o in result['options']]
    draft = result['draft'] or {}
    if 'proposta' in expected:
        if expected['proposta'] is None:
            if proposal:
                errors.append('proposta inesperada %s' % proposal)
        elif not proposal:
            errors.append('sem proposta (%r)' % result['reply'])
        else:
            for key, value in expected['proposta'].items():
                got = amount_of(proposal, state) if key == 'amount_cents' else proposal.get(key)
                if got != value:
                    errors.append('%s=%r (esperado %r)' % (key, got, value))
    seen = []
    if proposal:
        seen.append(amount_of(proposal, state))
    if draft.get('amount'):
        seen.append(chat_rules._parse_number(draft['amount']))
    for value in expected.get('nunca_amount_cents', []):
        if value in seen:
            errors.append('valor proibido %s' % value)
    if 'pergunta' in expected and draft.get('asked') != expected['pergunta']:
        errors.append('pergunta=%r' % draft.get('asked'))
    for label in expected.get('botoes_incluem', []):
        if label not in labels:
            errors.append('sem botão %r (há %s)' % (label, labels))
    for value in expected.get('botoes_incluem_valor', []):
        if value not in values:
            errors.append('sem valor %r (há %s)' % (value, values))
    if 'botoes_rotulo_regex' in expected:
        if not labels:
            errors.append('sem botões')
        for label in labels:
            if not re.match(expected['botoes_rotulo_regex'], label):
                errors.append('rótulo %r fora do formato' % label)
    if 'botoes_max' in expected and len(labels) > expected['botoes_max']:
        errors.append('%d botões' % len(labels))
    for text in expected.get('resposta_contem', []):
        if text not in result['reply']:
            errors.append('resposta sem %r: %r' % (text, result['reply']))
    for text in expected.get('resposta_nao_contem', []):
        if text.lower() in result['reply'].lower():
            errors.append('resposta com %r' % text)
    if 'intent' in expected and result['intent'] != expected['intent']:
        errors.append('intent=%s' % result['intent'])
    if 'discard' in expected and result['discard'] != expected['discard']:
        errors.append('discard=%r' % result['discard'])
    if 'proposta_kind_em' in expected and (not proposal or proposal.get('kind') not in expected['proposta_kind_em']):
        errors.append('kind=%r' % (proposal or {}).get('kind'))
    for kind in expected.get('nunca_kind', []):
        if proposal and proposal.get('kind') == kind:
            errors.append('kind proibido %s' % kind)
    for key, value in (expected.get('rascunho') or {}).items():
        if draft.get(key) != value:
            errors.append('rascunho.%s=%r' % (key, draft.get(key)))
    return errors


class CorpusTest(unittest.TestCase):
    """Todo o corpus (53 casos), menos os 3 de servidor, com as divergências registradas."""

    def test_corpus_is_the_copy_with_53_cases(self):
        self.assertEqual(CORPUS['versao'], 'rei2-corpus-2')
        self.assertEqual(len(CORPUS['casos']), 53)
        self.assertEqual(len({c['id'] for c in CORPUS['casos']}), 53)

    def test_fixture_totals_come_from_the_official_calculation(self):
        state = corpus_state()
        self.assertEqual((state['monthly_target_cents'], state['monthly_received_cents'], state['monthly_pending_cents']),
                         (FIXTURE['monthly_target_cents'], FIXTURE['monthly_received_cents'], FIXTURE['monthly_pending_cents']))

    def test_every_case(self):
        for case in CORPUS['casos']:
            if case['id'] in SERVIDOR:
                continue
            with self.subTest(case=case['id'], entrada=case['entrada']):
                result, state, before, after = run_case(case)
                expected = rei3_expected(case['id']) or (DIVERGENCIAS[case['id']][1] if case['id'] in DIVERGENCIAS else case['esperado'])
                self.assertEqual(problems(case, expected, result, state), [])
                # Regras que valem para todo caso: interpret é pura, nunca devolve a marca interna e o rascunho fica nos limites.
                self.assertEqual(before, after)
                draft = result['draft'] or {}
                self.assertNotIn(chat_rules._LINEAGE, draft)
                self.assertLessEqual(len(draft.get('asked_options') or []), 8)
                self.assertLessEqual(len(draft.get('trail') or []), 5)
                if draft:
                    self.assertLess(len(json.dumps(draft, ensure_ascii=False)), 1800)

    def test_divergences_only_cover_cases_that_still_diverge(self):
        """Se um caso passar a bater com o esperado original, a divergência sai daqui (e do relatório)."""
        for case_id in DIVERGENCIAS:
            case = next(c for c in CORPUS['casos'] if c['id'] == case_id)
            result, state, _, _ = run_case(case)
            self.assertNotEqual(problems(case, case['esperado'], result, state), [], case_id)

    def test_corrections_e07_e10_never_read_mil_e_duzentos_as_mil(self):
        for case_id in ('E07', 'E10'):
            case = next(c for c in CORPUS['casos'] if c['id'] == case_id)
            result, state, _, _ = run_case(case)
            self.assertEqual(problems(case, case['esperado'], result, state), [], case_id)
            self.assertNotIn('R$ 1.000,00', result['reply'])


def answer_flow(*texts, state=None):
    """Conversa de várias mensagens, cada resposta com o rascunho da anterior (como o servidor grava)."""
    state = state or corpus_state()
    draft, result = None, None
    for text in texts:
        result = interpret(text, state, draft)
        draft = result['draft']
    return result


class ShortAnswerTest(unittest.TestCase):
    def test_ordinal_picks_the_button_the_question_showed(self):
        asked = interpret('recebi 300', corpus_state(), None)
        self.assertEqual(asked['draft']['asked'], 'source')
        self.assertEqual(asked['draft']['asked_options'], [{'label': o['label'], 'value': o['value']} for o in asked['options']])
        second = asked['options'][1]['value']
        for text in ('o segundo', 'a segunda', '2', '2ª opção', 'segundo'):
            with self.subTest(text=text):
                picked = interpret(text, corpus_state(), asked['draft'])
                self.assertEqual(picked['proposal']['source'], second)
                self.assertEqual(picked['proposal']['amounts'], ['300.00'])
        # Rei 3 (pedido 1): o último botão é sempre "Outra empresa"; "o último" o escolhe e o Rei pede o nome, sem cartão.
        self.assertEqual(asked['options'][-1], {'label': 'Outra empresa', 'value': 'outra'})
        last = interpret('o último', corpus_state(), asked['draft'])
        self.assertEqual((last['proposal'], last['draft']['asked'], last['draft']['typing_source'], last['options']), (None, 'source', True, []))
        self.assertIn('Qual o nome da empresa?', last['reply'])
        named = interpret(asked['options'][-2]['value'], corpus_state(), asked['draft'])
        self.assertEqual(named['proposal']['source'], asked['options'][-2]['value'])

    def test_out_of_range_ordinal_keeps_the_question_and_never_makes_a_company(self):
        asked = interpret('recebi 300', corpus_state(), None)
        result = interpret('o oitavo', corpus_state(), asked['draft'])
        self.assertIsNone(result['proposal'])
        self.assertIn('Só há 6 opções.', result['reply'])  # 5 empresas e "Outra empresa" (Rei 3, pedido 1)
        self.assertEqual((result['draft']['asked'], result['draft']['source']), ('source', None))
        # Rascunho antigo, sem asked_options: "o segundo" nunca vira a empresa "Segundo".
        old = dict(asked['draft'])
        old.pop('asked_options')
        result = interpret('o segundo', corpus_state(), old)
        self.assertIsNone(result['proposal'])
        self.assertEqual((result['draft']['asked'], result['draft']['source']), ('source', None))
        self.assertNotIn('Segundo', json.dumps(result, ensure_ascii=False))

    def test_weekday_answers_are_dates_not_ordinals(self):
        booked = answer_flow('vou trabalhar no plantão norte', '200', 'sexta')
        self.assertEqual((booked['proposal']['kind'], booked['proposal']['work_date']), ('scheduled', '2027-01-01'))
        asked = interpret('recebi 300', corpus_state(), None)
        friday = interpret('sexta', corpus_state(), asked['draft'])
        self.assertEqual((friday['proposal'], friday['draft']['date'], friday['draft']['asked']), (None, '2026-12-25', 'source'))
        self.assertNotIn('opções', friday['reply'])

    def test_amount_in_words_answers_the_amount_question(self):
        asked = interpret('recebi do hospital exemplo hoje', corpus_state(), None)
        self.assertEqual(asked['draft']['asked'], 'amount')
        for text, expected in (('duzentos e cinquenta', ['250.00']), ('mil e duzentos', ['1200.00']), ('foi duzentos', ['200.00']),
                               ('R$ 1.000,00', ['1000.00'])):
            with self.subTest(text=text):
                self.assertEqual(interpret(text, corpus_state(), asked['draft'])['proposal']['amounts'], expected)

    def test_ordinals_never_pick_on_the_amount_question(self):
        asked = interpret('recebi do hospital exemplo hoje', corpus_state(), None)
        self.assertEqual([o['label'] for o in asked['options']], ['R$ 1.000,00', 'Outro valor'])
        for text in ('o primeiro', 'o último', 'a primeira'):
            with self.subTest(text=text):
                result = interpret(text, corpus_state(), asked['draft'])
                self.assertIsNone(result['proposal'])
                self.assertIsNone(result['draft']['amount'])
        self.assertEqual(interpret('1', corpus_state(), asked['draft'])['proposal']['amounts'], ['1.00'])

    def test_other_amount_button_asks_the_number_without_counting_a_miss(self):
        asked = interpret('trabalhei sexta no plantão norte', corpus_state(), None)
        self.assertEqual(asked['options'][-1], {'label': 'Outro valor', 'value': 'outro valor'})
        other = interpret('outro valor', corpus_state(), asked['draft'])
        self.assertEqual((other['reply'], other['proposal'], other['draft']['misses'], other['draft']['asked']),
                         ('Qual o valor? Escreva só o número, como 250.', None, 0, 'amount'))
        self.assertEqual(other['draft']['asked_options'], asked['draft']['asked_options'])

    def test_amount_buttons_bring_recent_distinct_values_of_the_company(self):
        state = corpus_state()
        state['ledger'] += [_row({'id': 'x%d' % i, 'source': 'Hospital Exemplo', 'status': 'received', 'amount_cents': v,
                                  'received_on': '2026-12-0%d' % (i + 1)}) for i, v in enumerate((50000, 100000, 70000, 90000))]
        asked = interpret('recebi do hospital exemplo hoje', state, None)
        self.assertEqual([o['label'] for o in asked['options']], ['R$ 1.000,00', 'R$ 500,00', 'R$ 700,00', 'Outro valor'])

    def test_yes_and_no_on_the_situation_question(self):
        asked = interpret('lança 180 da clínica lua ontem', corpus_state(), None)
        self.assertEqual(asked['draft']['asked'], 'intent')
        for text in ('sim', 'simmm', 'aham', 'claro', 'sim sim'):
            with self.subTest(text=text):
                self.assertEqual(interpret(text, corpus_state(), asked['draft'])['proposal']['kind'], 'payment')
        for text in ('não', 'n', 'naooo', 'ainda não'):
            with self.subTest(text=text):
                result = interpret(text, corpus_state(), asked['draft'])
                self.assertEqual(result['draft']['intent'], 'pending')
                self.assertIsNone(result['proposal'])

    def test_short_yes_works_on_the_other_yes_no_questions(self):
        cancel = interpret('cancela', corpus_state(), None)
        self.assertEqual(cancel['intent'], 'cancel_confirm')
        self.assertEqual(interpret('aham', corpus_state(), cancel['draft'])['intent'], 'cancel_pick')

    def test_ordinal_words_pick_in_the_cancel_list(self):
        listed = answer_flow('cancela o último lançamento')
        self.assertEqual(listed['intent'], 'cancel_pick')
        by_digit = interpret('2', corpus_state(), listed['draft'])
        by_word = interpret('o segundo', corpus_state(), listed['draft'])
        self.assertEqual(by_word['proposal'], by_digit['proposal'])
        self.assertEqual(by_word['proposal']['kind'], 'cancel_entry')


class StepBackTest(unittest.TestCase):
    def test_back_undoes_the_last_answer_and_repeats_its_question_with_buttons(self):
        asked = interpret('recebi 300', corpus_state(), None)
        named = interpret('Bar Azul Ficticio', corpus_state(), asked['draft'])
        self.assertEqual(named['draft']['asked'], 'category')
        self.assertEqual(named['draft']['trail'], [{'field': 'source', 'before': None}])
        back = interpret('voltar', corpus_state(), named['draft'])
        self.assertEqual((back['intent'], back['draft']['asked'], back['draft']['source'], back['draft']['trail']), ('step_back', 'source', None, []))
        self.assertEqual(back['options'], asked['options'])
        self.assertEqual(back['draft']['amount'], '300.00')
        self.assertTrue(back['reply'].startswith('Voltei uma pergunta. '))
        again = interpret('Clínica Lua', corpus_state(), back['draft'])
        self.assertEqual((again['proposal']['source'], again['proposal']['amounts']), ('Clínica Lua', ['300.00']))

    def test_back_restores_the_amount(self):
        asked = interpret('trabalhei sexta no plantão norte', corpus_state(), None)
        valued = interpret('300', corpus_state(), asked['draft'])
        self.assertEqual(valued['draft']['trail'], [{'field': 'amount', 'before': None}])
        back = interpret('pergunta anterior', corpus_state(), valued['draft'])
        self.assertEqual((back['draft']['asked'], back['draft']['amount']), ('amount', None))
        self.assertIn('Outro valor', [o['label'] for o in back['options']])

    def test_undo_words_are_not_back(self):
        asked = interpret('recebi 300', corpus_state(), None)
        for text in ('desfaz', 'desfazer', 'ele volta amanhã'):
            with self.subTest(text=text):
                self.assertNotEqual(interpret(text, corpus_state(), asked['draft'])['intent'], 'step_back')

    def test_trail_keeps_five_steps(self):
        state = corpus_state()
        draft = corpus_draft({'intent': 'received', 'amount': 20000, 'asked': 'source',
                              'trail': [{'field': 'amount', 'before': None}] * 7 + [{'field': 'x', 'before': None}, {'field': 'date', 'before': {'a': 1}}]},
                             state)
        named = interpret('Bar Azul Ficticio', state, draft)
        self.assertEqual(len(named['draft']['trail']), 5)
        self.assertEqual(named['draft']['trail'][-1], {'field': 'source', 'before': None})


class OrphanTest(unittest.TestCase):
    def test_short_answer_without_question_explains_and_never_cancels(self):
        for text in ('sim', 'não', 'o segundo', 'a primeira', 'claro', 'o último'):
            with self.subTest(text=text):
                result = interpret(text, corpus_state(), None)
                self.assertEqual((result['intent'], result['proposal'], result['draft'], result['discard']), ('orphan_short_answer', None, None, None))
                self.assertNotIn('cancel', result['reply'].lower())
                self.assertEqual([o['label'] for o in result['options']], ['Fazer um registro', 'Quanto falta?'])
        self.assertNotEqual(interpret('sexta', corpus_state(), None)['intent'], 'orphan_short_answer')

    def test_yes_with_a_waiting_card_points_to_its_button(self):
        case = next(c for c in CORPUS['casos'] if c['id'] == 'K01')
        result = interpret('sim', corpus_state(case), None)
        self.assertEqual((result['intent'], result['proposal'], result['discard']), ('orphan_short_answer', None, None))
        self.assertIn('toque em “Confirmar” no cartão', result['reply'])


class CancelCardTest(unittest.TestCase):
    def card_state(self, kind, status='pending', later=()):
        state = corpus_state()
        card = {'id': 'p9', 'kind': kind, 'status': status}
        state['messages'] = [{'id': 1, 'role': 'assistant', 'text': 'Confira.', 'photo_ids': [], 'proposal': card}]
        state['messages'] += [{'id': 2 + i, 'role': role, 'text': 't', 'photo_ids': [], 'proposal': None, 'request_key': key}
                              for i, (role, key) in enumerate(later)]
        return state

    def test_cancel_discards_a_new_launch_card(self):
        for kind in ('payment', 'pending', 'scheduled', 'receive'):
            for text in ('cancela', 'cancelar', 'Cancela isso', 'quero cancelar'):
                with self.subTest(kind=kind, text=text):
                    result = interpret(text, self.card_state(kind), None)
                    self.assertEqual((result['discard'], result['proposal'], result['reply']), ('p9', None, 'Beleza, não anotei nada.'))

    def test_cancel_never_applies_a_cancel_entry_card(self):
        state = self.card_state('cancel_entry')
        asked = interpret('cancela', state, None)
        self.assertEqual((asked['discard'], asked['proposal']), (None, None))
        self.assertEqual([o['label'] for o in asked['options']], ['Cancelar lançamento', 'Manter'])
        for text in ('cancelar lançamento', 'Cancelar lançamento', 'sim', 'cancela'):
            with self.subTest(text=text):
                result = interpret(text, state, asked['draft'])
                self.assertEqual((result['discard'], result['proposal']), (None, None))
                self.assertIn('toque em “Cancelar lançamento” no cartão', result['reply'])
        kept = interpret('manter', state, asked['draft'])
        self.assertEqual((kept['discard'], kept['proposal'], kept['intent']), ('p9', None, 'card_discard'))
        gone = self.card_state('cancel_entry', status='applied')
        self.assertIn('já foi confirmado ou descartado', interpret('manter', gone, asked['draft'])['reply'])

    def test_cancel_keeps_the_old_flow_without_a_waiting_card_on_the_last_message(self):
        for state in (self.card_state('payment', 'applied'), self.card_state('payment', 'discarded'),
                      self.card_state('payment', later=[('user', None), ('assistant', None)]), corpus_state()):
            with self.subTest(messages=len(state['messages'])):
                result = interpret('cancela', state, None)
                self.assertEqual((result['intent'], result['discard']), ('cancel_confirm', None))
        # Mensagem de sistema de uma ação no painel não esconde o cartão da última resposta do Rei.
        panel = self.card_state('payment', later=[('assistant', 'proposal:abc')])
        self.assertEqual(interpret('cancela', panel, None)['discard'], 'p9')

    def test_cancel_with_an_object_follows_the_current_flow(self):
        result = interpret('cancela o último lançamento', self.card_state('payment'), None)
        self.assertEqual((result['discard'], result['intent']), (None, 'cancel_pick'))


class SamePlaceTest(unittest.TestCase):
    def memory_state(self, source='Clínica Sol'):
        state = corpus_state()
        state['chat_memory'] = {'source': source, 'source_key': chat_rules._key(source), 'date': TODAY, 'amount_cents': 15000,
                                'at': '2026-12-29T09:55:00-03:00'}
        return state

    def test_same_place_with_a_verb_fills_the_company_and_cites_it(self):
        result = interpret('recebi mais 150 hoje no mesmo lugar', self.memory_state('Hospital Exemplo'), None)
        self.assertEqual((result['proposal']['kind'], result['proposal']['source'], result['proposal']['amounts']), ('payment', 'Hospital Exemplo', ['150.00']))
        self.assertTrue(result['reply'].startswith('Mesmo lugar: Hospital Exemplo.'))

    def test_same_place_answers_the_company_question(self):
        asked = interpret('recebi 300', self.memory_state('Plantão Norte'), None)
        result = interpret('mesmo lugar', self.memory_state('Plantão Norte'), asked['draft'])
        self.assertEqual((result['proposal']['source'], result['proposal']['amounts']), ('Plantão Norte', ['300.00']))

    def test_without_memory_the_company_is_asked(self):
        for state in (corpus_state(), self.memory_state('Lugar Que Nao Existe')):
            with self.subTest(memory=bool(state['chat_memory'])):
                result = interpret('recebi 150 hoje no mesmo lugar', state, None)
                self.assertEqual((result['proposal'], result['draft']['asked'], result['draft']['source']), (None, 'source', None))
                self.assertIn('Não tenho guardado o lugar do último registro.', result['reply'])
                self.assertNotIn('Mesmo Lugar', json.dumps(result, ensure_ascii=False))

    def test_same_day_and_denied_place_are_not_memory(self):
        result = interpret('recebi 150 no mesmo dia da clínica lua', self.memory_state(), None)
        self.assertEqual((result['proposal'] or {}).get('source'), 'Clínica Lua')


class AmountWordsTest(unittest.TestCase):
    def amounts(self, text):
        msg = chat_rules._Message(text, corpus_state())
        return [a[0] for a in msg.amounts], [h[0] for h in msg.spoken]

    def test_thousand_and_words(self):
        self.assertEqual(self.amounts('recebi mil e duzentos da clinica sol'), ([], [120000]))
        self.assertEqual(self.amounts('recebi mil e duzentos reais da clinica sol'), ([120000], []))
        self.assertEqual(self.amounts('recebi dois mil e quinhentos reais'), ([250000], []))
        self.assertEqual(self.amounts('recebi 2 mil e quinhentos'), ([250000], []))
        self.assertEqual(self.amounts('recebi 2 mil e 500'), ([250000], []))
        self.assertEqual(self.amounts('recebi mil e 200'), ([120000], []))
        self.assertEqual(self.amounts('recebi mil'), ([100000], []))
        self.assertEqual(self.amounts('recebi mil reais'), ([100000], []))
        self.assertEqual(self.amounts('2 mil e 500 de gorjeta')[0], [200000, 50000])

    def test_one_pix_is_never_one_real(self):
        for text in ('recebi um pix de 200 da clínica lua hoje', 'recebi um pix da clínica lua', 'fiz uma diária'):
            with self.subTest(text=text):
                values, hints = self.amounts(text)
                self.assertNotIn(100, values + hints)
        result = interpret('recebi um pix da clínica lua hoje', corpus_state(), None)
        self.assertNotIn('R$ 1,00', json.dumps(result, ensure_ascii=False))

    def test_words_inside_a_new_company_name_are_not_a_button(self):
        result = interpret('recebi do Bar Dois Irmãos hoje', corpus_state(), None)
        self.assertNotIn('R$ 2,00', [o['label'] for o in result['options']])

    def test_quantities_dates_and_halves_are_not_money(self):
        for text in ('dois turnos na clínica sol', 'dia cinco na clínica sol', 'duas e meia na clínica sol', 'recebi meia da clínica sol'):
            with self.subTest(text=text):
                self.assertEqual(self.amounts(text), ([], []))


class DateButtonsTest(unittest.TestCase):
    def test_buttons_carry_the_absolute_date(self):
        asked = interpret('vou trabalhar no plantão norte por 200', corpus_state(), None)
        self.assertEqual(asked['draft']['asked'], 'work_date')
        self.assertEqual(asked['options'], [{'label': 'Hoje (29/12)', 'value': '29/12'}, {'label': 'Amanhã (30/12)', 'value': '30/12'},
                                            {'label': 'Depois de amanhã (31/12)', 'value': '31/12'}])
        booked = interpret(asked['options'][1]['value'], corpus_state(), asked['draft'])
        self.assertEqual(booked['proposal']['work_date'], '2026-12-30')

    def test_buttons_after_midnight_keep_their_day(self):
        state = corpus_state()
        state['date'] = '2026-12-31'
        asked = interpret('vou trabalhar no plantão norte por 200', state, None)
        self.assertEqual(asked['options'][1], {'label': 'Amanhã (01/01)', 'value': '01/01'})
        booked = interpret('01/01', state, asked['draft'])
        self.assertEqual(booked['proposal']['work_date'], '2027-01-01')
        # O mesmo botão tocado no dia seguinte continua sendo 01/01, não "amanhã" de novo.
        state['date'] = '2027-01-01'
        draft = dict(asked['draft'], day='2027-01-01')
        self.assertEqual(interpret('01/01', state, draft)['draft']['work_date'], '2027-01-01')

    def test_past_questions_look_back(self):
        asked = interpret('trabalhei na clínica lua por 200, vão me pagar dia 5', corpus_state(), None)
        self.assertEqual(asked['draft']['asked'], 'work_date')
        self.assertEqual([o['value'] for o in asked['options']], ['29/12', '28/12', '27/12'])


class DraftLimitsTest(unittest.TestCase):
    def test_largest_draft_stays_below_1800_characters(self):
        state = corpus_state()
        long_names = ['Empresa Ficticia Numero %02d Com Nome Comprido' % i for i in range(12)]
        state['workplaces'] = [{'id': 'w%d' % i, 'name': n, 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None}
                               for i, n in enumerate(long_names)]
        draft = corpus_draft({'intent': 'received', 'amount': 99999999, 'asked': 'amount',
                              'trail': [{'field': 'source', 'before': 'X' * 100}] * 5}, state)
        result = interpret('Empresa Ficticia Numero 01 Com Nome Comprido', state, dict(draft, asked='source', amount=None))
        self.assertLessEqual(len(result['draft']['asked_options']), 8)
        for option in result['draft']['asked_options']:
            self.assertLessEqual(len(option['label']), 40)
            self.assertLessEqual(len(option['value']), 40)
        self.assertEqual({len(step['before']) for step in interpret('voltar', state, draft)['draft']['trail']}, {40})
        worst = dict(result['draft'], source='S' * 100, trail=[{'field': 'source', 'before': 'X' * 40}] * 5,
                     asked_options=[{'label': 'L' * 40, 'value': 'V' * 40}] * 8)
        self.assertLess(len(json.dumps(worst, ensure_ascii=False)), 1800)

    def test_long_company_value_still_picks_the_company(self):
        state = corpus_state()
        name = 'Empresa Ficticia Com Um Nome Bem Comprido Mesmo'
        state['workplaces'] = [{'id': 'w1', 'name': name, 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None}]
        state['ledger'] = []
        asked = interpret('recebi 300', state, None)
        self.assertEqual(len(asked['draft']['asked_options'][0]['value']), 40)
        self.assertEqual(interpret('o primeiro', state, asked['draft'])['proposal']['source'], name)


if __name__ == '__main__':
    unittest.main()
