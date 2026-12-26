"""Bateria 4 do PR #47 (revisão de 2335728, 28 achados) e decisão 11 do dono (#58). Cada teste tem a soma e a data feitas à mão e
falha no código de antes (5b34fbb), salvo as guardas indicadas. RT166: 5h × R$ 22 = R$ 110; comanda de R$ 330 ÷ 33 = R$ 10. Dados fictícios."""
import json
import unittest
import uuid

import chat_rules
from same_job_answer import answer, question
from test_bateria3_pr47 import Helpers
from test_conta_do_trabalho import BOOK, DUE, PAID, WORK


class LineHelpers(Helpers):
    def base_and_difference(self, base='pending', due=None):
        # R$ 80 lançados antes (a receber ou recebidos) e turno RT166 10h–15h = R$ 110, "Sim": 80 + diferença de 30.
        self.store.apply(self.card(base, '80', date=BOOK if base == 'payment' else (due or DUE)))
        first = self.store.snapshot()['ledger'][0]
        shift = self.start()
        self.close()
        diff = next(r for r in self.store.snapshot()['ledger'] if r['id'] != first['id'])
        return shift, first, diff

    def edit(self, row, amount):
        key = self.key('corrigir')
        return key, self.store.command({'action': 'edit', 'id': row['id'], 'revision': self.row(row['id'])['revision'], 'amount': amount, 'request_key': key})

    def totals(self):
        return sum(a for s, a in self.active() if s == 'received'), sum(a for s, a in self.active() if s != 'received')


class ReceiveOnALineTest(LineHelpers):
    def test_recebi_pays_the_touched_line_and_a_second_tap_is_refused(self):
        # 80 + 30; "Recebi" na diferença: a diferença fica recebida (30) e a base continua a receber (80). Antes: a base pagava, a linha
        # tocada continuava aberta e um segundo toque gravava outros 30. O aviso não fala em "É o mesmo trabalho".
        shift, base, diff = self.base_and_difference()
        revision = self.row(diff['id'])['revision']
        result = self.receive(diff)
        self.assertEqual(self.row(diff['id'])['status'], 'received')
        self.assertEqual(self.active(), [('pending', 8000), ('received', 3000)])
        self.assertNotIn('É o mesmo trabalho', result.get('message') or '')
        with self.assertRaisesRegex(ValueError, 'Este pagamento já foi recebido|mudou'):
            self.store.command({'action': 'receive', 'id': diff['id'], 'revision': revision, 'date': PAID, 'request_key': self.key('de-novo')})
        self.assertEqual(self.totals(), (3000, 8000))
        self.assert_job(shift, 11000)

    def test_smaller_is_a_partial_of_the_line(self):
        # "Outro valor" R$ 20 na diferença de 30: a diferença fica com 20 recebidos e o restante de 10 nela (previsão e dia da diferença).
        shift, base, diff = self.base_and_difference()
        self.receive(diff, '20')
        rest = next(r for r in self.pending() if r['amount_cents'] == 1000)
        self.assertEqual((rest['due_on'], rest['work_on']), (self.row(diff['id'])['due_on'], WORK))
        self.assertEqual(self.totals(), (2000, 9000))
        self.assert_job(shift, 11000)

    def test_more_pays_the_line_then_the_rest_of_the_job(self):
        # "Outro valor" R$ 50 na diferença de 30: 30 quitam a diferença e 20 vão para a base (20 recebidos + 60 de restante): 50 + 60 = 110.
        shift, base, diff = self.base_and_difference()
        result = self.receive(diff, '50')
        self.assertEqual(self.row(diff['id'])['status'], 'received')
        self.assertEqual(self.totals(), (5000, 6000))
        self.assertIn('R$ 50,00 recebidos: R$ 30,00 quitam esta linha e R$ 20,00 vão para “Lançado antes”', result['message'])
        self.assert_job(shift, 11000)

    def test_chat_card_and_screen_give_the_same_result_and_text(self):
        # O cartão do chat ("receive" na diferença, editado para 50) faz o mesmo que a tela: 50 + 60, com o mesmo texto.
        _, _, diff = self.base_and_difference()
        screen = self.receive(diff, '50')['message']
        screen_rows = self.active()
        self.setUp()
        _, _, diff = self.base_and_difference()
        self.clock.return_value = PAID
        chat = self.store.apply(self.store.proposal({'kind': 'receive', 'entry_id': diff['id'], 'date': PAID, 'amounts': ['50']}))
        self.assertEqual(self.active(), screen_rows)
        self.assertEqual(chat, screen)

    def test_pix_cancelled_gives_the_same_total_by_both_paths(self):
        # "Recebi" de 30 na diferença e o Pix não cai: pela tela e pelo chat, cancelar volta os 30 a receber (decisão 10): 110.
        for path in ('tela', 'chat'):
            with self.subTest(path=path):
                self.setUp()
                shift, base, diff = self.base_and_difference()
                if path == 'tela':
                    self.receive(diff)
                else:
                    self.clock.return_value = PAID
                    self.store.apply(self.store.proposal({'kind': 'receive', 'entry_id': diff['id'], 'date': PAID}))
                _, result = self.cancel(self.row(diff['id']))
                self.assertEqual(self.totals(), (0, 11000))
                self.assertIn('R$ 30,00 voltam a receber deste trabalho', result['message'])


