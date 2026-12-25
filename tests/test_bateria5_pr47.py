"""Bateria 5 do PR #47 (revisão de c49d06c, 23 achados, ~17 defeitos). Cada teste tem a soma e a data feitas à mão e falha no código
de c49d06c, salvo as guardas indicadas. As mesmas regras também passam pelo teste de propriedade (tests/test_conta_fuzz.py). RT166:
5h × R$ 22 = R$ 110; comanda de R$ 330 ÷ 33 = R$ 10. Dados fictícios."""
import unittest
import uuid

import chat_rules
from same_job_answer import answer, command, question
from test_bateria4_pr47 import LineHelpers
from test_conta_do_trabalho import BOOK, DUE, PAID, WORK


class ProjectCounterTest(LineHelpers):
    def project(self, rate=8000):
        ident = uuid.uuid4().hex
        with self.store.connection() as db:
            db.execute("INSERT INTO workplaces(id,name,mode,amount_cents,commission_divisor,category) VALUES(?,?,'hourly',?,NULL,'project')", (ident, 'Cliente Projeto', rate))
        return ident

    def test_returned_value_stays_a_project(self):
        # Contador de 09:00 às 12:20: 200 min × R$ 80 = R$ 266,67 (projeto). "Recebi" e o Pix não cai: os 266,67 voltam a receber como
        # PROJETO, num "Restante do contador de 10/12", fora da meta mensal de freelance (antes: freelance, "Restante do turno").
        place = self.project()
        self.start(place, time='09:00')
        self.close(end='12:20')
        row = self.pending()[0]
        self.assertEqual((row['amount_cents'], row['income_category']), (26667, 'project'))
        self.receive(row)
        self.cancel(self.row(row['id']))
        back = self.pending()
        self.assertEqual([(r['amount_cents'], r['income_category'], r['label']) for r in back], [(26667, 'project', 'Restante do contador de 10/12')])
        self.assertEqual(self.store.snapshot(PAID)['monthly_pending_cents'], 0)


class PaidBeforeAgendaTest(LineHelpers):
    def test_agenda_is_done_after_the_close_and_a_second_shift_is_refused(self):
        # Bar Hora: agenda de 10/12 com R$ 90, pagos antes. Turno pela agenda das 10h às 15h: 5h × 30 = 150 → 90 recebidos + 60 a receber.
        # Depois do encerramento a agenda não espera turno (antes: "Pago antes · falta o turno") e o segundo início pela agenda é recusado.
        known = {j['id'] for j in self.store.snapshot()['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar', 'state': 'confirmed', 'workplace_id': self.hourly, 'date': WORK,
                            'amount': '90', 'payment_date': BOOK})
        job = next(j for j in self.store.snapshot()['schedule'] if j['id'] not in known)
        answer(self.store, self.card('payment', '90', source='Bar Hora', date=BOOK), same_job=True)
        self.start(self.hourly, agenda=job['id'])
        answer(self.store, self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE}), same_job=True)
        self.assertEqual(self.totals(), (9000, 6000))
        after = next(j for j in self.store.snapshot(WORK)['schedule'] if j['id'] == job['id'])
        self.assertFalse(after.get('awaiting_shift'))
        with self.assertRaises(ValueError):
            self.start(self.hourly, time='16:00', agenda=job['id'])


