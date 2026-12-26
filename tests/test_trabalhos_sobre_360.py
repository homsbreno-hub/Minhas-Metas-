"""Área "Meus trabalhos e ganhos" (#29) sobre a 3.6.0 publicada: onde o serviço, a duração e o acordo do cliente cruzam com
"É o mesmo trabalho?" (#58), a conta do trabalho e o Desfazer. Soma à mão em cada teste. Dados fictícios."""
import unittest

from domain import SameJobQuestion
from same_job_answer import answer
from test_bateria4_pr47 import LineHelpers
from test_conta_do_trabalho import DUE, PAID, WORK


class SameJobDetailsTest(LineHelpers):
    def details(self, ident):
        row = self.row(ident)
        return row['service'], row['duration_minutes']

    def test_sim_in_the_form_keeps_service_and_duration_on_the_chosen_entry(self):
        # Central Fixa: R$ 200 a receber do trabalho de 10/12. "Já recebi 200" com serviço "Copa" e duração 4h, "Sim": nada novo é
        # lançado; os 200 ficam recebidos e o serviço e a duração vão para o lançamento escolhido. O Desfazer tira os dois.
        self.store.apply(self.card('pending', '200', source='Central Fixa'))
        line = self.pending()[0]
        self.clock.return_value = PAID
        card = self.card('payment', '200', source='Central Fixa', date=PAID, service='Copa', duration='4')
        answer(self.store, card, same_job=True)
        self.assertEqual(self.totals(), (20000, 0))
        self.assertEqual(self.details(line['id']), ('Copa', 240))
        self.undo(card)
        self.assertEqual(self.totals(), (0, 20000))
        self.assertEqual(self.details(line['id']), (None, None))

    def agenda(self, place):
        known = {j['id'] for j in self.store.snapshot(PAID)['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': self.key('agendar'), 'state': 'confirmed', 'workplace_id': place,
                            'date': WORK, 'start_time': '10:00'})
        return next(j for j in self.store.snapshot(PAID)['schedule'] if j['id'] not in known)

    def complete(self, job, end, entry, key=None):
        payload = {'entity': 'agenda', 'action': 'complete', 'request_key': key or self.key('ganhos'), 'id': job['id'], 'revision': job['revision'],
                   'workplace_id': self.hourly, 'start_time': '10:00', 'end_time': end, 'date': DUE, 'service': 'Garçom', 'duration': '9'}
        try:
            self.store.command(payload)
        except SameJobQuestion as asked:
            return self.store.command({**payload, 'same_job': True, 'same_job_entry': entry, 'same_job_token': asked.question['token']})
        raise AssertionError('"Registrar ganhos" não perguntou "É o mesmo trabalho?"')

    def test_agenda_completion_with_sim_records_the_worked_time_on_the_chosen_entry(self):
        # Bar Hora (R$ 30/h): R$ 80 a receber de 10/12; "Registrar ganhos" da agenda das 10h às 15h (5h = 150), "Sim": 80 + 70 da diferença
        # das horas (decisão 5). Serviço "Garçom" e duração = chegada até a saída (5h, não as 9h digitadas) no lançamento escolhido.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        line = self.pending()[0]
        self.clock.return_value = PAID
        self.complete(self.agenda(self.hourly), '15:00', line['id'])
        self.assertEqual(self.totals(), (0, 15000))
        self.assertEqual(self.details(line['id']), ('Garçom', 300))

    def test_agenda_completion_on_a_closed_shift_keeps_the_shift_time(self):
        # Bar Hora: R$ 80 a receber de 10/12 e turno das 10h às 13h (3h = 90), "Sim": 80 + 10. Depois, "Registrar ganhos" da agenda do
        # mesmo dia das 10h às 15h, "Sim": as horas já estão no turno (nada muda no valor) e a duração continua a do turno (3h).
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        line = self.pending()[0]
        self.start(self.hourly)
        self.close(end='13:00', entry=line['id'])
        self.assertEqual(self.totals(), (0, 9000))
        self.clock.return_value = PAID
        self.complete(self.agenda(self.hourly), '15:00', line['id'])
        self.assertEqual(self.totals(), (0, 9000))
        self.assertEqual(self.details(line['id']), ('Garçom', 180))

    def test_undo_of_the_completion_is_refused_after_the_job_changed(self):
        # Bar Hora: R$ 80 a receber; "Registrar ganhos" das 10h às 15h, "Sim": 80 + 70. Depois "Outro valor" 50 nos 80 (50 + 30 + 70).
        # Desfazer o "Registrar ganhos" agora deixaria a conta do trabalho errada: é recusado e nada muda (3d9606c: aceitava).
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        line = self.pending()[0]
        self.clock.return_value = PAID
        key = self.key('ganhos')
        self.complete(self.agenda(self.hourly), '15:00', line['id'], key=key)
        self.receive(self.row(line['id']), '50')
        self.assertEqual(self.totals(), (5000, 10000))
        with self.assertRaisesRegex(ValueError, 'mudou depois desta ação'):
            self.undo(key)
        self.assertEqual(self.totals(), (5000, 10000))

    def test_agreement_does_not_change_launched_entries(self):
        # Acordo salvo (prazo de 15 dias) depois do lançamento: o valor e a previsão do que já existe ficam iguais.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        before = self.pending()[0]
        self.store.edit_agreement({'request_key': 'acordo-1', 'id': self.hourly, 'expected': {'payment_days': None, 'notes': ''}, 'payment_days': 15, 'notes': ''})
        after = self.row(before['id'])
        self.assertEqual((after['amount_cents'], after['due_on'], after['status']), (before['amount_cents'], before['due_on'], before['status']))


if __name__ == '__main__':
    unittest.main()
