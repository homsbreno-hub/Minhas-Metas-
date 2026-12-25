"""Achados das skills sobre a 3.5.0 (issue #34): resposta a "Em qual trabalho?", troca de cliente num cartão por horas,
nome digitado no meio do passo a passo e cliente com comissão (RT166).

Interpretador puro e banco temporário, com dados fictícios. Nenhuma rede.
"""
import copy
import unittest

import chat_rules
import test_chat_rules as rules  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui
import test_clients_payment as payment

START = 'fazer um registro'
RT166 = {'id': 'rt166', 'name': 'RT166', 'mode': 'hourly', 'amount_cents': 2200, 'commission_divisor': 11}


def hourly_state():
    """Só cliente por hora aparece em "Em qual trabalho?" (issue #45): aqui o Bar Exemplo cobra por hora."""
    state = rules.make_state()
    state['workplaces'][0].update(mode='hourly', amount_cents=3000)
    return state


class ShiftPickAnswerTest(unittest.TestCase):
    """Depois de "entrei 18h10" sem o cliente, só o nome do cliente vira o cartão de início."""

    def pick(self):
        asked = rules.run('entrei 18h10', state=hourly_state())
        self.assertEqual(asked['draft']['intent'], 'shift_pick')
        return asked['draft']

    def test_launches_that_cite_the_client_stay_launches(self):
        draft = self.pick()
        cases = (
            ('recebi 200 do bar exemplo', 'register_received'),
            ('o bar exemplo me pagou 200', 'register_received'),
            ('vou receber 300 do bar exemplo amanha', None),
            ('quanto recebi do bar exemplo?', 'q_received'),
            ('cancela o bar exemplo', None),
        )
        for text, intent in cases:
            with self.subTest(text=text):
                result = rules.run(text, draft=draft, state=hourly_state())
                self.assertNotEqual(result['intent'], 'shift_start')
                self.assertFalse(result['proposal'] and result['proposal'].get('kind') == 'start', result['proposal'])
                # A mesma resposta de quando não há rascunho: o horário pendente não muda a leitura da mensagem.
                alone = rules.run(text, state=hourly_state())
                self.assertEqual((result['intent'], result['proposal']), (alone['intent'], alone['proposal']))
                if intent:
                    self.assertEqual(result['intent'], intent)
        received = rules.other_job(rules.run('recebi 200 do bar exemplo', draft=draft, state=hourly_state()), hourly_state())['proposal']
        self.assertEqual((received['kind'], received['amounts'], received['source']), ('payment', ['200.00'], 'Bar Exemplo'))

    def test_the_client_name_alone_still_starts_the_counter(self):
        draft = self.pick()
        start = {'kind': 'start', 'date': rules.TODAY, 'start_time': '18:10', 'workplace_id': 'bar-exemplo'}
        for text in ('Bar Exemplo', 'bar exemplo', 'no Bar Exemplo', 'foi no bar exemplo', 'exemplo'):
            with self.subTest(text=text):
                result = rules.run(text, draft=draft, state=hourly_state())
                self.assertEqual((result['intent'], result['proposal']), ('shift_start', start))


class GuidedShiftDetourTest(unittest.TestCase):
    """No meio do passo a passo, "entrei 18h10" e depois o nome digitado geram o cartão de início; o registro continua."""

    def test_typed_client_after_the_detour_starts_the_counter_and_keeps_the_register(self):
        guided = rules.talk(START, 'Freelance')
        self.assertEqual(guided['draft']['step'], 'source')
        asked = rules.run('entrei 18h10', draft=guided['draft'], state=hourly_state())
        self.assertIn('Em qual trabalho você entrou às 18:10?', asked['reply'])
        self.assertEqual(asked['draft']['intent'], 'guided')
        typed = rules.run('Bar Exemplo', draft=asked['draft'], state=hourly_state())
        self.assertEqual(typed['proposal'], {'kind': 'start', 'date': rules.TODAY, 'start_time': '18:10', 'workplace_id': 'bar-exemplo'})
        self.assertIn('Seu registro continua. De qual empresa?', typed['reply'])
        self.assertEqual((typed['draft']['intent'], typed['draft']['step'], typed['draft']['source']), ('guided', 'source', None))
        self.assertNotIn('shift_time', typed['draft'])
        self.assertIn('Outra empresa', [o['label'] for o in typed['options']])  # os botões da etapa voltam
        # O horário vale só para a resposta seguinte: o mesmo nome, agora, é a empresa do registro.
        after = rules.run('Bar Exemplo', draft=typed['draft'], state=hourly_state())
        self.assertEqual((after['proposal'], after['draft']['source'], after['draft']['step']), (None, 'Bar Exemplo', 'mode'))

    def test_other_answer_after_the_detour_follows_the_register(self):
        asked = rules.run('entrei 18h10', draft=rules.talk(START, 'Freelance')['draft'])
        other = rules.run('Buffet Gama', draft=asked['draft'])  # cliente sem contador: é a empresa do registro
        self.assertEqual((other['proposal'], other['draft']['source']), (None, 'Buffet Gama'))
        self.assertNotIn('shift_time', other['draft'])

    def test_tampered_time_is_ignored(self):
        asked = rules.run('entrei 18h10', draft=rules.talk(START, 'Freelance')['draft'])
        draft = {**asked['draft'], 'shift_time': '99:99; drop'}
        result = rules.run('Bar Exemplo', draft=draft)
        self.assertIsNone(result['proposal'])
        self.assertEqual(result['draft']['source'], 'Bar Exemplo')