class Legacy350Test(LineHelpers):
    def legacy(self, discount=True):
        # Turno da 3.5.0 gravado como ela grava: o lançamento nasce no encerramento por um INSERT, sem evento. Com ``discount``, o dono
        # corrige 110 para 100 ainda na 3.5.0.
        shift, entry = uuid.uuid4().hex, uuid.uuid4().hex
        with self.store.connection() as db:
            db.execute("INSERT INTO shifts VALUES(?,?,?,'closed','rt166','RT166',2200,0,33,NULL)", (shift, WORK + 'T10:00:00-03:00', WORK + 'T15:00:00-03:00'))
            db.execute("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)", (entry, 'RT166', 'Turno de 10/12 — 5h00', 11000, 'pending', None, DUE, shift, WORK + 'T15:00:00-03:00', 'proposta-350'))
            if discount:
                self.store._ledger_change(db, db.execute('SELECT * FROM ledger WHERE id=?', (entry,)).fetchone(), {'amount_cents': 10000}, 'desconto-350')
        return shift, entry

    def test_discount_of_the_350_stays_and_the_cancelled_60_come_back_exactly(self):
        # 110 com desconto para 100 (3.5.0); "Outro valor" 60 → 60 + 40; o Pix não cai: voltam exatamente 60 → 100 a receber, com
        # "R$ 60,00 voltam" (antes: 110, "R$ 70,00 voltam").
        shift, entry = self.legacy()
        self.receive(self.row(entry), '60')
        _, result = self.cancel(self.row(entry))
        self.assertEqual(self.totals(), (0, 10000))
        self.assertIn('R$ 60,00 voltam a receber deste trabalho', result['message'])

    def test_receipt_cancelled_then_a_ticket_adds_only_its_commission(self):
        # "Recebi" 100 e cancelamento: 100 a receber; comanda de 330: 110, com "+R$ 10,00" e sem "outro acerto" (antes: 120, "+R$ 20,00").
        shift, entry = self.legacy()
        self.receive(self.row(entry))
        self.cancel(self.row(entry))
        _, message = self.ticket(shift)
        self.assertEqual(self.totals(), (0, 11000))
        self.assertIn('(+R$ 10,00)', message)
        self.assertNotIn('outro acerto', message)

    def test_discount_given_in_the_pr_on_a_350_shift(self):
        # Turno da 3.5.0 de 110 sem desconto; na 3.6.0 "Outro valor" 60 → 60 + 50; o dono corrige o restante para 40 (desconto); o Pix
        # não cai: 40 + 60 = 100 a receber, com "R$ 60,00 voltam" (antes: 110, "R$ 70,00").
        shift, entry = self.legacy(discount=False)
        self.receive(self.row(entry), '60')
        rest = self.pending()[0]
        self.edit(rest, '40')
        _, result = self.cancel(self.row(entry))
        self.assertEqual(self.totals(), (0, 10000))
        self.assertIn('R$ 60,00 voltam a receber deste trabalho', result['message'])


class CorrectionsTest(LineHelpers):
    def test_partial_without_shift_rest_comes_back_after_a_wrong_correction(self):
        # A+ 200 → 150 + 50; o recebido corrigido para 260 (engano) zera o restante; corrigido depois para 160: 160 + 40 = 200 (antes: 160,
        # sem restante). Corrigido para 100: 100 + 100.
        for last, expected in (('160', (16000, 4000)), ('100', (10000, 10000))):
            with self.subTest(last=last):
                self.setUp()
                self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
                self.receive(self.pending()[0], '150')
                received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
                self.edit(received, '260')
                self.assertEqual(self.totals(), (26000, 0))
                key, result = self.edit(self.row(received['id']), last)
                self.assertEqual(self.totals(), expected)
                self.assertIn('O restante deste trabalho acompanha a correção', result['message'])
                self.undo(key)
                self.assertEqual(self.totals(), (26000, 0))

    def test_correcting_the_received_part_of_a_base_never_passes_the_shift(self):
        # Base de 100 a receber; turno de 110 → 100 + 10. "Outro valor" 50 na base → 50 + 50 + 10. Corrigido para 70: o trabalho fica em
        # 110 (70 + 40), não 120. Base de 150 com turno de 110: "Outro valor" 100 → 100 + 50; corrigido para 120: 120 + 30 = 150 (antes 170).
        for base, paid, fixed, expected in (('100', '50', '70', (7000, 4000)), ('150', '100', '120', (12000, 3000))):
            with self.subTest(base=base):
                self.setUp()
                self.store.apply(self.card('pending', base))
                first = self.store.snapshot()['ledger'][0]
                shift = self.start()
                self.close()
                self.receive(self.row(first['id']), paid)
                self.edit(self.row(first['id']), fixed)
                self.assertEqual(self.totals(), expected)
                self.assert_job(shift, sum(expected))


