"""Bateria 3 do PR #47 (revisão de 2716617, 23 achados) e decisão 10 do dono (#58). Cada teste tem a soma feita à mão e falha no
código de antes da correção (9e5f592). RT166: 5h × R$ 22 = R$ 110; comanda de R$ 330 ÷ 33 = R$ 10. Bar Hora: R$ 30/h. Dados fictícios."""
import json
import unittest

from same_job_answer import answer, command, question
from test_conta_do_trabalho import BOOK, DUE, PAID, WORK, Base


class Helpers(Base):
    def row(self, ident):
        return next(r for r in self.store.snapshot()['ledger'] if r['id'] == ident)

    def pending(self):
        return [r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending']

    def linked(self, shift):
        return sorted((r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger'] if r['shift_id'] == shift and r['status'] != 'cancelled')

    def receive(self, row, amount=None, key=None):
        payload = {'action': 'receive', 'id': row['id'], 'revision': self.row(row['id'])['revision'], 'date': PAID, 'request_key': key or self.key('receber')}
        if amount is not None:
            payload['amount'] = amount
        self.clock.return_value = PAID
        return self.store.command(payload)

    def cancel(self, row):
        key = self.key('cancelar')
        result = self.store.command({'action': 'cancel', 'id': row['id'], 'revision': self.row(row['id'])['revision'], 'request_key': key})
        return key, result

    def undo_key(self, key):
        self.undo(key)

    def close_with_ticket(self):
        # Turno RT166 10h–15h com uma comanda de R$ 330 no encerramento: 110 + 10 = R$ 120.
        shift = self.start()
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': WORK}))
        self.close()
        return shift

    def legacy(self, shift):
        """Turno encerrado como a 3.5.0 encerra: sem a conta gravada (shift_account:)."""
        with self.store.connection() as db:
            db.execute('DELETE FROM meta WHERE key=?', ('shift_account:' + shift,))


class LegacyShiftTest(Helpers):
    def legacy_125(self):
        # Turno encerrado pela 3.5.0: 110 + (330 + 165) ÷ 33 = R$ 125 a receber.
        shift = self.start()
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330', '165'], 'date': WORK}))
        self.close()
        self.legacy(shift)
        self.assertEqual(self.active(), [('pending', 12500)])
        return shift

    def test_cancelled_rest_does_not_come_back_with_a_late_ticket(self):
        # "Recebi outro valor" R$ 100 → 100 + 25; o dono cancela os 25; comanda de R$ 330 → 100 + 10 = 110, com "+R$ 10,00". Antes: 135.
        shift = self.legacy_125()
        self.receive(self.pending()[0], '100')
        self.assertEqual(self.active(), [('pending', 2500), ('received', 10000)])
        self.cancel(self.pending()[0])
        _, message = self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 10000)])
        self.assertIn('(+R$ 10,00)', message)

    def test_owner_correction_is_kept_by_a_late_ticket(self):
        # Correção de 125 para 115 (acordo com o cliente) + comanda de R$ 330 → 115 + 10 = 125. Antes: 135.
        shift = self.legacy_125()
        row = self.pending()[0]
        self.store.command({'action': 'edit', 'id': row['id'], 'revision': row['revision'], 'amount': '115', 'request_key': self.key('editar')})
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 12500)])

    def test_cancelling_the_linked_entry_keeps_comandas_and_undo_gives_it_back(self):
        # Turno da 3.5.0 de R$ 110; "Recebi outro valor" R$ 100 → 100 + 10. O dono cancela o recebido: o vínculo passa para o restante
        # ("Comandas" continua) e, pela decisão 10, os 100 voltam a receber: 110 a receber. O "Desfazer" devolve 100 + 10 e o vínculo.
        shift = self.start()
        self.close()
        self.legacy(shift)
        self.receive(self.pending()[0], '100')
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        key, _ = self.cancel(received)
        self.assertEqual(self.linked(shift), [('pending', 11000)])
        self.undo(key)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 10000)])
        self.assertEqual(self.linked(shift), [('received', 10000)])


