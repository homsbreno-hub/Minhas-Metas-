"""Linguagem pura do Rei 2 (S1a, rei_language.py): números por extenso, respostas curtas, voltar, mesmo lugar e verbos.

Funções puras, testadas com o texto passado por chat_rules._norm, como o interpretador fará. Dados fictícios.
"""
import unittest

import chat_rules
import rei_language as lang

OPTIONS = [{'label': 'Clínica Sol', 'value': 'Clínica Sol'}, {'label': 'Clínica Lua', 'value': 'Clínica Lua'},
           {'label': 'Hospital Exemplo', 'value': 'Hospital Exemplo'}]


def n(text):
    return chat_rules._norm(text)


def extenso(text):
    return lang.parse_extenso(n(text))


def find(text):
    return lang.find_extenso(n(text))


def short(text, asked=None, options=None):
    return lang.short_answer(n(text), asked, options or [])


class ParseExtensoTest(unittest.TestCase):
    def test_units_tens_and_hundreds(self):
        cases = {'dois': 200, 'nove': 900, 'dez': 1000, 'quatorze': 1400, 'catorze': 1400, 'dezenove': 1900, 'vinte': 2000,
                 'vinte e um': 2100, 'noventa e nove': 9900, 'cem': 10000, 'cento e um': 10100, 'cento e vinte e cinco': 12500,
                 'duzentos': 20000, 'duzentos e cinquenta': 25000, 'trezentos e vinte': 32000, 'novecentos e noventa e nove': 99900}
        for text, cents in cases.items():
            self.assertEqual(extenso(text), cents, text)

    def test_thousands(self):
        cases = {'mil': 100000, 'um mil': 100000, 'mil e duzentos': 120000, 'mil e cinquenta': 105000, 'mil e um': 100100,
                 'mil duzentos e cinquenta': 125000, 'dois mil e quinhentos': 250000, 'dez mil': 1000000, 'cem mil': 10000000,
                 'novecentos e noventa e nove mil novecentos e noventa e nove': 99999900}
        for text, cents in cases.items():
            self.assertEqual(extenso(text), cents, text)

    def test_mil_e_duzentos_is_never_mil(self):
        # Defeito da 3.14.0 que a Rei 2 corrige: chat_rules._MIL_RE lê "mil e duzentos" como 100000 (E07, E10).
        self.assertEqual(extenso('mil e duzentos'), 120000)
        self.assertEqual(find('caiu mil e duzentos do Hospital Exemplo ontem'), [(120000, 5, 19, False)])
        self.assertEqual(find('recebi mil e duzentos reais da Clínica Lua hoje')[0][:1], (120000,))

    def test_money_words_and_cents(self):
        self.assertEqual(extenso('duzentos reais'), 20000)
        self.assertEqual(extenso('R$ duzentos'), 20000)
        self.assertEqual(extenso('um real'), 100)
        self.assertEqual(extenso('duzentos e cinquenta conto'), 25000)
        self.assertEqual(extenso('cinquenta pilas'), 5000)
        self.assertEqual(extenso('cinquenta e cinco reais e cinquenta centavos'), 5550)
        self.assertEqual(extenso('cinquenta reais e cinquenta centavos'), 5050)
        self.assertEqual(extenso('um real e um centavo'), 101)
        self.assertEqual(extenso('cinquenta centavos'), 50)

    def test_spelling_variants(self):
        for text in ('cinquenta', 'cincoenta', 'cinqüenta'):
            self.assertEqual(extenso(text), 5000, text)
        self.assertEqual(extenso('dezasseis'), 1600)

    def test_um_and_uma_alone_never_count(self):
        for text in ('um', 'uma', 'Um.', 'um pix'):
            self.assertIsNone(extenso(text), text)
        self.assertEqual(extenso('uma pila'), 100)

    def test_meia_never_counts(self):
        for text in ('meia', 'duzentos e meia', 'meia reais'):
            self.assertIsNone(extenso(text), text)

    def test_rejects_what_is_not_a_whole_value(self):
        for text in ('', 'zero', 'zero reais', 'cento', 'cem e dois', 'duzentos cinquenta', 'mil cinquenta', 'dez reais e cinquenta',
                     'duzentos e cinquenta centavos', 'dois turnos', 'recebi duzentos', 'mil mil', 'duzentos e', 'e duzentos', '200'):
            self.assertIsNone(extenso(text), text)

    def test_no_fuzzy_number_words(self):
        for text in ('duzentoss', 'dusentos', 'vinti', 'mill'):
            self.assertIsNone(extenso(text), text)


