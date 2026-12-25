"""Issue #45: trabalho de freelance de valor fixo com lançamento agendado não depende de turno.

Sem turno, ele fica aguardando o recebimento: a agenda continua confirmada e ligada ao lançamento, nada trava depois do
dia do trabalho, o recebimento aparece na lista pela data prevista e, ao ser confirmado, conclui a agenda sem criar outro
lançamento. Com turno (pelo botão geral), o fechamento reaproveita o mesmo lançamento.
"""
from same_job_answer import answer
from test_prepaid_agenda_shift import DUE, WORK, Scenario


class FixedJobWithoutShiftTest(Scenario):
    def assert_waiting(self):
        state = self.store.snapshot()
        job = self.job()
        self.assertEqual((job['state'], job['awaiting_shift'], job['agreed_cents'], job['due_on']), ('confirmed', False, 20000, DUE))
        self.assertEqual([(r['id'], r['status'], r['amount_cents'], r['work_on']) for r in state['ledger']], [(job['entry_id'], 'scheduled', 20000, WORK)])
        return state

    def test_job_waits_for_the_payment_without_a_shift(self):
        self.assert_waiting()
        # Depois do dia do trabalho e antes da previsão: nada muda, nem ao reabrir a base (reconciliação da agenda).
        self.clock.return_value = '2026-12-07'
        self.assertEqual(self.assert_waiting()['due'], [])
        self.open_store()
        self.assert_waiting()
        # Na data prevista, o recebimento aparece em "Esperando você".
        self.clock.return_value = DUE
        state = self.assert_waiting()
        self.assertEqual([r['id'] for r in state['due']], [self.job()['entry_id']])
        entry = self.entry()
        self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': DUE, 'request_key': 'receber-no-dia'})
        state = self.store.snapshot()
        self.assertEqual([(r['id'], r['status'], r['received_on']) for r in state['ledger']], [(entry['id'], 'received', DUE)])
        job = self.job()
        self.assertEqual((job['state'], job['entry_id'], job['awaiting_shift']), ('worked', entry['id'], False))
        self.assertEqual(state['due'], [])
        self.assert_totals(20000, 0)

    def test_not_worked_cancels_the_job_and_its_scheduled_entry(self):
        self.clock.return_value = WORK
        job = self.job()
        self.store.command({'entity': 'agenda', 'action': 'cancel', 'id': job['id'], 'revision': job['revision'], 'request_key': 'nao-trabalhei'})
        self.assertEqual((self.job()['state'], self.entry()['status']), ('cancelled', 'cancelled'))
        self.assert_totals(0, 0)

    def test_shift_from_the_general_button_reuses_the_scheduled_entry(self):
        self.start(linked=False)
        self.assertEqual(self.store.snapshot()['active_shift']['rate_cents'], 0)
        self.close()
        state = self.store.snapshot()
        self.assertEqual([(r['status'], r['amount_cents'], bool(r['shift_id'])) for r in state['ledger']], [('pending', 20000, True)])
        self.assertEqual((self.job()['state'], self.job()['entry_id']), ('worked', state['ledger'][0]['id']))


class ShiftMessagesTest(Scenario):
    """Valor fixo registra chegada e saída sem falar em estimativa correndo; por hora continua como antes."""

    def test_fixed_shift_messages(self):
        # Turno só por hora (regra do dono): o início de valor fixo é recusado pelo botão geral, com o caminho certo e sem gravar nada.
        self.clock.return_value = WORK
        with self.assertRaisesRegex(ValueError, r'^Buffet fictício é de valor fixo: trabalho de valor fixo não tem turno e fica aguardando o recebimento\. '
                                                r'Para lançar o valor, use “Fazer um registro”\. Nada foi iniciado\.$'):
            self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.place, 'fixed_amount': '200'}))
        self.assertIsNone(self.store.snapshot()['active_shift'])
        # O turno de valor fixo que ficou aberto numa versão anterior encerra no trabalho agendado: valor e previsão ficam, e o
        # programado passa a a receber (decisão do dono, 25/12).
        self.start(linked=True)
        message = self.close()
        self.assertEqual(message, 'Turno encerrado e ligado ao trabalho que já existia: R$ 200,00 da Buffet fictício, que passou de programado para a receber, '
                                  'previsto para 10/12. Valor e data prevista ficaram iguais; nada novo foi lançado.')
        # Sem lançamento no dia, o turno fixo lança o valor combinado.
        self.restart()
        job = self.job()
        self.store.command({'entity': 'agenda', 'action': 'cancel', 'id': job['id'], 'revision': job['revision'], 'request_key': 'sem-agenda'})
        self.start(linked=False)
        message = self.close()
        self.assertTrue(message.startswith('Saída registrada: R$ 200,00 pelo valor combinado a receber.'), message)
        self.assertNotIn('comissão', message)
        self.assertNotIn('pelo trabalho', message)

    def test_hourly_shift_messages_do_not_change(self):
        place = self.store.add_workplace({'name': 'Bar fictício', 'mode': 'hourly', 'amount': '30'})
        self.clock.return_value = WORK
        message = self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': place}))
        self.assertEqual(message, 'Turno na Bar fictício iniciado às 10:00. A estimativa já começou; o total só entra nas metas como a receber ao encerrar o turno.')
        message = self.close()
        self.assertTrue(message.startswith('Turno encerrado: R$ 150,00 pelo trabalho + R$ 0,00 de comissão = R$ 150,00 a receber.'), message)