class Decision10Test(Helpers):
    def test_cancelled_received_comes_back_at_once_and_the_ticket_adds_only_its_commission(self):
        # Turno R$ 110 sem lançamento antes: 60 recebidos + 50 a receber. Cancelar os 60 → 110 a receber na hora, com o aviso. Comanda
        # de R$ 330 → 120, com "+R$ 10,00" (antes: a comanda levava a 120 com "+R$ 70,00").
        shift = self.start()
        self.close()
        self.receive(self.pending()[0], '60')
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        key, result = self.cancel(received)
        self.assertEqual(self.active(), [('pending', 11000)])
        self.assertIn('R$ 60,00 voltam a receber deste trabalho', result['message'])
        self.assert_job(shift, 11000)
        _, message = self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 12000)])
        self.assertIn('o a receber deste trabalho passa a R$ 120,00 (+R$ 10,00)', message)

    def test_undo_of_the_cancellation_gives_back_60_plus_50(self):
        shift = self.start()
        self.close()
        self.receive(self.pending()[0], '60')
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        key, _ = self.cancel(received)
        self.undo(key)
        self.assertEqual(self.active(), [('pending', 5000), ('received', 6000)])
        self.assert_job(shift, 11000)

    def test_base_b_cancelling_the_50_leaves_80_plus_40(self):
        # Base B: R$ 80 a receber antes; turno com comanda = R$ 120 → 80 + 40. Recebe os 80; a diferença de 40 chega como R$ 50
        # (decisão 4): 130. O dono cancela os 50 → 80 recebidos + 40 a receber na hora = max(turno 120, base 80, recebido 80) = 120.
        self.store.apply(self.card('pending', '80'))
        base = self.store.snapshot()['ledger'][0]
        shift = self.close_with_ticket()
        self.assertEqual(self.active(), [('pending', 4000), ('pending', 8000)])
        self.receive(self.row(base['id']))
        diff = self.pending()[0]
        self.receive(diff, '50')
        self.assertEqual(self.active(), [('received', 5000), ('received', 8000)])
        key, result = self.cancel(self.row(diff['id']))
        self.assertEqual(self.active(), [('pending', 4000), ('received', 8000)])
        self.assertIn('R$ 40,00 voltam a receber deste trabalho', result['message'])
        self.assert_job(shift, 12000)
        self.undo(key)
        self.assertEqual(self.active(), [('received', 5000), ('received', 8000)])

    def test_the_same_by_the_chat_card(self):
        # Pelo chat ("cancelar"): turno R$ 110, 60 recebidos + 50; o cartão cancela os 60 → 110 a receber, e o "Desfazer" volta 60 + 50.
        self.start()
        self.close()
        self.receive(self.pending()[0], '60')
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        card = self.store.proposal({'kind': 'cancel_entry', 'entry_id': received['id'], 'entry_revision': received['revision']})
        message = self.store.apply(card)
        self.assertIn('R$ 60,00 voltam a receber deste trabalho', message)
        self.assertEqual(self.active(), [('pending', 11000)])
        self.undo(card)
        self.assertEqual(self.active(), [('pending', 5000), ('received', 6000)])

    def test_the_base_still_follows_decision_9(self):
        # Base a receber (80) cancelada: sai da conta (decisão 9), nada volta: 30 a receber. Base RECEBIDA cancelada: volta (decisão 11,
        # bateria 4): 30 + 80 = 110, com o aviso.
        self.store.apply(self.card('pending', '80'))
        base = self.store.snapshot()['ledger'][0]
        self.start()
        self.close()
        _, result = self.cancel(self.row(base['id']))
        self.assertEqual(self.active(), [('pending', 3000)])
        self.assertNotIn('voltam a receber', result.get('message', ''))
        self.setUp()
        self.store.apply(self.card('payment', '80', date=BOOK))
        base = self.store.snapshot()['ledger'][0]
        self.start()
        self.close()
        _, result = self.cancel(self.row(base['id']))
        self.assertEqual(self.active(), [('pending', 11000)])
        self.assertIn('R$ 80,00 voltam a receber deste trabalho', result['message'])