class Decision11Test(LineHelpers):
    def test_received_base_cancelled_comes_back(self):
        # Base de 80 recebida + 30 (turno de 110): cancelar os 80 dá 110 a receber (antes: 30).
        shift, base, diff = self.base_and_difference('payment')
        _, result = self.cancel(self.row(base['id']))
        self.assertEqual(self.totals(), (0, 11000))
        self.assertIn('R$ 80,00 voltam a receber', result['message'])
        self.assert_job(shift, 11000)

    def test_receipt_after_the_close_cancelled_comes_back(self):
        # 80 + 30; "Já recebi R$ 60" com "Sim" quita a base em parte (60 + 20 + 30). Cancelar os 60 dá 110 a receber (antes: 50), com o
        # aviso; o "Desfazer" volta 60 + 50.
        shift, base, diff = self.base_and_difference()
        self.pay('60')
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        key, result = self.cancel(received)
        self.assertEqual(self.totals(), (0, 11000))
        self.assertIn('R$ 60,00 voltam a receber deste trabalho', result['message'])
        self.undo(key)
        self.assertEqual(self.totals(), (6000, 5000))

    def test_shift_without_base_60_received_and_cancelled(self):
        # Turno de 110 com 60 recebidos ("Outro valor") e cancelados: volta a 110, e não 50.
        shift = self.start()
        self.close()
        self.receive(self.pending()[0], '60')
        self.cancel(next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received'))
        self.assertEqual(self.totals(), (0, 11000))


class LegacyFixedShiftDecision11Test(LineHelpers):
    def test_received_base_of_a_legacy_fixed_shift_comes_back(self):
        # Turno de valor fixo aberto por versão anterior (R$ 150 combinados), ligado com "Sim" a R$ 100 recebidos antes: o trabalho vale
        # 100. O dono cancela os 100 (o Pix não caiu): 100 voltam a receber (decisão 11; antes: nada voltava, o trabalho ficava em 0).
        from same_job_answer import legacy_fixed_shift
        self.store.apply(self.card('payment', '100', source='Central Fixa', date=BOOK))
        base = self.store.snapshot()['ledger'][0]
        legacy_fixed_shift(self.store, self.fixed, WORK, '10:00', 15000)
        self.clock.return_value = WORK
        self.close()
        self.assertEqual(self.active(), [('received', 10000)])
        _, result = self.cancel(self.row(base['id']))
        self.assertEqual(self.active(), [('pending', 10000)])
        self.assertIn('R$ 100,00 voltam a receber', result['message'])


class DatesTest(LineHelpers):
    def test_what_comes_back_keeps_the_cancelled_entry_forecast(self):
        # Turno de R$ 110 encerrado com previsão 05/01/2027; "Recebi" em 12/12 e cancelamento: 110 a receber previstos para 05/01 (antes:
        # 12/12, o dia do cancelamento), e o aviso diz a data.
        self.start()
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': '2027-01-05'})
        self.store.apply(card)
        row = self.pending()[0]
        self.receive(row)
        _, result = self.cancel(self.row(row['id']))
        self.assertEqual([(r['amount_cents'], r['due_on']) for r in self.pending()], [(11000, '2027-01-05')])
        self.assertIn('previstos para 05/01', result['message'])

    def test_difference_at_the_close_keeps_the_existing_forecast(self):
        # Base de 80 prevista para 30/12; o diálogo do encerramento vem com 10/12: a diferença de 30 fica prevista para 30/12, como a
        # pergunta e o aviso dizem (antes: 10/12, sem data na pergunta).
        self.store.apply(self.card('pending', '80', date='2026-12-30'))
        self.start()
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': WORK})
        asked = question(lambda: self.store.apply(card))
        self.assertIn('entra a receber, prevista para 30/12, como o lançamento existente', asked['candidates'][0]['effect'])
        message = answer(self.store, card, same_job=True)
        self.assertIn('prevista para 30/12, como o lançamento existente', message)
        self.assertEqual(sorted((r['amount_cents'], r['due_on']) for r in self.pending()), [(3000, '2026-12-30'), (8000, '2026-12-30')])


class LegacyShiftTest(LineHelpers):
    def legacy_shift(self, entry_id, total):
        """Encerramento como a 3.5.0 fazia: turno RT166 fechado e o lançamento ligado a ele com o total do turno, sem a conta gravada."""
        ident = uuid.uuid4().hex
        with self.store.connection() as db:
            db.execute("INSERT INTO shifts VALUES(?,?,?,'closed','rt166','RT166',2200,0,33,NULL)", (ident, WORK + 'T03:00:00-03:00', WORK + 'T08:00:00-03:00'))
            if total == 12500:  # 110 + (330 + 165) ÷ 33 = 125: as comandas do turno, gravadas como a 3.5.0 grava
                for value, at in ((33000, '05:00'), (16500, '06:00')):
                    db.execute('INSERT INTO tickets VALUES(?,?,?,NULL,?,?)', (uuid.uuid4().hex, ident, value, '[]', WORK + 'T' + at + ':00-03:00'))
            raw = db.execute('SELECT * FROM ledger WHERE id=?', (entry_id,)).fetchone()
            self.store._ledger_change(db, raw, {'amount_cents': total, 'shift_id': ident, 'status': 'pending'}, 'close:legado-' + ident)
        return ident

    def test_correction_before_the_real_close_is_not_a_discount(self):
        # R$ 90 lançados antes; o dono corrige para 100 ANTES do encerramento; a 3.5.0 encerra reaproveitando o lançamento com 110 (5h ×
        # 22). Comanda de R$ 330 depois: 110 + 10 = 120 (antes: 130, a correção contada como "outro acerto").
        self.store.apply(self.card('pending', '90'))
        row = self.store.snapshot()['ledger'][0]
        self.edit(row, '100')
        shift = self.legacy_shift(row['id'], 11000)
        _, message = self.ticket(shift, time='07:00')
        self.assertEqual(self.active(), [('pending', 12000)])
        self.assertIn('(+R$ 10,00)', message)
        self.assertNotIn('outro acerto', message)

    def short_receipt_350(self, total):
        # Turno da 3.5.0 com R$ `total` a receber; "Recebi outro valor" R$ 100 na 3.5.0: recebido com 100, sem restante.
        self.store.apply(self.card('pending', '1'))
        row = self.store.snapshot()['ledger'][0]
        shift = self.legacy_shift(row['id'], total)
        with self.store.connection() as db:
            raw = db.execute('SELECT * FROM ledger WHERE id=?', (row['id'],)).fetchone()
            self.store._ledger_change(db, raw, {'status': 'received', 'received_on': PAID, 'amount_cents': 10000}, 'outro-valor-350')
        return shift, row

    def test_short_receipt_of_the_350_is_not_recreated_by_a_ticket(self):
        # 125 com 100 recebidos (3.5.0, sem restante) + comanda de 330: 100 + 10 = 110, com "+R$ 10,00" (antes: R$ 35 a receber).
        shift, row = self.short_receipt_350(12500)
        _, message = self.ticket(shift, time='07:00')
        self.assertEqual(self.active(), [('pending', 1000), ('received', 10000)])
        self.assertIn('(+R$ 10,00)', message)

    def test_cancelling_that_receipt_gives_back_the_whole_shift(self):
        # Cancelar o recebido de 100 (o Pix não caiu): 125 a receber, pela decisão 11.
        shift, row = self.short_receipt_350(12500)
        self.cancel(self.row(row['id']))
        self.assertEqual(self.active(), [('pending', 12500)])

    def test_correcting_that_receipt_does_not_recreate_a_rest(self):
        # 110 com 100 recebidos (3.5.0); o dono corrige o recebido para 99: nada a receber (antes: R$ 11 num "Restante do turno").
        shift, row = self.short_receipt_350(11000)
        self.edit(self.row(row['id']), '99')
        self.assertEqual(self.active(), [('received', 9900)])


class OvernightTest(LineHelpers):
    def test_close_asks_about_a_payment_of_the_day_the_shift_ends(self):
        # Turno de 30/11 22h a 01/12 02h (4h × 22 + 10 = R$ 98). À 01h de 01/12 o cliente paga R$ 98 "pelo trabalho de 01/12". O
        # encerramento pergunta: "Sim" dá 98 (antes: 98 + 98 = 196, sem pergunta); "Não" dá 98 + 98.
        for same_job, rows in ((True, [('received', 9800)]), (False, [('pending', 9800), ('received', 9800)])):
            with self.subTest(same_job=same_job):
                self.setUp()
                self.clock.return_value = '2026-11-30'
                self.store.apply(self.store.proposal({'kind': 'start', 'date': '2026-11-30', 'start_time': '22:00', 'workplace_id': 'rt166'}))
                self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': '2026-11-30'}))
                self.clock.return_value = '2026-12-01'
                answer(self.store, self.card('payment', '98', work='2026-12-01', date='2026-12-01'), same_job=False)
                card = self.store.proposal({'kind': 'close', 'date': '2026-12-01', 'end_time': '02:00', 'payment_date': DUE})
                question(lambda: self.store.apply(card))
                answer(self.store, card, same_job=same_job)
                self.assertEqual(self.active(), rows)

    def test_chat_shows_the_whole_job_on_the_next_day(self):
        # R$ 80 a receber de 24/12; turno 24/12 22h a 25/12 01h20 com comanda: 3h20 × 22 = 73,33 + 10 = 83,33 → 80 + 3,33. "recebi 90 da
        # RT166 pelo trabalho de 25/12": o aviso cita R$ 83,33, o trabalho inteiro (antes: R$ 3,33).
        self.clock.return_value = '2026-12-24'
        self.store.apply(self.card('pending', '80', work='2026-12-24'))
        self.store.apply(self.store.proposal({'kind': 'start', 'date': '2026-12-24', 'start_time': '22:00', 'workplace_id': 'rt166'}))
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': '2026-12-24'}))
        self.clock.return_value = '2026-12-25'
        answer(self.store, self.store.proposal({'kind': 'close', 'date': '2026-12-25', 'end_time': '01:20', 'payment_date': DUE}), same_job=True)
        self.assertEqual(sorted(a for _, a in self.active()), [333, 8000])
        reply = chat_rules.interpret('recebi 90 da RT166 pelo trabalho de 25/12', self.store.snapshot('2026-12-25'))['reply']
        self.assertIn('Já existe R$ 83,33 de RT166', reply)


class UndoAfterAnotherChangeTest(LineHelpers):
    def test_undo_of_the_base_cancellation_after_a_receipt_is_refused(self):
        # A cancela a base (fica 30); B recebe "Outro valor" 50 na diferença; o "Desfazer" de A, dentro dos 10 s, é recusado (antes: 80 a
        # receber + 50 recebidos = 130 num turno de 110). Fica 50 recebidos.
        shift, base, diff = self.base_and_difference()
        key, _ = self.cancel(self.row(base['id']))
        self.receive(diff, '50')
        with self.assertRaisesRegex(ValueError, 'Este trabalho mudou depois desta ação'):
            self.undo(key)
        self.assertEqual(self.totals(), (5000, 0))

    def test_undo_of_a_receipt_after_a_late_ticket_is_refused(self):
        # Turno de 110; A: "Outro valor" 125; B: comanda de 330 (turno de 120, coberto); "Desfazer" de A recusado (antes: 110 a receber
        # num turno de 120, sem a comissão). Fica 125 recebidos.
        shift = self.start()
        self.close()
        row = self.pending()[0]
        result = self.receive(row, '125', key='maior')
        self.ticket(shift)
        with self.assertRaisesRegex(ValueError, 'Este trabalho mudou depois desta ação'):
            self.store.command({'action': 'undo', 'event_id': result['event_id'], 'request_key': 'desfazer-maior'})
        self.assertEqual(self.totals(), (12500, 0))


class TwoTabsTest(LineHelpers):
    def test_second_tab_is_told_which_answer_counted(self):
        # Bar Hora com R$ 200 a receber de 10/12; o cartão "recebi 150" é respondido "Não" na aba A (trabalho novo: 200 + 150) e "Sim" na
        # aba B: B fica sabendo que valeu "é outro trabalho" e o que foi gravado.
        self.store.apply(self.card('pending', '200', source='Bar Hora'))
        self.clock.return_value = PAID
        card = self.card('payment', '150', source='Bar Hora', date=PAID)
        asked = question(lambda: self.store.apply(card))
        self.store.apply(card, same_job=False, same_job_entry=None, same_job_token=asked['token'])
        late = self.store.apply(card, same_job=True, same_job_entry=asked['entry_id'], same_job_token=asked['token'])
        self.assertIn('já foi respondida em outra aba ou aparelho (“é outro trabalho”), e é essa resposta que vale', late)
        self.assertIn('R$ 150,00 da Bar Hora: recebido registrado.', late)
        self.assertEqual(self.active(), [('pending', 20000), ('received', 15000)])


class ChatTextsTest(LineHelpers):
    def test_shift_close_text_with_an_entry_of_the_same_job(self):
        # RT166 com R$ 80 a receber de hoje e o turno aberto: "saí 23h" diz que só a diferença entra (antes: "deixar o total a receber").
        self.clock.return_value = WORK
        self.store.apply(self.card('pending', '80'))
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '18:00', 'workplace_id': 'rt166'}))
        reply = chat_rules.interpret('saí 23h', self.store.snapshot(WORK))['reply']
        self.assertIn('Já existe R$ 80,00 de RT166 (R$ 80,00 a receber) para 10/12', reply)
        self.assertIn('com “Sim”, só a diferença entra a receber', reply)
        self.assertNotIn('deixar o total a receber', reply)

    def test_one_job_with_two_entries_is_one_job(self):
        # Base 80 + diferença 30 do mesmo trabalho: o aviso do chat fala de um trabalho, R$ 110,00 (antes: "2 lançamentos").
        self.base_and_difference()
        reply = chat_rules.interpret('recebi 150 da RT166 pelo trabalho de 10/12', self.store.snapshot(PAID))['reply']
        self.assertIn('Já existe R$ 110,00 de RT166', reply)
        self.assertNotIn('lançamentos', reply)

    def test_chat_does_not_offer_to_cancel_the_agenda_entry_with_an_open_shift(self):
        known = {j['id'] for j in self.store.snapshot()['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar', 'state': 'confirmed', 'workplace_id': self.hourly, 'date': WORK,
                            'amount': '90', 'payment_date': DUE})
        job = next(j for j in self.store.snapshot()['schedule'] if j['id'] not in known)
        self.start(self.hourly, agenda=job['id'])
        result = chat_rules.interpret('cancela o lançamento de 90 da Bar Hora', self.store.snapshot(WORK))
        self.assertIsNone(result['proposal'])
        self.assertIn('O turno deste trabalho está aberto', result['reply'])