class UndoCloseTest(LineHelpers):
    def test_undo_of_the_close_after_a_late_ticket_is_refused(self):
        # Base de 115; turno de 110 com "Sim" (a base cobre); comanda de 330 em outro aparelho → 115 + 5; o "Desfazer" do encerramento
        # é recusado (antes: o turno reabria, com o R$ 5 órfão).
        self.store.apply(self.card('pending', '115'))
        shift = self.start()
        self.close()
        self.ticket(shift)
        self.assertEqual(self.totals(), (0, 12000))
        event = next(e for e in self.store.export()['tables']['action_events'] if e['entity'] == 'shift' and not e['undone'])
        with self.assertRaisesRegex(ValueError, 'Este trabalho mudou depois desta ação'):
            self.store.command({'action': 'undo', 'event_id': event['id'], 'request_key': 'desfazer-encerramento'})
        self.assertEqual(self.totals(), (0, 12000))
        self.assertIsNone(self.store.snapshot(PAID)['active_shift'])


class ForecastTest(LineHelpers):
    def test_question_shows_the_date_recorded_when_a_rest_is_open(self):
        # Base de 80 prevista para 20/12; "Outro valor" 60 → 60 + 20; o restante é remarcado para 30/12. Turno de 110 com "Sim": a pergunta
        # diz 20/12, e a diferença de 30 nasce à parte com 20/12 (antes: somada ao restante de 30/12).
        self.store.apply(self.card('pending', '80'))
        base = self.store.snapshot()['ledger'][0]
        self.receive(base, '60')
        rest = self.pending()[0]
        self.store.command({'action': 'reschedule', 'id': rest['id'], 'revision': rest['revision'], 'date': '2026-12-30', 'request_key': 'remarcar'})
        self.start()
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE})
        asked = question(lambda: self.store.apply(card))
        self.assertIn('prevista para 20/12, como o lançamento existente', asked['candidates'][0]['effect'])
        answer(self.store, card, same_job=True)
        self.assertEqual(sorted((r['amount_cents'], r['due_on']) for r in self.pending()), [(2000, '2026-12-30'), (3000, DUE)])

    def test_midnight_difference_stays_on_the_work_day_of_the_base(self):
        # Base de 80 para o trabalho de 01/12; turno de 30/11 22h a 01/12 02h (88): a pergunta cita 01/12, e a diferença de 8 fica no dia
        # 01/12, como a base (antes: 30/11, e o trabalho dividido entre novembro e dezembro).
        self.clock.return_value = '2026-11-30'
        self.store.apply(self.card('pending', '80', work='2026-12-01'))
        self.store.apply(self.store.proposal({'kind': 'start', 'date': '2026-11-30', 'start_time': '22:00', 'workplace_id': 'rt166'}))
        self.clock.return_value = '2026-12-01'
        card = self.store.proposal({'kind': 'close', 'date': '2026-12-01', 'end_time': '02:00', 'payment_date': DUE})
        with self.assertRaisesRegex(ValueError, 'para 01/12'):
            self.store.apply(card)
        answer(self.store, card, same_job=True)
        self.assertEqual(sorted((r['amount_cents'], r['work_on']) for r in self.pending()), [(800, '2026-12-01'), (8000, '2026-12-01')])

    def test_decision_11_notice_always_says_the_date(self):
        # 80 recebidos antes (sem previsão) + diferença de 30 prevista para 20/12; cancelar os 80: "voltam a receber…, previstos para 20/12".
        shift, base, diff = self.base_and_difference('payment')
        _, result = self.cancel(self.row(base['id']))
        self.assertIn('R$ 80,00 voltam a receber deste trabalho, previstos para 20/12', result['message'])