class FindExtensoTest(unittest.TestCase):
    def test_finds_values_with_positions_on_the_original_text(self):
        text = 'Recebi duzentos reais da Clínica Lua hoje'
        [(cents, start, end, marked)] = find(text)
        self.assertEqual((cents, text[start:end], marked), (20000, 'duzentos reais', True))
        text = 'recebi cinquenta e cinco reais e cinquenta centavos do Hospital Exemplo'
        [(cents, start, end, marked)] = find(text)
        self.assertEqual((cents, text[start:end], marked), (5550, 'cinquenta e cinco reais e cinquenta centavos', True))
        text = 'R$ trezentos hoje'
        [(cents, start, end, marked)] = find(text)
        self.assertEqual((cents, text[start:end], marked), (30000, 'R$ trezentos', True))

    def test_without_money_word_it_is_found_but_not_marked(self):
        self.assertEqual(find('recebi trezentos e vinte do Hospital Exemplo hoje'), [(32000, 7, 24, False)])

    def test_um_pix_is_never_one_real(self):
        self.assertEqual(find('recebi um pix de 200 da Clínica Lua hoje'), [])
        self.assertEqual(find('fiz uma diária'), [])

    def test_quantities_dates_and_times_are_not_values(self):
        for text in ('dois turnos na Clínica Sol', 'mil vezes obrigado', 'cinco de janeiro', 'dia cinco', 'às duas e meia',
                     'três dias de trabalho', 'recebi meia do Hospital Exemplo hoje', 'dois pix de 100'):
            self.assertEqual(find(text), [], text)

    def test_mil_after_digits_belongs_to_the_digit_parser(self):
        self.assertEqual(find('recebi 2 mil'), [])
        self.assertEqual(find('caiu 1,2 mil do Hospital Exemplo'), [])

    def test_value_after_a_date_word_is_still_found(self):
        self.assertEqual([c for c, *_ in find('dia cinco trezentos reais')], [30000])

    def test_reais_e_number_without_centavos_stays_ambiguous(self):
        # "dez reais e cinquenta de gorjeta": o "e cinquenta" pode ser outro valor; nenhum dos dois fica marcado e o chat pergunta.
        self.assertEqual([(c, m) for c, _, _, m in find('recebi dez reais e cinquenta de gorjeta')], [(1000, False), (5000, False)])


class MoneyContextTest(unittest.TestCase):
    def test_money_words(self):
        for blank in ('recebi reais', 'um real', 'trinta conto', 'dez contos', 'uma pila', 'cem pilas', 'r$ ', 'recebi r$'):
            self.assertTrue(lang.is_money_context(n(blank)), blank)

    def test_without_money_word(self):
        for blank in ('recebi  do hospital exemplo hoje', '  turnos na clinica sol', 'recebi um pix', '  centavos', 'realizei',
                      'realmente', 'paguei o valor', ''):
            self.assertFalse(lang.is_money_context(n(blank)), blank)

    def test_open_amount_slot(self):
        self.assertTrue(lang.is_money_context('', amount_slot_open=True))
        self.assertTrue(lang.is_money_context('  ', True))