class TicketTextsTest(LineHelpers):
    def test_cancelled_ticket_says_why_the_rest_stays(self):
        # Base de 115 a receber; turno 110 + comanda 10 = 120 → 115 + 5. Cancelar a comanda (110): o a receber vai a 115 (−5) e os outros
        # R$ 5 ficam porque o lançado (115) é maior que o turno (antes: "o resto da comissão já está coberto").
        self.store.apply(self.card('pending', '115'))
        shift = self.close_with_ticket()
        self.assertEqual(self.totals(), (0, 12000))
        _, message = self.cancel_ticket(shift)
        self.assertIn('os outros R$ 5,00 ficam, porque o valor lançado antes (R$ 115,00) é maior que o turno', message)
        self.assertEqual(self.totals(), (0, 11500))

    def test_several_tickets_at_once(self):
        # Duas comandas de R$ 330 de uma vez: "2 comandas registradas … comissão destas comandas: +R$ 20,00".
        shift = self.start()
        self.close()
        card = self.store.proposal({'kind': 'tickets', 'shift_id': shift, 'amounts': ['330', '330'], 'ticket_times': ['14:00', '14:10']})
        message = self.store.apply(card)
        self.assertIn('2 comandas registradas no turno encerrado', message)
        self.assertIn('comissão destas comandas: +R$ 20,00', message)