class ReceiveOnAJobWithSeveralEntriesTest(Helpers):
    def base_and_difference(self):
        self.store.apply(self.card('pending', '80'))
        base = self.store.snapshot()['ledger'][0]
        shift = self.start()
        self.close()
        return shift, base, next(r for r in self.pending() if r['id'] != base['id'])

    def test_other_value_on_the_difference_is_a_receipt_on_the_job(self):
        # 80 + 30 e "Outro valor" R$ 50 na linha da diferença: 50 recebidos + 60 a receber = 110 (antes: 80 + 50 = 130). Desfazer: 80 + 30.
        shift, base, diff = self.base_and_difference()
        result = self.receive(diff, '50', key='outro')
        self.assertEqual(sum(a for s, a in self.active() if s == 'received'), 5000)
        self.assertEqual(sum(a for s, a in self.active() if s == 'pending'), 6000)
        self.assert_job(shift, 11000)
        self.assertIn('R$ 60,00 continuam a receber', result['message'])
        self.store.command({'action': 'undo', 'event_id': result['event_id'], 'request_key': 'desfazer-outro'})
        self.assertEqual(self.active(), [('pending', 3000), ('pending', 8000)])

    def test_forty_on_the_difference(self):
        # Com R$ 40 na diferença: 40 recebidos + 70 a receber = 110.
        shift, base, diff = self.base_and_difference()
        self.receive(diff, '40')
        self.assertEqual((sum(a for s, a in self.active() if s == 'received'), sum(a for s, a in self.active() if s == 'pending')), (4000, 7000))
        self.assert_job(shift, 11000)

    def test_more_on_the_base_says_what_happened(self):
        # "Outro valor" R$ 100 na base, com 80 + 40 (turno de R$ 120): 100 recebidos sobre o trabalho e R$ 20 continuam a receber; o
        # aviso diz isso (antes: a diferença baixava para 20 sem aviso).
        self.store.apply(self.card('pending', '80'))
        base = self.store.snapshot()['ledger'][0]
        shift = self.close_with_ticket()
        result = self.receive(self.row(base['id']), '100')
        self.assertIn('R$ 20,00 continuam a receber', result['message'])
        self.assertEqual((sum(a for s, a in self.active() if s == 'received'), sum(a for s, a in self.active() if s == 'pending')), (10000, 2000))
        self.assert_job(shift, 12000)

    def test_bar_hora_without_a_shift(self):
        # Bar Hora: R$ 90 a receber + "Diferença das horas" de R$ 30 ("Registrar ganhos" 4h × R$ 30 = 120). "Outro valor" R$ 50 na
        # diferença: 50 recebidos + 70 a receber = 120 (antes: 90 + 50 = 140).
        self.store.apply(self.card('pending', '90', source='Bar Hora'))
        known = {j['id'] for j in self.store.snapshot()['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar', 'state': 'confirmed', 'workplace_id': self.hourly, 'date': WORK})
        job = next(j for j in self.store.snapshot()['schedule'] if j['id'] not in known)
        self.clock.return_value = PAID
        command(self.store, {'entity': 'agenda', 'action': 'complete', 'id': job['id'], 'revision': job['revision'], 'start_time': '11:00', 'end_time': '15:00',
                             'date': DUE, 'request_key': 'ganhos', 'same_job': True})
        self.assertEqual(self.active(), [('pending', 3000), ('pending', 9000)])
        diff = next(r for r in self.pending() if r['amount_cents'] == 3000)
        self.receive(diff, '50')
        self.assertEqual((sum(a for s, a in self.active() if s == 'received'), sum(a for s, a in self.active() if s == 'pending')), (5000, 7000))

    def test_cancelled_ticket_after_receiving_the_difference_lowers_the_base(self):
        # 80 + 40 (turno de R$ 120); o cartão do chat confirma os 40 da diferença (recebimento só dela). Cancelar a comanda (turno de
        # R$ 110): a base a receber baixa para 70 → 70 + 40 = 110 (antes: 80 + 40 = 120). O "Desfazer" volta 80 + 40.
        self.store.apply(self.card('pending', '80'))
        shift = self.close_with_ticket()
        diff = next(r for r in self.pending() if r['amount_cents'] == 4000)
        self.clock.return_value = PAID
        self.store.apply(self.store.proposal({'kind': 'receive', 'entry_id': diff['id'], 'date': PAID}))
        self.assertEqual(self.active(), [('pending', 8000), ('received', 4000)])
        cancelled, message = self.cancel_ticket(shift)
        self.assertEqual(self.active(), [('pending', 7000), ('received', 4000)])
        self.assert_job(shift, 11000)
        self.assertIn('(−R$ 10,00)', message)
        self.undo(cancelled)
        self.assertEqual(self.active(), [('pending', 8000), ('received', 4000)])

    def test_partial_message_uses_the_whole_open_job(self):
        # Chat/formulário "recebi 50 pelo trabalho de 10/12", com 80 + 30 a receber e "Sim": o aviso diz R$ 60,00 a receber (antes: 30).
        self.base_and_difference()
        _, message = self.pay('50')
        self.assertIn('R$ 50,00 da RT166 ficaram recebidos em 12/12 e R$ 60,00 continuam a receber', message)