class ShortAnswerTest(unittest.TestCase):
    def test_yes(self):
        for text in ('sim', 'Sim!', 's', 'isso', 'claro', 'pode', 'aham', 'uhum', 'simmm', 'sim sim', 'SIM', 'sim, pode', 'uhuum'):
            self.assertEqual(short(text, 'intent'), {'kind': 'yes', 'value': True}, text)

    def test_no(self):
        for text in ('não', 'nao', 'n', 'Não.', 'ainda não', 'nãooo', 'não não'):
            self.assertEqual(short(text, 'intent'), {'kind': 'no', 'value': False}, text)

    def test_yes_and_no_do_not_swallow_longer_sentences(self):
        for text in ('sim, recebi 200', 'não, era 280', 'isso mesmo não', 'pode ser amanhã', 'nada'):
            self.assertNotIn(short(text, 'intent')['kind'], ('yes', 'no'), text)

    def test_ordinals_pick_the_option_value(self):
        cases = {'o primeiro': 'Clínica Sol', 'primeira': 'Clínica Sol', 'o segundo': 'Clínica Lua', 'a segunda': 'Clínica Lua',
                 'terceiro': 'Hospital Exemplo', 'o último': 'Hospital Exemplo', 'a última': 'Hospital Exemplo', '2': 'Clínica Lua',
                 '1º': 'Clínica Sol', '3': 'Hospital Exemplo', '2ª opção': 'Clínica Lua'}
        for text, value in cases.items():
            result = short(text, 'source', OPTIONS)
            self.assertEqual((result['kind'], result['value']), ('option', value), text)

    def test_ordinal_uses_value_not_label(self):
        options = [{'label': 'Hoje (29/12)', 'value': '29/12'}, {'label': 'Amanhã (30/12)', 'value': '30/12'}]
        self.assertEqual(short('o segundo', 'date', options), {'kind': 'option', 'value': '30/12', 'index': 2})

    def test_plain_text_options_are_accepted(self):
        self.assertEqual(short('o segundo', 'source', ['Clínica Sol', 'Clínica Lua'])['value'], 'Clínica Lua')

    def test_ordinal_beyond_the_options_says_how_many_there_are(self):
        self.assertEqual(short('o quinto', 'source', OPTIONS), {'kind': 'option', 'value': None, 'index': 5, 'count': 3})
        self.assertEqual(short('8', 'source', OPTIONS)['value'], None)

    def test_up_to_eight(self):
        eight = [{'label': 'L%d' % i, 'value': 'v%d' % i} for i in range(1, 11)]
        self.assertEqual(short('oitavo', 'source', eight)['value'], 'v8')
        self.assertEqual(short('o último', 'source', eight)['value'], 'v8')  # o rascunho guarda até 8 (MAX_OPTIONS)
        self.assertEqual(short('9', 'source', eight)['kind'], 'none')
        self.assertEqual(short('nono', 'source', eight)['kind'], 'none')

    def test_ordinals_need_options(self):
        for text in ('o segundo', '2', 'o último'):
            self.assertEqual(short(text, 'source', [])['kind'], 'none', text)

    def test_ordinals_never_answer_the_amount_question(self):
        for text in ('o segundo', 'o último', 'primeiro'):
            self.assertEqual(short(text, 'amount', OPTIONS)['kind'], 'none', text)
        # Um dígito na pergunta do valor é valor, nunca a opção da posição.
        self.assertEqual(short('2', 'amount', OPTIONS), {'kind': 'amount', 'value': 200})

    def test_weekday_in_date_question_is_a_date(self):
        options = [{'label': 'Hoje (29/12)', 'value': '29/12'}, {'label': 'Amanhã (30/12)', 'value': '30/12'}]
        for text in ('segunda', 'quinta', 'sexta', 'na sexta', 'sexta-feira'):
            self.assertEqual(short(text, 'date', options)['kind'], 'date', text)

    def test_dates_only_for_the_date_question(self):
        for text, value in (('amanhã', 'amanha'), ('hoje', 'hoje'), ('ontem', 'ontem'), ('depois de amanhã', 'depois de amanha'),
                            ('30/12', '30/12'), ('5/1/2027', '5/1/2027'), ('dia 5', 'dia 5'), ('sexta', 'sexta'),
                            ('pra amanhã', 'pra amanha')):
            self.assertEqual(short(text, 'date'), {'kind': 'date', 'value': value}, text)
        self.assertEqual(short('amanhã', 'source', OPTIONS)['kind'], 'none')
        self.assertEqual(short('amanhã', None)['kind'], 'none')

    def test_amount_only_for_the_amount_question(self):
        cases = {'250': 25000, '250,00': 25000, 'R$ 1.200,00': 120000, '1,2 mil': 120000, '180 reais': 18000, '2k': 200000,
                 'duzentos e cinquenta': 25000, 'mil e duzentos': 120000, 'cinquenta e cinco reais e cinquenta centavos': 5550}
        for text, cents in cases.items():
            self.assertEqual(short(text, 'amount'), {'kind': 'amount', 'value': cents}, text)
        for text in ('0', 'um', 'meia', 'muito', '250,555'):
            self.assertEqual(short(text, 'amount')['kind'], 'none', text)
        self.assertEqual(short('250', 'source', OPTIONS)['kind'], 'none')

    def test_none(self):
        for text in ('', '   ', 'recebi 200 da Clínica Sol hoje', 'talvez', 'x' * 90):
            self.assertEqual(short(text, 'source', OPTIONS), {'kind': 'none', 'value': None}, text)
        for result in (short('sim'), short('o segundo', 'source', OPTIONS), short('qualquer')):
            self.assertIn(result['kind'], lang.SHORT_KINDS)


