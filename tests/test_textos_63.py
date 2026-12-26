"""Issue #63: textos pendentes da 3.6.0, que entram na 3.7.0. Só texto: os valores, datas e situações gravados não mudam (cada teste
confere também o que foi gravado). Os itens 2 e 6 (prévia do turno e selo da agenda) estão nos testes de tela (test_clients.cjs e
test_agenda_shift.cjs). Dados fictícios."""
import unittest

import chat_rules
from same_job_answer import answer, legacy_fixed_shift
from test_bateria4_pr47 import LineHelpers
from test_conta_do_trabalho import DUE, PAID, WORK


class CancelCardTest(LineHelpers):
    def reply(self, text):
        return chat_rules.interpret(text, self.store.snapshot(PAID))['reply']

    def test_partial_without_shift_says_it_comes_back(self):
        # Item 1: A+ 200 → 150 recebidos + 50. O cartão de cancelamento dos 150 diz que eles voltam a receber (decisão 12), não que
        # "saem das metas". A confirmação grava o mesmo de antes: 200 a receber.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        self.receive(self.pending()[0], '150')
        reply = self.reply('cancela o lançamento de 150 da A+ Gastronomia')
        self.assertNotIn('sai das metas', reply)
        self.assertIn('volta a receber deste trabalho', reply)
        line = next(r for r in self.store.snapshot(PAID)['ledger'] if r['status'] == 'received')
        self.cancel(line)
        self.assertEqual(self.totals(), (0, 20000))

    def test_partial_after_the_rest_was_cancelled_still_comes_back(self):
        # Mesmo critério do servidor (a marca do parcial): A+ 200 → 150 + 50; o dono cancela os 50; o cartão dos 150 diz que voltam.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        line = self.pending()[0]
        self.receive(line, '150')
        self.cancel(self.pending()[0])
        self.assertIn('volta a receber deste trabalho', self.reply('cancela o lançamento de 150 da A+ Gastronomia'))

    def test_single_received_line_still_leaves_the_goals(self):
        # Guarda: um recebido sozinho, sem parcial, sai das metas ao ser cancelado (como antes).
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        self.receive(self.pending()[0])
        self.assertIn('sai das metas', self.reply('cancela o lançamento de 200 da A+ Gastronomia'))


class RestNameTest(LineHelpers):
    def test_rest_of_a_rest_keeps_the_simple_name(self):
        # Item 3: 200 → 150 + "Restante de Lançado antes" (50); "Outro valor" 20 nesse restante: o novo restante (30) fica com o mesmo
        # nome, sem "Restante de Restante de …". Valores: 150 + 20 recebidos e 30 a receber.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        self.receive(self.pending()[0], '150')
        rest = self.pending()[0]
        self.assertEqual(rest['label'], 'Restante de Lançado antes')
        self.receive(rest, '20')
        self.assertEqual([(r['label'], r['amount_cents']) for r in self.pending()], [('Restante de Lançado antes', 3000)])
        self.assertEqual(self.totals(), (17000, 3000))

    def test_rest_of_a_shift_rest(self):
        # RT166 10h–15h (110), "Recebi" e o Pix não cai: "Restante do turno de 10/12" (110). "Outro valor" 100 nele: o restante de 10
        # continua "Restante do turno de 10/12".
        self.start()
        self.close()
        line = self.pending()[0]
        self.receive(line)
        self.cancel(self.row(line['id']))
        rest = self.pending()[0]
        self.assertEqual(rest['label'], 'Restante do turno de 10/12')
        self.receive(rest, '100')
        self.assertEqual([(r['label'], r['amount_cents']) for r in self.pending()], [('Restante do turno de 10/12', 1000)])


class LegacyFixedTicketTest(LineHelpers):
    def test_ticket_on_a_legacy_fixed_shift_with_a_base(self):
        # Item 4: turno de valor fixo de versão anterior na RT166 (fixo R$ 150, divisor 33) com R$ 100 a receber ligados ("Sim").
        # Comanda de R$ 330 (+R$ 10): o trabalho fica com o valor combinado (100); a mensagem não diz que 100 "cobrem o turno" de 160.
        self.store.apply(self.card('pending', '100'))
        shift = legacy_fixed_shift(self.store, 'rt166', WORK, '10:00', 15000)
        self.clock.return_value = WORK
        self.close()
        self.assertEqual(self.totals(), (0, 10000))
        _, message = self.ticket(shift)
        self.assertNotIn('cobre o turno', message)
        self.assertIn('este trabalho fica com o valor combinado (R$ 100,00); a comissão não muda o a receber', message)
        self.assertEqual(self.totals(), (0, 10000))


class RegisterEarningsTotalTest(LineHelpers):
    def test_sim_on_a_job_with_hours_shows_the_total(self):
        # Item 5: Bar Hora 80 + 5h "Sim" (80 + 70 = 150). "Registrar ganhos" da agenda das 10h às 16h (6h = 180), "Sim": a diferença
        # de 30 entra a receber, e a mensagem diz o total, como o formulário: "(R$ 180,00 no total)".
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        line = self.pending()[0]
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '5', 'amounts': ['150'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        answer(self.store, card, same_job=True)
        self.clock.return_value = PAID
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar', 'state': 'confirmed', 'workplace_id': self.hourly,
                            'date': WORK, 'start_time': '10:00'})
        job = next(j for j in self.store.snapshot(PAID)['schedule'] if j['state'] == 'confirmed')
        from same_job_answer import command
        result = command(self.store, {'entity': 'agenda', 'action': 'complete', 'request_key': 'ganhos', 'id': job['id'], 'revision': job['revision'],
                                      'start_time': '10:00', 'end_time': '16:00', 'date': DUE, 'same_job': True, 'same_job_entry': line['id']})
        self.assertIn('R$ 150,00 da Bar Hora ficou como estava e a diferença das horas, R$ 30,00', result['message'])
        self.assertIn('ligada ao mesmo trabalho (R$ 180,00 no total).', result['message'])
        self.assertEqual(self.totals(), (0, 18000))


if __name__ == '__main__':
    unittest.main()