class EditAndTicketMessagesTest(Helpers):
    def test_correcting_a_received_value_resettles_at_once(self):
        # R$ 80 recebidos antes + diferença de 30 (turno R$ 110). O dono corrige o recebido para R$ 100: na hora, 100 + 10 = 110, com
        # o aviso "(−R$ 20,00)" (antes: 100 + 30 = 130 até a comanda seguinte, que dizia −R$ 10). Desfazer: 80 + 30. Comanda depois: +10.
        self.store.apply(self.card('payment', '80', date=BOOK))
        base = self.store.snapshot()['ledger'][0]
        shift = self.start()
        self.close()
        key = self.key('corrigir')
        result = self.store.command({'action': 'edit', 'id': base['id'], 'revision': self.row(base['id'])['revision'], 'amount': '100', 'request_key': key})
        self.assertEqual(self.active(), [('pending', 1000), ('received', 10000)])
        self.assertIn('o a receber deste trabalho passa a R$ 10,00 (−R$ 20,00)', result['message'])
        self.undo(key)
        self.assertEqual(self.active(), [('pending', 3000), ('received', 8000)])
        _, message = self.ticket(shift)
        self.assertIn('(+R$ 10,00)', message)

    def test_late_ticket_without_effect_says_so_and_can_be_undone(self):
        # R$ 80 recebidos antes; turno 10h–12h = R$ 44 ligado a eles. Comanda de R$ 330: turno de R$ 54, ainda coberto pelos 80. A
        # mensagem diz isso, e o "Desfazer" tira a comanda (antes: resposta de turno aberto e sem "Desfazer").
        self.store.apply(self.card('payment', '80', date=BOOK))
        shift = self.start()
        self.close(end='12:00')
        card, message = self.ticket(shift, time='11:00')
        self.assertIn('o valor já lançado deste trabalho (R$ 80,00) cobre o turno; nada muda no a receber', message)
        self.undo(card)
        with self.store.connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM tickets t WHERE shift_id=? AND id NOT IN (SELECT ticket_id FROM ticket_cancellations)', (shift,)).fetchone()[0], 0)

    def test_released_entry_keeps_the_work_day(self):
        # Turno R$ 110; "Outro valor" 60 → 60 + 50; o dono cancela os 60: o vínculo passa para o restante, e o cancelado continua com o dia
        # do trabalho (10/12) em Registros.
        shift = self.start()
        self.close()
        self.receive(self.pending()[0], '60')
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        self.cancel(received)
        self.assertEqual(self.row(received['id'])['work_on'], WORK)


class QuestionTextsTest(Helpers):
    def test_question_and_record_say_the_same_forecast(self):
        # Base 80 prevista para 30/12; turno de R$ 120 encerrado com a previsão 31/12 no diálogo: a diferença de 40 fica com a previsão
        # da base, 30/12 (bateria 4, data combinada mantida). "Já recebi R$ 100": quita os 80 e 20 da diferença; os R$ 20 que ficam são da
        # diferença, previstos para 30/12, na pergunta e no registro.
        self.store.apply(self.card('pending', '80', date='2026-12-30'))
        shift = self.start()
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': WORK}))
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': '2026-12-31'})
        answer(self.store, card, same_job=True)
        self.clock.return_value = PAID
        pay = self.card('payment', '100', date=PAID)
        asked = question(lambda: self.store.apply(pay))
        self.assertIn('R$ 20,00 continuam a receber, previstos para 30/12', asked['candidates'][0]['effect'])
        answer(self.store, pay, same_job=True)
        self.assertEqual([(r['amount_cents'], r['due_on']) for r in self.pending()], [(2000, '2026-12-30')])

    def test_hours_difference_is_named_by_the_work_day_and_keeps_the_forecast(self):
        # Bar Hora: R$ 80 a receber (trabalho 10/12, previsto 20/12). "Registrar freelance" com 5h (R$ 150), previsão 31/12 e "Sim": a
        # diferença de 70 se chama "Diferença das horas de 10/12" e fica prevista para 20/12, como a pergunta e o aviso dizem.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '5', 'amounts': ['150'], 'date': '2026-12-31',
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        asked = question(lambda: self.store.apply(card))
        self.assertIn('entra a receber, prevista para 20/12, como o lançamento existente', asked['candidates'][0]['effect'])
        message = answer(self.store, card, same_job=True)
        self.assertIn('prevista para 20/12, como o lançamento existente', message)
        diff = next(r for r in self.pending() if r['amount_cents'] == 7000)
        self.assertEqual((diff['label'], diff['due_on']), ('Diferença das horas de 10/12', DUE))

    def test_scheduled_is_called_scheduled(self):
        # Central Fixa 10/12: R$ 100 a receber e R$ 250 programado (outro trabalho). "Recebi R$ 250 pelo trabalho de 10/12": a opção do
        # programado diz "o programado de R$ 250,00 passa a recebido em 12/12" (antes: "os R$ 250,00 a receber").
        self.store.apply(self.card('pending', '100', source='Central Fixa'))
        answer(self.store, self.card('scheduled', '250', source='Central Fixa'), same_job=False)
        self.clock.return_value = PAID
        asked = question(lambda: self.store.apply(self.card('payment', '250', source='Central Fixa', date=PAID)))
        effect = next(c['effect'] for c in asked['candidates'] if c['amount_cents'] == 25000)
        self.assertEqual(effect, 'Sim: o programado de R$ 250,00 passa a recebido em 12/12. Nada novo é lançado.')


