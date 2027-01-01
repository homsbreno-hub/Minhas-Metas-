"""Rei 2 (3.15.0): achados de linguagem da revisão da integração, pelo chat inteiro (``chat_rules.interpret``) sobre o retrato
fictício do corpus (29/12/2026). Nenhum valor errado chega a um cartão: ou o valor certo, ou a pergunta do valor."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chat_rules  # noqa: E402
import rei_language  # noqa: E402
from test_rei2_corpus import CORPUS, corpus_state  # noqa: E402


def interpret(text, state=None, draft=None):
    return chat_rules.interpret(text, state or corpus_state(), draft)


def card_amount(result):
    proposal = result['proposal']
    return proposal['amounts'] if proposal else None


class GluedSpokenNumbersTest(unittest.TestCase):
    """linguagem-1: dois números por extenso colados ("duzentos cinquenta reais") nunca viram cartão só com a parte final."""

    def test_glued_parts_ask_the_value_with_the_parts_as_buttons(self):
        for text, parts in (('recebi duzentos cinquenta reais da clínica lua hoje', ['R$ 200,00', 'R$ 50,00']),
                            ('recebi vinte cinco reais da clínica lua hoje', ['R$ 20,00', 'R$ 5,00']),
                            ('recebi cem e cinquenta reais da clínica lua hoje', ['R$ 100,00', 'R$ 50,00']),
                            ('recebi dois e cinquenta reais da clínica lua hoje', ['R$ 2,00', 'R$ 50,00'])):
            result = interpret(text)
            self.assertIsNone(result['proposal'], (text, card_amount(result)))
            self.assertIn('Qual o valor?', result['reply'], text)
            self.assertEqual([o['label'] for o in result['options']][1:3], parts, text)

    def test_find_extenso_unmarks_both_parts(self):
        norm = chat_rules._norm('recebi duzentos cinquenta reais')
        self.assertEqual([(c, m) for c, _, _, m in rei_language.find_extenso(norm)], [(20000, False), (5000, False)])

    def test_a_single_spoken_value_with_money_word_still_makes_the_card(self):
        self.assertEqual(card_amount(interpret('recebi duzentos e cinquenta reais da clínica lua hoje')), ['250.00'])
        self.assertEqual(card_amount(interpret('recebi vinte e cinco reais da clínica lua hoje')), ['25.00'])


class DigitThousandTest(unittest.TestCase):
    """linguagem-2: "2 mil e ..." com centavos ou com "um" leva o complemento, ou pergunta; nunca R$ 2.000,00 calado."""

    def test_complement_with_cents_and_with_um(self):
        for text, amount in (('recebi 2 mil e duzentos e cinquenta reais e cinquenta centavos da clínica lua hoje', '2250.50'),
                             ('recebi 2 mil e duzentos reais e cinquenta centavos da clínica lua hoje', '2200.50'),
                             ('recebi 2 mil e um da clínica lua hoje', '2001.00'),
                             ('recebi 2 mil e uma reais da clínica lua hoje', '2001.00'),
                             ('recebi 2 mil e quinhentos da clínica lua hoje', '2500.00'),
                             ('recebi 2 mil e cinco da clínica lua hoje', '2005.00')):
            self.assertEqual(card_amount(interpret(text)), [amount], text)

    def test_unreadable_complement_asks_instead_of_two_thousand(self):
        result = interpret('recebi 2 mil e cento da clínica lua hoje')
        self.assertIsNone(result['proposal'], card_amount(result))
        self.assertIn('Qual o valor?', result['reply'])


class CentsAfterReaisTest(unittest.TestCase):
    """linguagem-3: centavos depois de "reais" em forma mista entram no valor; nunca somem calados."""

    def test_mixed_forms_keep_the_cents(self):
        for text, amount in (('recebi duzentos e cinquenta reais e 30 centavos da clínica lua hoje', '250.30'),
                             ('recebi 250 reais e cinquenta centavos da clínica lua hoje', '250.50'),
                             ('recebi 250 reais e 50 centavos da clínica lua hoje', '250.50'),
                             ('recebi R$ 250 e cinquenta centavos da clínica lua hoje', '250.50'),
                             ('recebi 250 e cinquenta centavos da clínica lua hoje', '250.50'),
                             ('recebi duzentos reais e cinquenta centavos da clínica lua hoje', '200.50')):
            self.assertEqual(card_amount(interpret(text)), [amount], text)

    def test_extenso_reads_digit_cents(self):
        self.assertEqual(rei_language.parse_extenso(chat_rules._norm('duzentos reais e 5 centavos')), 20005)


class ReaisAndHundredTest(unittest.TestCase):
    """linguagem-4: "mil reais e duzentos" é ambíguo como "cem reais e vinte": pergunta, nunca R$ 1.000,00 calado."""

    def test_reais_and_a_hundred_asks(self):
        for text, parts in (('recebi mil reais e duzentos da clínica lua hoje', ['R$ 1.000,00', 'R$ 200,00']),
                            ('recebi dois mil reais e quinhentos da clínica lua hoje', ['R$ 2.000,00', 'R$ 500,00']),
                            ('recebi cem reais e vinte da clínica lua hoje', ['R$ 100,00', 'R$ 20,00'])):
            result = interpret(text)
            self.assertIsNone(result['proposal'], (text, card_amount(result)))
            self.assertEqual([o['label'] for o in result['options']][1:3], parts, text)

    def test_reais_alone_still_makes_the_card(self):
        self.assertEqual(card_amount(interpret('recebi mil reais da clínica lua hoje')), ['1000.00'])
        self.assertEqual(card_amount(interpret('recebi mil e duzentos reais da clínica lua hoje')), ['1200.00'])


class DigitCentsOnlyTest(unittest.TestCase):
    """Defeito antigo: "recebi 30 centavos da clínica lua hoje" gerava cartão de R$ 30,00. O número antes de "centavos" é de
    centavos: R$ 0,30. Com outro número no texto, o Rei pergunta; fora de 1 a 99, também pergunta."""

    def test_cents_written_with_digits(self):
        for text, amount in (('recebi 30 centavos da clínica lua hoje', '0.30'),
                             ('recebi R$ 30 centavos da clínica lua hoje', '0.30'),
                             ('recebi 5 centavos da clínica lua hoje', '0.05'),
                             ('recebi 30centavos da clínica lua 28/12', '0.30'),
                             ('recebi 1 centavo da clínica lua hoje', '0.01')):
            self.assertEqual(card_amount(interpret(text)), [amount], text)

    def test_reais_and_cents_still_join(self):
        for text, amount in (('recebi 250 e 50 centavos da clínica lua hoje', '250.50'),
                             ('recebi 250 reais e 30 centavos da clínica lua hoje', '250.30'),
                             ('recebi 0,30 da clínica lua hoje', '0.30')):
            self.assertEqual(card_amount(interpret(text)), [amount], text)

    def test_ambiguous_context_asks(self):
        result = interpret('recebi 200 da clínica lua e 30 centavos de gorjeta hoje')
        self.assertIsNone(result['proposal'], card_amount(result))
        self.assertEqual([o['label'] for o in result['options']][:2], ['R$ 200,00', 'R$ 0,30'])
        result = interpret('recebi 150 centavos da clínica lua hoje')
        self.assertIsNone(result['proposal'], card_amount(result))
        self.assertIn('Qual o valor?', result['reply'])
        self.assertNotIn('R$ 150,00', [o['label'] for o in result['options']])

    def test_answer_to_the_amount_question(self):
        state = corpus_state()
        asked = interpret('recebi da clínica lua hoje', state)
        self.assertIn('Qual o valor?', asked['reply'])
        self.assertEqual(card_amount(interpret('30 centavos', state, asked['draft'])), ['0.30'])


class SpokenPairSumButtonTest(unittest.TestCase):
    """Decisão do dono (30/12/2026): na pergunta do valor por ambiguidade de dois números por extenso, o botão da SOMA vem antes
    dos botões das partes. O botão só responde a pergunta; o cartão continua pedindo confirmação."""

    CASES = (('recebi duzentos reais e cinquenta da clínica lua hoje', ['R$ 250,00', 'R$ 200,00', 'R$ 50,00']),
             ('recebi mil reais e duzentos da clínica lua hoje', ['R$ 1.200,00', 'R$ 1.000,00', 'R$ 200,00']),
             ('recebi dez reais e cinquenta da clínica lua hoje', ['R$ 60,00', 'R$ 10,00', 'R$ 50,00']),
             ('recebi dez reais e cinquenta de gorjeta da clínica lua hoje', ['R$ 60,00', 'R$ 10,00', 'R$ 50,00']),
             ('recebi duzentos cinquenta reais da clínica lua hoje', ['R$ 250,00', 'R$ 200,00', 'R$ 50,00']),
             ('recebi cem e cinquenta reais da clínica lua hoje', ['R$ 150,00', 'R$ 100,00', 'R$ 50,00']),
             ('recebi vinte cinco reais da clínica lua hoje', ['R$ 25,00', 'R$ 20,00', 'R$ 5,00']))

    def test_sum_comes_before_the_parts(self):
        for text, labels in self.CASES:
            result = interpret(text)
            self.assertIsNone(result['proposal'], (text, card_amount(result)))
            self.assertIn('Qual o valor?', result['reply'], text)
            shown = [o['label'] for o in result['options']]
            self.assertEqual(shown, labels + ['Outro valor'], text)
            self.assertEqual(len(shown), len(set(shown)), f'botão repetido: {text}')

    def test_sum_button_only_answers_the_question_and_the_card_still_asks(self):
        state = corpus_state()
        asked = interpret('recebi duzentos reais e cinquenta da clínica lua hoje', state)
        button = asked['options'][0]
        self.assertEqual(button['label'], 'R$ 250,00')
        answered = interpret(button['value'], state, asked['draft'])
        self.assertEqual(card_amount(answered), ['250.00'])
        self.assertIn('as metas só mudam ao confirmar', answered['reply'])
        self.assertNotEqual(answered['proposal'].get('status'), 'applied')
        # A parte também continua respondendo: R$ 200,00.
        self.assertEqual(card_amount(interpret(asked['options'][1]['value'], state, asked['draft'])), ['200.00'])

    def test_no_sum_for_a_single_value_or_numbers_far_apart(self):
        for text, labels in (('recebi duzentos e cinquenta da clinica lua hoje', ['R$ 250,00']),
                             ('recebi trinta centavos da clínica lua hoje', ['R$ 0,30']),
                             ('recebi trezentos do bar dois irmãos hoje', ['R$ 300,00'])):
            result = interpret(text)
            self.assertEqual([o['label'] for o in result['options']], labels + ['Outro valor'], text)

    def test_pair_rule(self):
        text = 'duzentos reais e cinquenta'
        self.assertTrue(chat_rules._spoken_pair([(20000, 0, 14, False), (5000, 17, 26, False)], text))
        self.assertFalse(chat_rules._spoken_pair([(20000, 0, 14, False)], text))
        far = 'trezentos do bar dois'
        self.assertFalse(chat_rules._spoken_pair([(30000, 0, 9, False), (200, 17, 21, False)], far))


class CancelPickLastTest(unittest.TestCase):
    """linguagem-5: na lista "Os 3 últimos lançamentos" (do mais novo para o mais antigo), "o último" não escolhe o 3º."""

    def test_last_is_not_an_ordinal_in_the_cancel_list(self):
        state = corpus_state()
        listed = interpret('cancela o último lançamento', state)
        self.assertEqual(listed['intent'], 'cancel_pick')
        for answer in ('o último', 'último', 'a última'):
            result = interpret(answer, state, listed['draft'])
            self.assertIsNone(result['proposal'], (answer, result['proposal']))
            self.assertIn('Responda com o número', result['reply'], answer)
            self.assertEqual([o['value'] for o in result['options']], ['1', '2', '3'], answer)
            self.assertEqual(result['draft']['intent'], 'cancel_pick', answer)

    def test_numbers_and_other_ordinals_still_pick(self):
        state = corpus_state()
        listed = interpret('cancela o último lançamento', state)
        self.assertEqual(interpret('o primeiro', state, listed['draft'])['proposal']['entry_id'], 'e1')
        self.assertEqual(interpret('3', state, listed['draft'])['proposal']['entry_id'], 'e3')


class ThousandCommaTest(unittest.TestCase):
    """linguagem-6: "1,200" (vírgula de milhar ou centavos com três casas) nunca vira R$ 1,00: o Rei pergunta o valor."""

    def test_comma_with_three_digits_asks(self):
        state = corpus_state()
        asked = interpret('recebi da clínica lua', state)
        for answer in ('1,200', 'R$ 1,200'):
            result = interpret(answer, state, asked['draft'])
            self.assertIsNone(result['proposal'], (answer, card_amount(result)))
            self.assertIn('Qual o valor?', result['reply'], answer)
        result = interpret('recebi 1,200 da clínica sol', state)
        self.assertNotIn('R$ 1,00', result['reply'])
        self.assertIsNone(result['proposal'])

    def test_usual_forms_still_work(self):
        state = corpus_state()
        asked = interpret('recebi da clínica lua', state)
        for answer, amount in (('1,20', '1.20'), ('1.200', '1200.00'), ('1.200,50', '1200.50'), ('250', '250.00')):
            self.assertEqual(card_amount(interpret(answer, state, asked['draft'])), [amount], answer)


def pending_card_state():
    """Contexto do caso K01 do corpus: a última mensagem do Rei tem um cartão de recebimento esperando Confirmar."""
    return corpus_state(next(case for case in CORPUS['casos'] if case['id'] == 'K01'))


class CancelThisThereTest(unittest.TestCase):
    """linguagem-7: "cancela isso aí" com o cartão esperando descarta o cartão, como "cancela isso"."""

    def test_cancel_this_with_ai_discards_the_card(self):
        for text in ('cancela isso', 'cancela isso aí', 'cancela isso ai', 'cancela aí', 'cancela esse aí'):
            result = interpret(text, pending_card_state())
            self.assertEqual(result['discard'], 'p1', text)
            self.assertIn('não anotei nada', result['reply'], text)


class NoWithPendingCardTest(unittest.TestCase):
    """linguagem-8: "não" com o cartão esperando não manda tocar em Confirmar; o "sim" continua com a orientação de sempre."""

    def test_no_points_to_the_discard_button(self):
        result = interpret('não', pending_card_state())
        self.assertNotIn('Para gravar', result['reply'])
        self.assertIn('“Descartar” no cartão', result['reply'])  # Rei 3: o cartão mostra "Descartar" no lugar de "Cancelar"
        self.assertIsNone(result['proposal'])
        self.assertIsNone(result['discard'], 'por mensagem, "não" sozinho não descarta: a pessoa toca no botão ou escreve "cancela"')

    def test_no_on_a_guided_card_names_its_button(self):
        state = pending_card_state()
        state['messages'][-1]['proposal']['guided'] = True
        self.assertIn('“Descartar” no cartão', interpret('não', state)['reply'])  # Rei 3: também no passo a passo

    def test_yes_keeps_the_confirm_guidance(self):
        self.assertIn('Para gravar, toque em “Confirmar” no cartão', interpret('sim', pending_card_state())['reply'])


class SpokenReaisDigitCentsTest(unittest.TestCase):
    """r2-chat-01: "duzentos e 30 centavos" (número por extenso sem palavra de dinheiro e centavos com algarismos) nunca vira
    cartão só com os centavos (R$ 0,30). Sem palavra de dinheiro, o extenso não vira cartão: o Rei pergunta, com a soma no botão."""

    def test_spoken_reais_and_digit_cents_ask_with_the_sum(self):
        for text, total in (('recebi duzentos e 30 centavos da clínica lua hoje', 'R$ 200,30'),
                            ('recebi dois mil e 30 centavos da clínica lua hoje', 'R$ 2.000,30'),
                            ('recebi mil e duzentos e 30 centavos da clínica lua hoje', 'R$ 1.200,30'),
                            ('recebi cem e 5 centavos da clínica lua hoje', 'R$ 100,05'),
                            ('recebi cem e cinco centavos da clínica lua hoje', 'R$ 100,05')):
            result = interpret(text)
            self.assertIsNone(result['proposal'], (text, card_amount(result)))
            self.assertIn('Qual o valor?', result['reply'], text)
            self.assertEqual([o['label'] for o in result['options']][0], total, text)

    def test_with_money_mark_the_card_has_the_sum(self):
        self.assertEqual(card_amount(interpret('recebi r$ duzentos e 30 centavos da clínica lua hoje')), ['200.30'])

    def test_spoken_value_elsewhere_unmarks_the_digit_cents(self):
        result = interpret('recebi duzentos da clínica lua e 30 centavos de gorjeta hoje')
        self.assertIsNone(result['proposal'], card_amount(result))
        labels = [o['label'] for o in result['options']]
        self.assertIn('R$ 200,00', labels)
        self.assertIn('R$ 0,30', labels)


class SpokenThousandCentsTest(unittest.TestCase):
    """r2-chat-03: "dois mil e trinta centavos" nunca vira cartão de R$ 1.000,00: o Rei pergunta, com R$ 2.000,30 no botão."""

    def test_spoken_thousand_and_cents_ask_with_the_value(self):
        for text, total in (('recebi dois mil e trinta centavos da clínica lua hoje', 'R$ 2.000,30'),
                            ('recebi três mil e cinquenta centavos da clínica lua hoje', 'R$ 3.000,50'),
                            ('recebi mil e trinta centavos da clínica lua hoje', 'R$ 1.000,30'),
                            ('recebi mil e duzentos e trinta centavos da clínica lua hoje', 'R$ 1.200,30')):
            result = interpret(text)
            self.assertIsNone(result['proposal'], (text, card_amount(result)))
            self.assertEqual([o['label'] for o in result['options']][0], total, text)
            self.assertNotIn('R$ 1.000,00', [o['label'] for o in result['options']], text)

    def test_find_extenso_reads_thousand_and_cents(self):
        norm = chat_rules._norm('recebi dois mil e trinta centavos da clinica lua hoje')
        self.assertEqual([(c, m) for c, _, _, m in rei_language.find_extenso(norm)], [(200030, False)])
        self.assertEqual(rei_language.parse_extenso('dois mil e trinta centavos'), 200030)
        self.assertEqual(rei_language.parse_extenso('trinta centavos'), 30)

    def test_with_reais_the_card_has_the_value(self):
        self.assertEqual(card_amount(interpret('recebi dois mil reais e trinta centavos da clínica lua hoje')), ['2000.30'])


class DigitThousandCentsTest(unittest.TestCase):
    """r2-chat-02: centavos depois de "mil", de "k", de valor com ",00" ou de "reais" sem o "e" entram no valor."""

    def test_cents_join_the_value(self):
        for text, amount in (('recebi 2 mil e 30 centavos da clínica lua hoje', '2000.30'),
                             ('recebi 2 mil e 50 centavos da clínica lua hoje', '2000.50'),
                             ('recebi 2k e 30 centavos da clínica lua hoje', '2000.30'),
                             ('recebi 2 mil reais e 30 centavos da clínica lua hoje', '2000.30'),
                             ('recebi 2 mil e trinta centavos da clínica lua hoje', '2000.30'),
                             ('recebi 200,00 e 30 centavos da clínica lua hoje', '200.30'),
                             ('recebi 200 reais 30 centavos da clínica lua hoje', '200.30'),
                             ('recebi 200 reais, 30 centavos da clínica lua hoje', '200.30'),
                             ('recebi 2.000 e 30 centavos da clínica lua hoje', '2000.30'),
                             ('recebi 200 reais e 30 centavos da clínica lua hoje', '200.30')):
            self.assertEqual(card_amount(interpret(text)), [amount], text)

    def test_cents_glued_without_reais_or_e_do_not_vanish(self):
        result = interpret('recebi 200 30 centavos da clínica lua hoje')
        self.assertNotEqual(card_amount(result), ['200.00'])


class ThousandAndOneWordTest(unittest.TestCase):
    """r2-chat-04: "3 mil e um pouco" não soma R$ 1,00 inventado: "um" só é a unidade do milhar no fim, antes de pontuação,
    de palavra de dinheiro ou de empresa e data; nos outros casos o Rei pergunta."""

    def test_um_before_a_word_asks(self):
        for text in ('recebi 3 mil e um pouco da clínica lua hoje', 'recebi 2 mil e um vale da clínica lua hoje',
                     'recebi 2 mil e um adiantamento da clínica lua hoje', 'recebi 2 mil e um bocado da clínica lua hoje',
                     'recebi 2 mil e um pouquinho da clínica lua hoje'):
            result = interpret(text)
            self.assertIsNone(result['proposal'], (text, card_amount(result)))
            self.assertIn('Qual o valor?', result['reply'], text)
            self.assertFalse(any(o['label'].endswith('001,00') for o in result['options']), text)

    def test_um_as_the_unit_still_counts(self):
        for text in ('recebi 2 mil e um da clínica lua hoje', 'recebi 2 mil e uma reais da clínica lua hoje',
                     'recebi 2 mil e um hoje da clínica lua', 'recebi 2 mil e um, da clínica lua hoje'):
            self.assertEqual(card_amount(interpret(text)), ['2001.00'], text)
        self.assertIn('R$ 2.001,00', interpret('recebi 2 mil e um')['reply'])


def card_state(kind):
    """Cartão de ``kind`` esperando como última mensagem do Rei (``cancel_entry`` montado pelo próprio chat)."""
    if kind != 'cancel_entry':
        state = pending_card_state()
        state['messages'][-1]['proposal']['kind'] = kind
        return state
    state = corpus_state()
    listed = interpret('cancela o último lançamento', state)
    picked = interpret('1', state, listed['draft'])
    proposal = dict(picked['proposal'], id='p9', status='pending')
    assert proposal['kind'] == 'cancel_entry', proposal
    state['messages'] = list(state.get('messages') or []) + [{'id': 991, 'role': 'user', 'text': '1'},
                                                             {'id': 992, 'role': 'assistant', 'text': picked['reply'], 'proposal': proposal}]
    return state


class NoWithOtherCardsTest(unittest.TestCase):
    """r2-chat-05: "não" com o cartão de cancelamento (ou de turno e comandas) esperando nunca manda tocar em Confirmar."""

    def test_no_on_the_cancel_card_points_to_keep(self):
        for answer in ('não', 'nao'):
            result = interpret(answer, card_state('cancel_entry'))
            self.assertNotIn('Confirmar', result['reply'], answer)
            self.assertIn('“Manter” no cartão', result['reply'], answer)
            self.assertIsNone(result['proposal'])
            self.assertIsNone(result['discard'])

    def test_no_on_shift_and_ticket_cards_points_to_cancel(self):
        for kind in ('close', 'tickets', 'start'):
            result = interpret('não', card_state(kind))
            self.assertNotIn('Confirmar', result['reply'], kind)
            self.assertIn('“Descartar” no cartão', result['reply'], kind)  # Rei 3: o link "Descartar" de todo cartão
            self.assertIsNone(result['discard'], kind)


class CancelCourtesyTest(unittest.TestCase):
    """r2-chat-06: "cancela isso por favor", "esquece" e parecidas com o cartão esperando descartam o cartão; nunca "Nada foi
    lançado" com o Confirmar ainda na tela."""

    def test_courtesy_and_give_up_discard_the_card(self):
        for text in ('cancela isso por favor', 'cancela isso, por favor', 'cancela isso aí por favor', 'cancela isso daí',
                     'esquece', 'esquece isso', 'deixa pra lá'):
            result = interpret(text, pending_card_state())
            self.assertEqual(result['discard'], 'p1', text)
            self.assertIn('não anotei nada', result['reply'], text)

    def test_give_up_without_a_card_is_unchanged(self):
        self.assertIn('Nada foi lançado', interpret('esquece')['reply'])

    def test_erase_and_dont_want_discard_the_card(self):
        # Decisão do dono (30/12/2026): "apaga isso" e "não quero mais" com o cartão esperando fazem o mesmo que "cancela isso".
        for text in ('apaga isso', 'apaga', 'pode apagar', 'apaga isso aí por favor', 'não quero mais', 'não quero mais isso',
                     'ah, não quero mais'):
            result = interpret(text, pending_card_state())
            self.assertEqual(result['discard'], 'p1', text)
            self.assertIn('não anotei nada', result['reply'], text)

    def test_erase_without_a_card_does_not_discard(self):
        for text in ('apaga isso', 'não quero mais'):
            self.assertFalse(interpret(text).get('discard'), text)


if __name__ == '__main__':
    unittest.main()