class CommissionClientGuidedTest(unittest.TestCase):
    """RT166 paga por hora e comissão: o passo a passo pede o valor em reais, nunca horas × valor da hora."""

    def state(self):
        state = rules.make_state()
        state['workplaces'] = state['workplaces'] + [copy.deepcopy(RT166)]
        return state

    def test_received_value_is_asked_in_reais_with_the_commission(self):
        state = self.state()
        # A RT166 cobra por hora com comissão: depois de "Por hora", o valor vai em reais (sem pergunta do valor da hora).
        asked = rules.talk(START, 'Freelance', 'RT166', 'Por hora', 'Já recebi', state=state)
        self.assertEqual(asked['reply'], 'Qual o valor recebido, em reais, com a comissão?')
        answered = rules.talk(START, 'Freelance', 'RT166', 'Por hora', 'Já recebi', '20', state=state)
        self.assertNotIn('×', answered['reply'])
        self.assertEqual(answered['draft']['amount'], '20.00')
        self.assertIsNone(answered['draft']['minutes'])

    def test_hourly_client_without_commission_still_asks_hours(self):
        state = rules.make_state()
        state['workplaces'] = state['workplaces'] + [{'id': 'cli', 'name': 'Cliente Hora', 'mode': 'hourly', 'amount_cents': 8000,
                                                      'commission_divisor': None, 'category': 'freelance'}]
        asked = rules.talk(START, 'Freelance', 'Cliente Hora', 'Por hora', 'R$ 80,00', 'Já recebi', state=state)
        self.assertEqual(asked['reply'], 'Quantas horas, a R$ 80,00 por hora? Escreva como 3:30 ou 3,5, ou o valor com R$.')


class CardClientChangeTest(payment.ClientCase):
    """Cartão por horas: trocar o cliente recalcula o valor com o valor da hora do novo cliente, como a confirmação grava."""

    def card(self):
        self.client('Cliente A', 'project', 'hourly', 8000)
        self.client('Cliente B', 'project', 'hourly', 10000)
        self.client('Cliente Fixo', 'project', 'fixed', 50000)
        return self.store.proposal({'kind': 'pending', 'date': payment.DAY, 'income_category': 'project', 'source': 'Cliente A',
                                    'hours': '3:30', 'amounts': ['280.00'], 'label': 'Projeto a receber', 'guided': True})

    def shown(self):
        return self.store.snapshot(payment.DAY)['pending_proposals'][0]

    def test_changing_only_the_client_recalculates_the_card(self):
        ident = self.card()
        self.store.edit_proposal(ident, {'source': 'Cliente B', 'amounts': ['280.00']}, 0)  # editor antigo: valor igual sempre vai
        card = self.shown()
        self.assertEqual((card['source'], card['hours'], card['amounts']), ('Cliente B', '3:30', ['350.00']))
        self.assertEqual(self.store.apply(ident, expected_revision=1), 'R$ 350,00 da Cliente B: a receber registrado.')

    def test_changing_the_client_without_sending_the_value(self):
        ident = self.card()
        self.store.edit_proposal(ident, {'source': 'Cliente B'}, 0)  # editor atual: só o que mudou
        self.assertEqual(self.shown()['amounts'], ['350.00'])
        self.store.edit_proposal(ident, {'source': 'Cliente A'}, 1)
        self.assertEqual(self.shown()['amounts'], ['280.00'])

    def test_client_that_does_not_charge_by_the_hour_refuses_and_keeps_the_card(self):
        ident = self.card()
        with self.assertRaisesRegex(ValueError, 'Cliente Fixo não cobra por hora'):
            self.store.edit_proposal(ident, {'source': 'Cliente Fixo'}, 0)
        card = self.shown()
        self.assertEqual((card['source'], card['hours'], card['amounts'], card['revision']), ('Cliente A', '3:30', ['280.00'], 0))
        # Com o valor corrigido junto, a troca vale e o cartão deixa de ser por horas.
        self.store.edit_proposal(ident, {'source': 'Cliente Fixo', 'amounts': ['500']}, 0)
        card = self.shown()
        self.assertEqual(('hours' in card, card['amounts']), (False, ['500']))


class CommissionClientLaunchTest(payment.ClientCase):
    """Lançamento manual da RT166: horas não valem (a comissão ficaria de fora); o valor em reais vale."""

    def test_hours_for_a_commission_client_are_refused_and_nothing_is_written(self):
        before = self.financial()
        with self.assertRaisesRegex(ValueError, 'RT166 paga comissão, que as horas não incluem'):
            self.act(kind='payment', date=payment.DAY, income_category='freelance', workplace_id='rt166', hours='20', amounts=['440.00'], label='x')
        self.assertEqual(self.financial(), before)
        self.assertEqual(self.act(kind='payment', date=payment.DAY, income_category='freelance', workplace_id='rt166', amounts=['520'], label='x'),
                         'R$ 520,00 da RT166: recebido registrado.')

    def test_card_hours_for_a_commission_client_are_refused(self):
        ident = self.store.proposal({'kind': 'payment', 'date': payment.DAY, 'income_category': 'freelance', 'workplace_id': 'rt166',
                                     'source': 'RT166', 'amounts': ['500.00'], 'label': 'x'})
        with self.assertRaisesRegex(ValueError, 'Horas só valem para cliente que paga por hora'):
            self.store.edit_proposal(ident, {'hours': '20'}, 0)


class ChatRulesUntouchedTest(unittest.TestCase):
    def test_interpret_is_still_pure(self):
        state = rules.make_state()
        frozen = copy.deepcopy(state)
        draft = rules.run('entrei 18h10', state=state)['draft']
        chat_rules.interpret('recebi 200 do bar exemplo', state, draft)
        self.assertEqual(state, frozen)


if __name__ == '__main__':
    unittest.main()