class ChatWithReceiptDateTest(Helpers):
    def test_today_and_yesterday_ask_and_make_the_partial(self):
        # "recebi 150 da A+ Gastronomia hoje/ontem" com R$ 200 a receber (trabalho 09/12): a mesma pergunta da decisão 8; "Sim" dá
        # 150 + 50 = 200, com o recebimento na data dita (antes: um recebido novo de 150 ao lado dos 200, R$ 350 no trabalho).
        import chat_rules
        for said, day in (('hoje', PAID), ('ontem', '2026-12-11')):
            with self.subTest(said=said):
                self.setUp()
                self.clock.return_value = PAID
                self.store.apply(self.card('pending', '200', source='A+ Gastronomia', work='2026-12-09'))
                state = self.store.snapshot(PAID)
                asked = chat_rules.interpret(f'recebi 150 da A+ Gastronomia {said}', state)
                self.assertEqual(asked['reply'], 'Esse recebimento de R$ 150,00 é do trabalho de 09/12 (R$ 200,00 a receber de A+ Gastronomia)?')
                yes = chat_rules.interpret('sim', state, asked['draft'])
                self.assertEqual((yes['proposal']['kind'], yes['proposal']['date']), ('receive', day))
                self.store.apply(self.store.proposal(yes['proposal']))
                self.assertEqual(self.active(), [('pending', 5000), ('received', 15000)])
                self.assertEqual(next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')['received_on'], day)


class AgendaWithOpenShiftTest(Helpers):
    def agenda_shift(self):
        # Agenda da Bar Hora em 10/12, R$ 90 programados, turno iniciado por ela.
        known = {j['id'] for j in self.store.snapshot()['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar', 'state': 'confirmed', 'workplace_id': self.hourly, 'date': WORK,
                            'amount': '90', 'payment_date': DUE})
        job = next(j for j in self.store.snapshot()['schedule'] if j['id'] not in known)
        self.start(self.hourly, agenda=job['id'])
        return next(j for j in self.store.snapshot()['schedule'] if j['id'] == job['id'])

    def test_changing_day_or_client_is_refused(self):
        job = self.agenda_shift()
        for change in ({'date': '2026-12-11'}, {'workplace_id': 'rt166'}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'O turno deste trabalho está aberto'):
                self.store.command({'entity': 'agenda', 'action': 'edit', 'id': job['id'], 'revision': job['revision'], 'request_key': self.key('editar'), **change})

    def test_cancelling_its_scheduled_entry_is_refused_on_the_screen_and_in_the_chat(self):
        job = self.agenda_shift()
        entry = self.row(job['entry_id'])
        with self.assertRaisesRegex(ValueError, 'O turno deste trabalho está aberto'):
            self.cancel(entry)
        card = self.store.proposal({'kind': 'cancel_entry', 'entry_id': entry['id'], 'entry_revision': entry['revision']})
        with self.assertRaisesRegex(ValueError, 'O turno deste trabalho está aberto'):
            self.store.apply(card)
        self.assertEqual(self.row(entry['id'])['status'], 'scheduled')


class OvernightShiftTest(Helpers):
    def test_receipt_for_the_day_the_shift_ended_asks(self):
        # Turno RT166 de 30/11 22h a 01/12 02h: 4h × 22 = 88 + comanda de R$ 330 = R$ 98 a receber. "Recebi 90 pelo trabalho de 01/12"
        # pergunta (o turno é candidato nos dois dias) e o "Sim" dá 90 recebidos + 8 = 98 (antes: 98 + 90 = 188).
        import chat_rules
        self.clock.return_value = '2026-11-30'
        self.store.apply(self.store.proposal({'kind': 'start', 'date': '2026-11-30', 'start_time': '22:00', 'workplace_id': 'rt166'}))
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': '2026-11-30'}))
        self.clock.return_value = '2026-12-01'
        answer(self.store, self.store.proposal({'kind': 'close', 'date': '2026-12-01', 'end_time': '02:00', 'payment_date': DUE}), same_job=False)
        self.assertEqual(self.active(), [('pending', 9800)])
        state = self.store.snapshot('2026-12-01')
        reply = chat_rules.interpret('recebi 90 da RT166 pelo trabalho de 01/12', state)['reply']
        self.assertIn('R$ 98,00', reply)
        card = self.card('payment', '90', work='2026-12-01', date='2026-12-01')
        answer(self.store, card, same_job=True)
        self.assertEqual(self.active(), [('pending', 800), ('received', 9000)])


class BaseCorrectionTest(Helpers):
    """Homologação do #57 (57ea551), cenário "base corrigida": a base a receber ou programada com o valor corrigido refaz a conta na
    hora. Bar Hora a R$ 30/h, turno das 10h00 às 13h05 = 3h05 × 30 = R$ 92,50; base de R$ 80 → diferença de 12,50."""

    def closed(self, kind='pending'):
        self.store.apply(self.card(kind, '80', source='Bar Hora'))
        base = self.store.snapshot()['ledger'][0]
        shift = self.start(self.hourly)
        self.close(end='13:05')
        self.assertEqual(self.active(), [('pending', 1250), ('pending', 8000)])
        return shift, base

    def edit(self, row, amount):
        key = self.key('corrigir')
        result = self.store.command({'action': 'edit', 'id': row['id'], 'revision': self.row(row['id'])['revision'], 'amount': amount, 'request_key': key})
        return key, result

    def test_corrected_base_to_receive(self):
        # 80 → 90: max(92,50; 90; 0) = 92,50 → 90 + 2,50. 80 → 100: 100, a diferença sai e o aviso diz. 80 → 70: 70 + 22,50. Cada Desfazer
        # volta 80 + 12,50 (antes: 90 + 12,50 = 102,50; 100 + 12,50; 70 + 12,50).
        for amount, rows, said in (('90', [('pending', 250), ('pending', 9000)], '(−R$ 10,00)'),
                                   ('100', [('pending', 10000)], 'saiu, porque o que foi lançado cobre o trabalho; o a receber deste trabalho passa a R$ 100,00 (−R$ 12,50)'),
                                   ('70', [('pending', 2250), ('pending', 7000)], '(+R$ 10,00)')):
            with self.subTest(amount=amount):
                self.setUp()
                shift, base = self.closed()
                key, result = self.edit(base, amount)
                self.assertEqual(self.active(), rows)
                self.assertIn(said, result['message'])
                self.assert_job(shift, sum(a for _, a in rows))
                self.undo(key)
                self.assertEqual(self.active(), [('pending', 1250), ('pending', 8000)])

    def test_corrected_base_scheduled_before_the_shift(self):
        # Base lançada como programado antes do turno (passa a a receber no encerramento): 80 → 90 dá 90 + 2,50; o Desfazer volta 80 + 12,50.
        shift, base = self.closed('scheduled')
        key, _ = self.edit(base, '90')
        self.assertEqual(self.active(), [('pending', 250), ('pending', 9000)])
        self.undo(key)
        self.assertEqual(self.active(), [('pending', 1250), ('pending', 8000)])

    def test_corrected_difference_or_rest_is_a_discount_that_stays(self):
        # A diferença (12,50 → 10) e o restante de um parcial (42,50 → 40) corrigidos pelo dono são desconto: a conta é refeita e nada
        # volta (80 + 10 = 90; 50 + 40 = 90).
        shift, base = self.closed()
        diff = next(r for r in self.pending() if r['amount_cents'] == 1250)
        self.edit(diff, '10')
        self.assertEqual(self.active(), [('pending', 1000), ('pending', 8000)])
        self.setUp()
        self.start(self.hourly)
        self.close(end='13:05')
        self.receive(self.pending()[0], '50')
        rest = self.pending()[0]
        self.assertEqual(rest['amount_cents'], 4250)
        self.edit(rest, '40')
        self.assertEqual(self.active(), [('pending', 4000), ('received', 5000)])


if __name__ == '__main__':
    unittest.main()