class CorrectionsTest(LineHelpers):
    def test_correcting_a_partial_without_shift_moves_its_rest(self):
        # A+ 200 → 150 recebidos + 50; o recebido corrigido para 170: 170 + 30 = 200, com o aviso; o "Desfazer" volta 150 + 50.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        self.receive(self.pending()[0], '150')
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        key, result = self.edit(received, '170')
        self.assertEqual(self.totals(), (17000, 3000))
        self.assertIn('O restante deste trabalho acompanha a correção: passa a R$ 30,00 a receber (−R$ 20,00)', result['message'])
        self.undo(key)
        self.assertEqual(self.totals(), (15000, 5000))

    def test_base_to_receive_corrected_on_rt166(self):
        # Guarda (já resolvido em 5b34fbb, BaseCorrectionTest): RT166 80 + 30; base corrigida para 100 dá 100 + 10; para 70, 70 + 40.
        for amount, expected in (('100', [('pending', 1000), ('pending', 10000)]), ('70', [('pending', 4000), ('pending', 7000)])):
            with self.subTest(amount=amount):
                self.setUp()
                shift, base, diff = self.base_and_difference()
                self.edit(self.row(base['id']), amount)
                self.assertEqual(self.active(), expected)
                self.assert_job(shift, sum(a for _, a in expected))


if __name__ == '__main__':
    unittest.main()