class TextsTest(LineHelpers):
    def test_chat_cancel_card_of_a_received_shift_entry_says_it_comes_back(self):
        # Base de 80 recebida + 30 (turno de 110): o cartão do chat diz que o valor volta a receber, não que "sai das metas".
        self.base_and_difference('payment')
        reply = chat_rules.interpret('cancela o lançamento de 80 da RT166', self.store.snapshot(PAID))['reply']
        self.assertIn('volta a receber deste trabalho', reply)
        self.assertNotIn('sai das metas', reply)

    def test_shift_close_text_on_the_day_it_ends_and_with_two_jobs(self):
        # (a) Turno de 30/11 22h e R$ 98 a receber para 01/12: "saí 2h" cita os R$ 98. (b) Dois trabalhos da RT166 no dia (80 a receber e
        # 100 recebidos, "Não"): "saí 23h" fala em 2 trabalhos, não "Já existe R$ 180,00".
        self.clock.return_value = '2026-11-30'
        self.store.apply(self.store.proposal({'kind': 'start', 'date': '2026-11-30', 'start_time': '22:00', 'workplace_id': 'rt166'}))
        self.clock.return_value = '2026-12-01'
        self.store.apply(self.card('pending', '98', work='2026-12-01', date=DUE))
        reply = chat_rules.interpret('saí 2h', self.store.snapshot('2026-12-01'))['reply']
        self.assertIn('Já existe R$ 98,00 de RT166', reply)
        self.setUp()
        self.clock.return_value = WORK
        self.store.apply(self.card('pending', '80'))
        answer(self.store, self.card('payment', '100', date=WORK), same_job=False)
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '18:00', 'workplace_id': 'rt166'}))
        reply = chat_rules.interpret('saí 23h', self.store.snapshot(WORK))['reply']
        self.assertIn('Já existem 2 trabalhos de RT166', reply)
        self.assertNotIn('Já existe R$ 180,00', reply)

    def test_smaller_value_says_the_whole_job(self):
        # 80 + 40 (turno de 120); "Outro valor" 20 na diferença: o aviso diz que o trabalho fica com R$ 100,00 a receber.
        self.store.apply(self.card('pending', '80'))
        self.close_with_ticket()
        diff = next(r for r in self.pending() if r['amount_cents'] == 4000)
        result = self.receive(diff, '20')
        self.assertIn('o trabalho fica com R$ 100,00 a receber', result['message'])

    def test_chat_question_separates_scheduled_and_counts_jobs(self):
        # Central Fixa 10/12: R$ 100 a receber e R$ 250 programados (outro trabalho): a pergunta fala em 2 trabalhos e separa as situações.
        self.store.apply(self.card('pending', '100', source='Central Fixa'))
        answer(self.store, self.card('scheduled', '250', source='Central Fixa'), same_job=False)
        reply = chat_rules.interpret('recebi 150 da Central Fixa', self.store.snapshot(PAID))['reply']
        self.assertEqual(reply, 'Esse recebimento de R$ 150,00 é de um dos 2 trabalhos de 10/12 da Central Fixa (R$ 100,00 a receber e R$ 250,00 programados)?')

    def test_cancelled_ticket_text_with_the_base_above_the_shift(self):
        # Base de 115; turno 120 → 115 + 5; o dono cancela os 5 (desconto); cancelar a comanda (turno 110): a base baixa a 110, e o texto
        # cita o valor lançado antes (R$ 115,00), não o que ficou (antes: "o valor já lançado (R$ 110,00) é maior que o turno").
        self.store.apply(self.card('pending', '115'))
        shift = self.close_with_ticket()
        self.cancel(next(r for r in self.pending() if r['amount_cents'] == 500))
        _, message = self.cancel_ticket(shift)
        self.assertIn('o valor lançado antes (R$ 115,00) é maior que o turno', message)
        self.assertNotIn('(R$ 110,00) é maior', message)


class CommissionTargetTest(LineHelpers):
    def test_commission_goes_to_the_shift_difference_not_to_a_returned_value(self):
        # Base de 80 prevista para 10/01/2027; turno de 110 → diferença de 30 (mesma previsão), remarcada para 22/12. A base é recebida e o
        # Pix não cai: os 80 voltam com a previsão de janeiro. Comanda de 330: os +10 vão para a diferença de 22/12 (antes: para os 80 de
        # janeiro, o a receber mais novo).
        self.store.apply(self.card('pending', '80', date='2027-01-10'))
        base = self.store.snapshot()['ledger'][0]
        shift = self.start()
        self.close()
        diff = next(r for r in self.pending() if r['id'] != base['id'])
        self.store.command({'action': 'reschedule', 'id': diff['id'], 'revision': diff['revision'], 'date': '2026-12-22', 'request_key': 'remarcar'})
        self.receive(self.row(base['id']))
        self.cancel(self.row(base['id']))
        self.ticket(shift)
        self.assertEqual(sorted((r['amount_cents'], r['due_on']) for r in self.pending()), [(4000, '2026-12-22'), (8000, '2027-01-10')])


