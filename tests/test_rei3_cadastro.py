"""Rei 3 (3.16.0), fatia S2: conferências puras do cadastro pelo Rei (``rei_cadastro``), contrato em docs/rei3/contratos.md,
seção 6.3 (pedido 5, D2, D3 e C6).

Só dados fictícios. As mensagens e os rótulos são os do formulário (``domain.add_workplace``, ``domain.money``,
``clients.pay_label``, ``earnings._payment_days`` e ``MetaPresentation.agreementLabel``): a paridade é testada aqui.
"""
import copy
import json
import shutil
import subprocess
import unittest
from pathlib import Path

import clients
import domain
import earnings
import rei_cadastro

ROOT = Path(__file__).resolve().parents[1]


def wp(name, category='freelance', mode='hourly', cents=8000):
    return {'id': name.lower().replace(' ', '-'), 'name': name, 'category': category, 'mode': mode, 'amount_cents': cents, 'commission_divisor': None}


STATE = {
    'workplaces': [wp('Bar Exemplo'), wp('Projeto Alfa', 'project', 'fixed', 50000), wp('Café Varia', mode='fixed', cents=0)],
    'ledger': [{'source': 'Empresa Salario', 'income_category': 'salary', 'status': 'received', 'work_on': '2026-12-05'},
               {'source': 'Agência Teste', 'income_category': 'freelance', 'status': 'received', 'work_on': '2026-12-06'}],
    'salary_sources': [{'key': 'firma exemplo', 'name': 'Firma Exemplo', 'amount_cents': 300000, 'pay_day': 5}],
}