class ReviewFindingsTest(Scenario):
    """Revisão independente da issue #45: um teste por achado alto, no servidor."""

    def test_agenda_link_is_refused_for_a_fixed_job(self):
        # ALTO 1: o turno nunca fica ligado a um trabalho de valor fixo; nada é iniciado.
        self.refused_link()
        state = self.store.snapshot()
        self.assertIsNone(state['active_shift'])
        self.assertEqual([(r['status'], r['amount_cents']) for r in state['ledger']], [('scheduled', 20000)])

    def test_closing_without_a_forecast_keeps_the_due_date_of_the_reused_entry(self):
        # ALTO 2: sem previsão informada, o lançamento reaproveitado continua com a data prevista dele, não a de hoje.
        self.start(linked=False)
        answer(self.store, self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00'}), same_job=True)
        state = self.store.snapshot()
        self.assertEqual([(r['status'], r['amount_cents'], r['due_on']) for r in state['ledger']], [('pending', 20000, DUE)])
        self.assertEqual(state['due'], [])

    def test_changing_the_client_to_hourly_keeps_the_fixed_job_as_it_was(self):
        # ALTO 3: o trabalho foi lançado com valor fixo (R$ 200). O cliente passa a cobrar por hora (R$ 20/h): o trabalho continua
        # de valor fixo, sem turno pela agenda, e um turno por hora no mesmo dia não troca os R$ 200 pelas horas.
        entry = self.entry()
        self.store.edit_workplace({'request_key': 'troca-forma', 'id': self.place, 'mode': 'hourly', 'amount': '20',
                                   'expected': {'mode': 'fixed', 'amount_cents': 15000}})
        self.assertEqual(self.job()['pay_mode'], 'fixed')
        self.clock.return_value = WORK
        with self.assertRaisesRegex(ValueError, 'valor fixo'):
            self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.place, 'agenda_id': self.job_id}))
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.place}))
        # Issue #58: o turno por hora do mesmo dia pergunta; "Sim" mantém os R$ 200 (as horas não entram por cima).
        with self.assertRaisesRegex(ValueError, 'É o mesmo trabalho'):
            self.close(same_job=None)
        self.close()
        state = self.store.snapshot()
        self.assertEqual([(r['id'], r['status'], r['amount_cents'], r['due_on']) for r in state['ledger']], [(entry['id'], 'pending', 20000, DUE)])
        job = self.job()
        self.assertEqual((job['state'], job['entry_id'], job['pay_mode']), ('worked', entry['id'], 'fixed'))
        # Um trabalho novo, lançado depois da troca, já segue a forma nova.
        other = self.book('depois-da-troca', day='2026-12-06')
        self.assertEqual(self.job(other)['pay_mode'], 'hourly')

    def test_fixed_shift_opened_from_the_agenda_before_the_fix_closes_on_its_job(self):
        # Turno de valor fixo aberto pela agenda na versão anterior (como o do dono): ao encerrar sem previsão, reaproveita o
        # lançamento do trabalho ligado, com a data prevista dele, e não cria outro.
        self.start(linked=False)
        shift = self.store.snapshot()['active_shift']
        with self.store.connection() as db:
            db.execute('INSERT INTO shift_agenda VALUES(?,?)', (shift['id'], self.job_id))
        self.assertEqual(self.store.snapshot()['active_shift']['agenda_id'], self.job_id)
        answer(self.store, self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00'}), same_job=True)
        state = self.store.snapshot()
        self.assertEqual([(r['status'], r['amount_cents'], r['due_on'], bool(r['shift_id'])) for r in state['ledger']], [('pending', 20000, DUE, True)])
        self.assertEqual(self.job()['state'], 'worked')