class OwnerAdjustmentTest(LineHelpers):
    def test_explicit_correction_of_a_rest_holds_both_ways(self):
        # Regra combinada com a homologação: a correção explícita do dono num a receber que não é a base vale nos dois sentidos. Turno de
        # 110; "Outro valor" 100 → 100 + 10; o restante corrigido para 20 deixa 100 + 20 = 120 (não volta a 110). Comanda de 330 (+10):
        # 130 = max(turno 120, recebido 100) + 10 de ajuste. O a receber corrigido de 30 para 15: 100 + 15 = 115.
        shift = self.start()
        self.close()
        row = self.pending()[0]
        self.receive(row, '100')
        rest = self.pending()[0]
        self.edit(rest, '20')
        self.assertEqual(self.totals(), (10000, 2000))
        self.ticket(shift)
        self.assertEqual(self.totals(), (10000, 3000))
        self.edit(self.pending()[0], '15')
        self.assertEqual(self.totals(), (10000, 1500))

    def test_a_raise_already_received_is_not_counted_twice(self):
        # Achado do teste de propriedade: o turno de 110 corrigido pelo dono para 140 (acréscimo de 30) e recebido inteiro fica em 140; a
        # comanda seguinte (+10) leva a 150 = 120 + 30, e não a 170 (o acréscimo contado também dentro do recebido).
        shift = self.start()
        self.close()
        row = self.pending()[0]
        self.edit(row, '140')
        self.receive(self.row(row['id']))
        self.assertEqual(self.totals(), (14000, 0))
        self.ticket(shift)
        self.assertEqual(self.totals(), (14000, 1000))


class Decision12Test(LineHelpers):
    def partial(self):
        # A+ 200 a receber (previsão 20/12); "Outro valor" 150 → 150 recebidos + 50 a receber.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        self.receive(self.pending()[0], '150')
        return next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')

    def test_cancelled_received_of_a_partial_comes_back_at_once(self):
        # Cancelar os 150 (o dinheiro não entrou) dá 200 a receber na hora, previstos para 20/12, com o aviso; o "Desfazer" volta 150 + 50.
        received = self.partial()
        key, result = self.cancel(received)
        self.assertEqual(self.totals(), (0, 20000))
        self.assertEqual({r['due_on'] for r in self.pending()}, {DUE})
        self.assertIn('R$ 150,00 voltam a receber deste trabalho, previstos para 20/12', result['message'])
        self.undo(key)
        self.assertEqual(self.totals(), (15000, 5000))

    def test_forecast_levels(self):
        # Nível 1: o restante foi remarcado para 30/12; os 150 voltam com a previsão do próprio cancelado (20/12), à parte.
        received = self.partial()
        rest = self.pending()[0]
        self.store.command({'action': 'reschedule', 'id': rest['id'], 'revision': rest['revision'], 'date': '2026-12-30', 'request_key': 'remarcar'})
        self.cancel(self.row(received['id']))
        self.assertEqual(sorted((r['amount_cents'], r['due_on']) for r in self.pending()), [(5000, '2026-12-30'), (15000, DUE)])
        # Nível 2: o recebido sem previsão (registro antigo): vale a de outro lançamento do trabalho (30/12).
        self.setUp()
        received = self.partial()
        rest = self.pending()[0]
        self.store.command({'action': 'reschedule', 'id': rest['id'], 'revision': rest['revision'], 'date': '2026-12-30', 'request_key': 'remarcar'})
        with self.store.connection() as db:
            db.execute('UPDATE ledger SET due_on=NULL WHERE id=?', (received['id'],))
        self.cancel(self.row(received['id']))
        self.assertEqual(sorted((r['amount_cents'], r['due_on']) for r in self.pending()), [(20000, '2026-12-30')])
        # Nível 3: nenhum lançamento do trabalho com previsão: hoje (12/12).
        self.setUp()
        received = self.partial()
        rest = self.pending()[0]
        with self.store.connection() as db:
            db.execute('UPDATE ledger SET due_on=NULL WHERE id IN (?,?)', (received['id'], rest['id']))
        self.cancel(self.row(received['id']))
        self.assertIn((15000, PAID), [(r['amount_cents'], r['due_on']) for r in self.pending()])
        self.assertEqual(self.totals(), (0, 20000))


if __name__ == '__main__':
    unittest.main()