class CheckNameTest(unittest.TestCase):
    def check(self, name, category='freelance', state=STATE):
        result = rei_cadastro.check_name(name, category, state)
        self.assertEqual(set(result), {'ok', 'reason', 'message', 'match'})
        return result

    def test_new_name(self):
        self.assertEqual(self.check('Padaria Nova'), {'ok': True, 'reason': None, 'message': '', 'match': None})
        self.assertTrue(self.check('Bar Exemplo Centro')['ok'], 'nome maior que um cadastrado não é o mesmo')
        self.assertTrue(self.check('Bar Exemplo', state={})['ok'])
        self.assertTrue(self.check('Bar Exemplo', state=None)['ok'])

    def test_empty(self):
        for name in ('', '   ', None, '“”', '...'):
            result = self.check(name)
            self.assertEqual((result['ok'], result['reason']), (False, 'empty'), name)
        self.assertEqual(self.check('', 'freelance')['message'], 'Qual o nome do local?')
        self.assertEqual(self.check('', 'project')['message'], 'Qual o nome do cliente?')
        self.assertEqual(self.check('', 'salary')['message'], 'Qual o nome da empresa?')

    def test_reserved(self):
        for name in ('outra', 'Outro', 'hoje', 'freela', 'da outra', 'Outra empresa', 'Empresa nova', 'Só dessa vez'):
            self.assertEqual(self.check(name)['reason'], 'reserved', name)
        self.assertEqual(self.check('outra')['message'], '“outra” não serve como nome. Qual o nome do local?')
        # Nome comum de duas palavras serve ("Casa Nova", "Empresa Nova Era").
        self.assertTrue(self.check('Casa Nova')['ok'])
        self.assertTrue(self.check('Empresa Nova Era')['ok'])

    def test_too_long(self):
        self.assertTrue(self.check('B' * 100)['ok'])
        result = self.check('B' * 101)
        self.assertEqual((result['ok'], result['reason']), (False, 'too_long'))
        self.assertEqual(result['message'], 'O nome pode ter até 100 caracteres. Pode escrever um nome mais curto?')

    def test_same_type(self):
        result = self.check('bar exemplo')
        self.assertEqual((result['ok'], result['reason']), (False, 'same_type'))
        self.assertEqual(result['message'], '“Bar Exemplo” já está cadastrado (Por hora: R$ 80,00/h).')
        self.assertEqual(result['match']['name'], 'Bar Exemplo')
        self.assertEqual(self.check('Projeto Alfa', 'project')['message'], '“Projeto Alfa” já está cadastrado (Valor fixo por entrega: R$ 500,00).')
        self.assertEqual(self.check('Café Varia')['message'], '“Café Varia” já está cadastrado (Valor fixo por trabalho: varia a cada trabalho).')
        salary = self.check('Firma Exemplo', 'salary')
        self.assertEqual((salary['reason'], salary['message']), ('same_type', '“Firma Exemplo” já está cadastrada como salário (R$ 3.000,00 por mês · costuma cair no dia 5).'))

    def test_other_type_uses_the_form_message(self):
        result = self.check('PROJETO ALFA', 'freelance')
        self.assertEqual((result['ok'], result['reason']), (False, 'other_type'))
        self.assertEqual(result['message'], 'Já existe um cadastro chamado “Projeto Alfa”. Cada nome tem um tipo só; use outro nome.')
        self.assertEqual(self.check('Bar Exemplo', 'salary')['reason'], 'other_type')
        self.assertEqual(self.check('Firma Exemplo', 'freelance')['reason'], 'other_type')

    def test_form_message_is_the_same_as_domain(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            config = json.loads((ROOT / 'config.example.json').read_text(encoding='utf-8'))
            config.update(owner='Pessoa fictícia', seed=[], schedule=[])
            store = domain.Store(Path(tmp), config)
            store.add_workplace({'name': 'Projeto Alfa', 'category': 'project', 'mode': 'fixed', 'amount': '500'})
            with self.assertRaises(ValueError) as error:
                store.add_workplace({'name': 'projeto alfa', 'category': 'freelance', 'mode': 'fixed', 'amount': '0'})
        self.assertEqual(str(error.exception), self.check('projeto alfa')['message'])

    def test_history_other_type_asks(self):
        # C6: nome que só aparece como salário no histórico nunca vira freelance em silêncio.
        result = self.check('Empresa Salário', 'freelance')
        self.assertEqual((result['ok'], result['reason']), (False, 'history_other_type'))
        self.assertEqual(result['message'], '“Empresa Salario” aparece como salário. É a mesma?')
        self.assertEqual(result['match']['category'], 'salary')
        self.assertIn('aparece como freelance', self.check('Agência Teste', 'project')['message'])

    def test_history_same_type_is_ok(self):
        result = self.check('agencia teste', 'freelance')
        self.assertEqual((result['ok'], result['reason'], result['match']['name']), (True, None, 'Agência Teste'))
        self.assertTrue(self.check('Empresa Salario', 'salary')['ok'])

    def test_similar_asks(self):
        result = self.check('Bar Exmplo')
        self.assertEqual((result['ok'], result['reason'], result['message']), (False, 'similar', 'Você quis dizer “Bar Exemplo”?'))
        state = {'workplaces': [wp('Central Freela Exemplo'), wp('Café Central')]}
        two = self.check('Central', state=state)
        self.assertEqual((two['reason'], two['message']), ('similar', 'Você quis dizer “Café Central” ou “Central Freela Exemplo”?'))
        aliases = {**state, 'aliases': [{'key': 'cfe', 'alias': 'cfe', 'target': 'Central Freela Exemplo', 'target_key': 'central freela exemplo'}]}
        self.assertEqual(self.check('CFE', state=aliases)['reason'], 'similar')

    def test_unknown_category(self):
        with self.assertRaises(ValueError):
            rei_cadastro.check_name('Bar', 'comissao', STATE)

    def test_does_not_change_state(self):
        before = copy.deepcopy(STATE)
        for name in ('Bar Exemplo', 'Bar Exmplo', 'Empresa Salario', 'Nova'):
            rei_cadastro.check_name(name, 'freelance', STATE)
        self.assertEqual(STATE, before)


class CheckRateTest(unittest.TestCase):
    def test_hourly(self):
        self.assertEqual(rei_cadastro.check_rate('hourly', '80'), {'ok': True, 'cents': 8000, 'message': ''})
        for text, cents in (('R$ 80,50', 8050), ('80 reais', 8000), ('80/h', 8000), ('80 por hora', 8000), ('1.200', 120000), ('22,5', 2250)):
            self.assertEqual(rei_cadastro.check_rate('hourly', text)['cents'], cents, text)

    def test_hourly_zero_is_refused(self):
        for text in ('0', '0,00', 'varia', 'R$ 0'):
            result = rei_cadastro.check_rate('hourly', text)
            self.assertEqual((result['ok'], result['cents']), (False, None), text)
        self.assertEqual(rei_cadastro.check_rate('hourly', '0')['message'], 'O valor da hora precisa ser maior que zero.')
        self.assertEqual(rei_cadastro.check_rate('hourly', '')['message'], 'Informe o valor da hora.')
        self.assertEqual(rei_cadastro.check_rate('hourly', None)['message'], 'Informe o valor da hora.')

    def test_fixed_varies_is_zero(self):
        for text in ('varia', 'Varia a cada trabalho', 'varia a cada entrega', '0', 'variável'):
            self.assertEqual(rei_cadastro.check_rate('fixed', text), {'ok': True, 'cents': 0, 'message': ''}, text)
        self.assertEqual(rei_cadastro.check_rate('fixed', '40')['cents'], 4000)
        self.assertEqual(rei_cadastro.check_rate('fixed', '')['message'], 'Informe o valor combinado ou marque que varia a cada trabalho.')

    def test_invalid(self):
        self.assertEqual(rei_cadastro.check_rate('hourly', 'abc')['message'], 'Não consegui identificar esse valor.')
        self.assertEqual(rei_cadastro.check_rate('hourly', '80,555')['message'], 'Use no máximo duas casas decimais.')
        self.assertEqual(rei_cadastro.check_rate('hourly', '20000000')['message'], 'Informe um valor positivo válido.')
        self.assertEqual(rei_cadastro.check_rate(None, '80')['message'], 'Escolha como esse cliente paga: por hora ou valor fixo.')

    def test_money_parity_with_domain(self):
        for text in ('80', '80,5', '80,50', '1.200', '1.200,50', '0,01', '10000000', '10000000,01', '-5', 'abc', '1e3', 'R$ 80', '12.5', '12.345'):
            try:
                expected = domain.money(text)
            except ValueError as error:
                expected = str(error)
            try:
                got = rei_cadastro.money(text)
            except ValueError as error:
                got = str(error)
            self.assertEqual(got, expected, text)

    def test_client_amount_parity(self):
        # Mesmo valor gravado pelo formulário (domain.Store._client_amount) para o que o Rei aceita.
        for mode, text in (('hourly', '80'), ('hourly', '22,50'), ('fixed', '0'), ('fixed', '500')):
            self.assertEqual(rei_cadastro.check_rate(mode, text)['cents'], domain.Store._client_amount(mode, text), (mode, text))


class CheckTermTest(unittest.TestCase):
    def test_valid(self):
        for value, days in ((0, 0), (15, 15), ('15', 15), ('15 dias', 15), ('1 dia', 1), (365, 365), ('no mesmo dia', 0), ('Mesmo dia', 0)):
            self.assertEqual(rei_cadastro.check_term(value), {'ok': True, 'days': days, 'message': ''}, value)

    def test_skip(self):
        self.assertEqual(rei_cadastro.check_term(None), {'ok': True, 'days': None, 'message': ''})
        self.assertEqual(rei_cadastro.check_term('  ')['days'], None)

    def test_invalid(self):
        for value in (366, '366', -1, '-1', True, 1.5, 'abc', [15]):
            self.assertEqual(rei_cadastro.check_term(value), {'ok': False, 'days': None, 'message': 'Informe o prazo em dias, de 0 a 365.'}, value)

    def test_parity_with_agreement_form(self):
        for value in (0, 15, '15', 365, 366, -1, '', None, True, 'abc', ' 7 '):
            try:
                expected = earnings._payment_days(value)
            except ValueError as error:
                expected = str(error)
            result = rei_cadastro.check_term(value)
            self.assertEqual(result['days'] if result['ok'] else result['message'], expected, value)


class CheckSalaryTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(rei_cadastro.check_salary('3000', 5), {'ok': True, 'cents': 300000, 'pay_day': 5, 'message': ''})
        self.assertEqual(rei_cadastro.check_salary('R$ 3.000,00', 'dia 5')['pay_day'], 5)
        self.assertEqual(rei_cadastro.check_salary('3000', '31')['pay_day'], 31)
        self.assertEqual(rei_cadastro.check_salary('3000', 1)['pay_day'], 1)

    def test_varies(self):
        self.assertEqual(rei_cadastro.check_salary('varia', None), {'ok': True, 'cents': None, 'pay_day': None, 'message': ''})
        self.assertEqual(rei_cadastro.check_salary('0', 'varia'), {'ok': True, 'cents': None, 'pay_day': None, 'message': ''})
        self.assertEqual(rei_cadastro.check_salary('3000', '')['pay_day'], None)

    def test_invalid(self):
        for day in (0, 32, '32', -1, True, 'abc', 5.0):
            result = rei_cadastro.check_salary('3000', day)
            self.assertEqual((result['ok'], result['message']), (False, 'Informe o dia do mês em que costuma cair, de 1 a 31.'), day)
        self.assertEqual(rei_cadastro.check_salary('', 5)['message'], 'Informe o valor do salário ou diga que varia.')
        self.assertEqual(rei_cadastro.check_salary('abc', 5)['message'], 'Não consegui identificar esse valor.')


class SummaryTest(unittest.TestCase):
    def test_freelance(self):
        payload = {'kind': 'workplace', 'category': 'freelance', 'name': 'Bar Exemplo Centro', 'mode': 'hourly', 'amount': '80.00',
                   'payment_days': 15, 'pay_day': None}
        self.assertEqual(rei_cadastro.summary(payload),
                         'Cadastro novo · Freelance · Bar Exemplo Centro · Por hora: R$ 80,00/h · Paga 15 dias depois do trabalho. Nenhum valor é lançado.')

    def test_project_and_terms(self):
        base = {'kind': 'workplace', 'category': 'project', 'name': 'Cliente Alfa', 'mode': 'fixed', 'amount': '500.00', 'pay_day': None}
        self.assertEqual(rei_cadastro.summary({**base, 'payment_days': None}),
                         'Cadastro novo · Projeto · Cliente Alfa · Valor fixo por entrega: R$ 500,00 · Prazo habitual não informado. Nenhum valor é lançado.')
        self.assertIn('Paga no dia do trabalho', rei_cadastro.summary({**base, 'payment_days': 0}))
        self.assertIn('Paga 1 dia depois do trabalho', rei_cadastro.summary({**base, 'payment_days': 1}))
        self.assertIn('Valor fixo por entrega: varia a cada trabalho', rei_cadastro.summary({**base, 'amount': '0.00'}))

    def test_salary(self):
        payload = {'kind': 'workplace', 'category': 'salary', 'name': 'Empresa Exemplo', 'mode': None, 'amount': '3000.00', 'payment_days': None, 'pay_day': 5}
        self.assertEqual(rei_cadastro.summary(payload),
                         'Cadastro novo · Salário · Empresa Exemplo · R$ 3.000,00 por mês · costuma cair no dia 5. Nenhum valor é lançado.')
        varies = rei_cadastro.summary({**payload, 'amount': '0.00', 'pay_day': None})
        self.assertEqual(varies, 'Cadastro novo · Salário · Empresa Exemplo · valor varia · dia varia. Nenhum valor é lançado.')
        # Salário não tem forma de pagamento: mesmo com "mode" no pedido, o cartão nunca fala de hora ou valor fixo.
        for mode in ('hourly', 'fixed'):
            text = rei_cadastro.summary({**payload, 'mode': mode})
            self.assertNotIn('Por hora', text)
            self.assertNotIn('Valor fixo', text)

    def test_texts_are_neutral(self):
        payloads = [{'category': c, 'name': 'Nome Exemplo', 'mode': m, 'amount': a, 'payment_days': d, 'pay_day': p}
                    for c in ('freelance', 'project', 'salary') for m in ('hourly', 'fixed') for a in ('0.00', '80.00') for d in (None, 0, 15) for p in (None, 5)]
        for payload in payloads:
            text = rei_cadastro.summary(payload)
            self.assertNotIn('~', text)
            self.assertNotIn('≈', text)
            self.assertLessEqual(len(text), 400)

    def test_pay_label_parity_with_clients(self):
        for mode, cents, category in (('hourly', 8000, 'freelance'), ('hourly', 2250, 'project'), ('fixed', 0, 'freelance'), ('fixed', 0, 'project'),
                                       ('fixed', 50000, 'project'), ('fixed', 4000, 'freelance')):
            place = {'mode': mode, 'amount_cents': cents, 'category': category}
            self.assertEqual(rei_cadastro.pay_label(mode, cents, category), clients.pay_label(place))

    def test_brl_parity(self):
        for cents in (0, 1, 99, 100, 8050, 123456789):
            self.assertEqual(rei_cadastro.brl(cents), domain.brl(cents))

    @unittest.skipUnless(shutil.which('node'), 'node ausente')
    def test_term_label_parity_with_presentation(self):
        values = [None, 0, 1, 2, 15, 365]
        script = ("const P=require(%s);console.log(JSON.stringify(%s.map(v=>P.agreementLabel(v))));"
                  % (json.dumps(str(ROOT / 'static' / 'presentation.js')), json.dumps(values)))
        out = subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), [rei_cadastro.term_label(v) for v in values])


if __name__ == '__main__':
    unittest.main()