class StepBackTest(unittest.TestCase):
    def test_accepted(self):
        for text in ('voltar', 'Volta', 'volta!', 'voltar um passo', 'anterior', 'pergunta anterior', ' Voltar. '):
            self.assertTrue(lang.step_back(n(text)), text)

    def test_desfaz_is_a_cancel_verb_not_step_back(self):
        for text in ('desfaz', 'desfazer', 'desfaz isso', 'cancela', 'ele volta amanhã', 'quero voltar', 'voltar pra casa',
                     'volto amanhã', 'a anterior foi paga'):
            self.assertFalse(lang.step_back(n(text)), text)


class SamePlaceTest(unittest.TestCase):
    def test_accepted(self):
        for text in ('e amanhã mais 150 no mesmo lugar', 'mesmo local', '150 hoje no mesmo', 'no mesmo.', 'trabalhei lá de novo',
                     'Mesmo lugar'):
            self.assertTrue(lang.same_place(n(text)), text)

    def test_rejected(self):
        for text in ('recebi no mesmo dia', 'no mesmo mês', 'mesmo', 'lugar novo', 'não foi no mesmo lugar', 'nem foi lá de novo',
                     'recebi 150 hoje'):
            self.assertFalse(lang.same_place(n(text)), text)


class VerbTypoTest(unittest.TestCase):
    def test_closed_table(self):
        cases = {'recbi 250 do Hospital Exemplo hoje': 'recebi 250 do hospital exemplo hoje', 'recebei 200': 'recebi 200',
                 'receby 200': 'recebi 200', 'agnda dia 5 plantao norte 300': 'agenda dia 5 plantao norte 300',
                 'quanto fata?': 'quanto falta?'}
        for text, fixed in cases.items():
            self.assertEqual(lang.verb_typo(n(text)), fixed, text)

    def test_only_whole_words_and_nothing_else(self):
        for text in ('fatal', 'fatalidade', 'recebimento', 'recebi 250', 'agenda', 'falta', 'recibo', 'recebo', 'duzentoss', '25O'):
            self.assertEqual(lang.verb_typo(n(text)), n(text), text)

    def test_fix_verb_typos_keeps_original_and_normalized_aligned(self):
        text = 'Recbi 250 da Clínica Sol; agnda dia 5'
        fixed, norm = lang.fix_verb_typos(text, n(text))
        self.assertEqual(fixed, 'recebi 250 da Clínica Sol; agenda dia 5')
        self.assertEqual(norm, n(fixed))
        self.assertEqual(len(fixed), len(norm))
        start = norm.index('clinica sol')
        self.assertEqual(fixed[start:start + 11], 'Clínica Sol')
        self.assertEqual(lang.fix_verb_typos('Clínica Sol', n('Clínica Sol')), ('Clínica Sol', 'clinica sol'))
        self.assertEqual(lang.fix_verb_typos('abc', 'ab'), ('abc', 'ab'))  # desalinhados: não mexe


if __name__ == '__main__':
    unittest.main()
