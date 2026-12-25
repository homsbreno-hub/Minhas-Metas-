"""Bateria 2 do PR #47: as decisões do dono (issue #58) combinadas, com a conta única do trabalho.

Um trabalho pode ter vários lançamentos (o lançado antes, o restante de um parcial, a diferença do turno, o que falta das comandas). A
conta é uma só: a soma dos lançamentos ativos = max(valor do turno, o que a base valia, o que já foi recebido) − o que o dono cancelou
a receber. Depois de cada passo, os testes conferem essa soma, feita à mão, e que ela não passa do turno (a não ser pelo que já entrou
ou pelo que a base já valia). Nada cancelado pelo dono volta. Dados fictícios.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from domain import SameJobQuestion, Store
from same_job_answer import answer, command, question

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 500000})
BOOK, WORK, PAID, DUE = '2026-12-05', '2026-12-10', '2026-12-12', '2026-12-20'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        clock = patch('domain.today', return_value=BOOK)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.hourly = self.store.add_workplace({'name': 'Bar Hora', 'mode': 'hourly', 'amount': '30'})
        self.fixed = self.store.add_workplace({'name': 'Central Fixa', 'mode': 'fixed', 'amount': '200'})
        self.keys = 0

    def key(self, name='k'):
        self.keys += 1
        return f'{name}-{self.keys}'

    def card(self, kind, amount, source='RT166', work=WORK, date=None, **extra):
        return self.store.proposal({'kind': kind, 'source': source, 'amounts': [amount], 'date': date or (WORK if kind == 'payment' else DUE),
                                    'work_date': work, 'label': 'Lançado antes', 'income_category': 'freelance', **extra})

    def start(self, place='rt166', time='10:00', agenda=None):
        self.clock.return_value = WORK
        payload = {'kind': 'start', 'date': WORK, 'start_time': time, 'workplace_id': place, **({'agenda_id': agenda} if agenda else {})}
        self.store.apply(self.store.proposal(payload))
        return self.store.snapshot()['active_shift']['id']

    def close(self, same_job=True, end='15:00', entry=None):
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': end, 'payment_date': DUE})
        return card, answer(self.store, card, same_job=same_job, same_job_entry=entry)

    def ticket(self, shift, amount='330', time='14:00'):
        card = self.store.proposal({'kind': 'tickets', 'shift_id': shift, 'amounts': [amount], 'ticket_times': [time]})
        return card, self.store.apply(card)

    def cancel_ticket(self, shift, amount=33000):
        with self.store.connection() as db:
            ticket = db.execute('SELECT id FROM tickets WHERE shift_id=? AND total_cents=? AND id NOT IN (SELECT ticket_id FROM ticket_cancellations) '
                                'ORDER BY created_at DESC LIMIT 1', (shift, amount)).fetchone()['id']
        card = self.store.proposal({'kind': 'ticket_delete', 'ticket_id': ticket})
        return card, self.store.apply(card)

    def pay(self, amount, source='RT166', work=WORK, entry=None, same_job=True):
        self.clock.return_value = PAID
        card = self.card('payment', amount, source=source, work=work, date=PAID)
        return card, answer(self.store, card, same_job=same_job, same_job_entry=entry)

    def active(self):
        return sorted((r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger'] if r['status'] != 'cancelled')

    def job(self, shift):
        """Soma dos lançamentos ativos do trabalho do turno, o valor do turno e a conta (base e recebido)."""
        with self.store.connection() as db:
            row = db.execute('SELECT * FROM shifts WHERE id=?', (shift,)).fetchone()
            total = self.store.shift_summary(db, row)['total_cents']
            account = self.store._account(db, shift, total)
        return sum(r['amount_cents'] for r in account['active']), total, account

    def assert_job(self, shift, expected):
        """Invariante: a soma bate com a conta feita à mão e nunca passa do turno, a não ser pelo que já entrou ou a base já valia."""
        total_active, total, account = self.job(shift)
        self.assertEqual(total_active, expected)
        self.assertLessEqual(total_active, max(total, account['base_value'], account['received']))

    def undo(self, proposal_or_key):
        with self.store.connection() as db:
            event = db.execute('SELECT id FROM action_events WHERE request_key=? AND undone=0', (proposal_or_key,)).fetchone()['id']
        self.store.command({'action': 'undo', 'event_id': event, 'request_key': self.key('desfazer')})


class PartialThenShiftTest(Base):
    def test_payment_before_partially_received_then_shift(self):
        # S3 (RT166): R$ 80 a receber lançados antes; turno 10h–15h = 5h × R$ 22 = R$ 110 → 80 + 30. "Já recebi R$ 60" do trabalho
        # (pergunta com o trabalho inteiro, R$ 110 a receber): 60 recebidos + 50 a receber = 110. Comanda tardia de R$ 330 (÷ 33 = R$ 10):
        # turno R$ 120 → 60 + 60 = 120. Cancelar a comanda volta a 110; desfazer cada passo volta o anterior.
        self.store.apply(self.card('pending', '80'))
        shift = self.start()
        self.close()
        self.assert_job(shift, 11000)
        pay, message = self.pay('60')
        self.assertIn('recebimento parcial', message)
        self.assertEqual(self.active(), [('pending', 2000), ('pending', 3000), ('received', 6000)])
        self.assert_job(shift, 11000)
        added, _ = self.ticket(shift)
        self.assert_job(shift, 12000)
        self.assertEqual(self.active(), [('pending', 3000), ('pending', 3000), ('received', 6000)])
        self.undo(added)
        self.assert_job(shift, 11000)
        self.ticket(shift)
        cancelled, _ = self.cancel_ticket(shift)
        self.assert_job(shift, 11000)
        self.undo(cancelled)
        self.assert_job(shift, 12000)

    def test_hourly_bar_partial_before_the_shift(self):
        # S4 (Bar Hora, R$ 30/h): R$ 80 a receber; "Já recebi R$ 60" → 60 + 20. Turno 5h = R$ 150, "Sim" no trabalho (uma pergunta só,
        # com os R$ 80): 60 recebidos + 90 a receber = R$ 150, nunca 170.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        self.clock.return_value = WORK
        card = self.card('payment', '60', source='Bar Hora', date=WORK)
        answer(self.store, card, same_job=True)  # recebido no dia, antes do turno
        shift = self.start(self.hourly)
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE})
        asked = question(lambda: self.store.apply(card))
        self.assertEqual([(c['amount_cents'], c['situation']) for c in asked['candidates']], [(8000, 'R$ 60,00 recebidos e R$ 20,00 a receber')])
        self.assertEqual(asked['candidates'][0]['effect'], 'Sim: os R$ 80,00 ficam como estão (R$ 60,00 recebidos e R$ 20,00 a receber) e a diferença de R$ 70,00 '
                                                          'do turno (R$ 150,00 no total) entra a receber.')
        answer(self.store, card, same_job=True)
        self.assert_job(shift, 15000)
        self.assertEqual(self.active(), [('pending', 9000), ('received', 6000)])

    def test_agenda_partial_payment_then_shift_from_the_agenda_or_the_button(self):
        # S6 (Bar Hora): agenda de R$ 200 programados; R$ 150 adiantados com "Sim" → 150 + 50. Turno de 6h40 = R$ 200: nada a mais
        # (150 + 50 = 200), pela agenda (sem pergunta) e pelo botão geral ("Sim" no trabalho).
        for through in ('agenda', 'botão'):
            with self.subTest(caminho=through):
                self.setUp()
                known = {j['id'] for j in self.store.snapshot()['schedule']}
                self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': self.key('agendar'), 'state': 'confirmed', 'workplace_id': self.hourly,
                                    'date': WORK, 'amount': '200', 'payment_date': DUE})
                job = next(j['id'] for j in self.store.snapshot()['schedule'] if j['id'] not in known)
                self.clock.return_value = '2026-12-08'
                card = self.card('payment', '150', source='Bar Hora', date='2026-12-08')
                answer(self.store, card, same_job=True)
                self.assertEqual(self.active(), [('pending', 5000), ('received', 15000)])
                shift = self.start(self.hourly, '08:20', job if through == 'agenda' else None)
                if through == 'agenda':
                    self.store.apply(self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE}))
                else:
                    self.close()
                self.assert_job(shift, 20000)
                self.assertEqual(self.active(), [('pending', 5000), ('received', 15000)])


class ShiftThenPartialThenTicketTest(Base):
    def test_shift_partially_received_then_late_ticket_and_cancel(self):
        # S2/S8 e S13 (RT166, sem lançamento antes): turno R$ 110; "Já recebi R$ 100" → 100 + 10. Comanda tardia (+R$ 10) → 100 + 20 = 120,
        # no mesmo a receber (nenhum outro). Cancelar a comanda → 100 + 10 = 110.
        shift = self.start()
        self.close()
        self.assert_job(shift, 11000)
        self.pay('100')
        self.assertEqual(self.active(), [('pending', 1000), ('received', 10000)])
        rest = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')
        self.assertEqual((rest['work_on'], rest['label']), (WORK, 'Restante de Turno de 10/12 — 5h00'))  # o restante tem o dia do trabalho
        added, _ = self.ticket(shift)
        self.assert_job(shift, 12000)
        self.assertEqual(self.active(), [('pending', 2000), ('received', 10000)])
        cancelled, _ = self.cancel_ticket(shift)
        self.assert_job(shift, 11000)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 10000)])
        # O restante aparece na pergunta do dia, junto com o trabalho; "Já recebi R$ 10" quita o restante: 110 recebidos.
        self.pay('10')
        self.assertEqual(self.active(), [('received', 1000), ('received', 10000)])
        self.assert_job(shift, 11000)

    def test_ticket_in_the_closing_then_partial_then_cancel_the_ticket(self):
        # S13: turno com comanda no fechamento (110 + 10 = R$ 120); "Já recebi R$ 100" → 100 + 20; cancelar a comanda → 100 + 10 = 110.
        shift = self.start()
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': WORK}))
        self.close()
        self.pay('100')
        self.assert_job(shift, 12000)
        self.cancel_ticket(shift)
        self.assert_job(shift, 11000)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 10000)])


class CancelledByTheOwnerTest(Base):
    def test_cancelled_difference_never_comes_back(self):
        # R$ 80 pagos antes; turno R$ 110 → diferença de R$ 30. O dono cancela a diferença (o cliente pagou R$ 80 de propósito). Comanda de
        # R$ 330 (+R$ 10): só R$ 10 a receber, com o nome do que é; os R$ 30 cancelados não voltam. 80 + 10 = 90.
        self.store.apply(self.card('payment', '80', date=BOOK))
        shift = self.start()
        self.close()
        diff = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')
        self.store.command({'action': 'cancel', 'id': diff['id'], 'revision': diff['revision'], 'request_key': self.key('cancelar')})
        self.assert_job(shift, 8000)
        _, message = self.ticket(shift)
        self.assertIn('o a receber deste trabalho passa a R$ 10,00 (+R$ 10,00)', message)
        self.assertNotIn('comissão', message)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 8000)])
        self.assertEqual([r['label'] for r in self.store.snapshot()['ledger'] if r['status'] == 'pending'], ['Restante do turno de 10/12'])
        self.assert_job(shift, 9000)

    def test_cancelled_rest_of_a_partial_never_comes_back(self):
        # Turno R$ 110; "Já recebi R$ 100" → 100 + 10; o dono cancela os R$ 10. Comanda (+R$ 10): R$ 10 a receber, não 20. 100 + 10 = 110.
        shift = self.start()
        self.close()
        self.pay('100')
        rest = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')
        self.store.command({'action': 'cancel', 'id': rest['id'], 'revision': rest['revision'], 'request_key': self.key('cancelar')})
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 10000)])
        self.assert_job(shift, 11000)


class GreaterReceiptOnTheJobTest(Base):
    def test_greater_payment_on_a_shift_job_then_ticket(self):
        # R$ 80 a receber antes; turno R$ 110 → 80 + 30. "Já recebi R$ 130" (mais que os R$ 110 a receber): vale o que entrou, 130
        # recebidos e nada a receber. Comanda (+R$ 10, turno R$ 120): nada muda, porque já entraram R$ 130.
        self.store.apply(self.card('pending', '80'))
        shift = self.start()
        self.close()
        self.pay('130')
        self.assertEqual(self.active(), [('received', 5000), ('received', 8000)])
        self.assert_job(shift, 13000)
        self.ticket(shift)
        self.assert_job(shift, 13000)

    def test_payment_of_part_of_the_job_keeps_the_sum_of_the_shift(self):
        # R$ 80 a receber antes; turno R$ 110 → 80 + 30. "Já recebi R$ 100": 80 + 20 recebidos e R$ 10 a receber = 110. Comanda: 120.
        self.store.apply(self.card('pending', '80'))
        shift = self.start()
        self.close()
        self.pay('100')
        self.assert_job(shift, 11000)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 2000), ('received', 8000)])
        self.ticket(shift)
        self.assert_job(shift, 12000)


class RegisterEarningsAndHoursFormTest(Base):
    def book(self, place):
        known = {j['id'] for j in self.store.snapshot()['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': self.key('agendar'), 'state': 'confirmed', 'workplace_id': place, 'date': WORK})
        return next(j['id'] for j in self.store.snapshot()['schedule'] if j['id'] not in known)

    def test_register_earnings_by_hour_over_a_smaller_value(self):
        # Bar Hora: R$ 80 a receber; "Registrar ganhos" 11h–15h = 4h × R$ 30 = R$ 120. "Sim": 80 + 40 = 120 (decisão 5); "Não": 80 + 120.
        for same_job, rows in ((True, [('pending', 4000), ('pending', 8000)]), (False, [('pending', 8000), ('pending', 12000)])):
            with self.subTest(same_job=same_job):
                self.setUp()
                self.store.apply(self.card('pending', '80', source='Bar Hora'))
                job = self.book(self.hourly)
                self.clock.return_value = PAID
                current = next(j for j in self.store.snapshot()['schedule'] if j['id'] == job)
                result = command(self.store, {'entity': 'agenda', 'action': 'complete', 'id': job, 'revision': current['revision'], 'start_time': '11:00',
                                              'end_time': '15:00', 'date': DUE, 'request_key': 'ganhos', 'same_job': same_job})
                self.assertEqual(self.active(), rows)
                if same_job:
                    self.assertEqual(result['message'], 'É o mesmo trabalho: R$ 80,00 da Bar Hora ficou como estava e a diferença das horas, R$ 40,00, entrou a receber, '
                                                        'ligada ao mesmo trabalho.')
                    self.store.command({'action': 'undo', 'event_id': result['event_id'], 'request_key': 'desfazer'})
                    self.assertEqual(self.active(), [('pending', 8000)])

    def test_register_earnings_rt166_with_commission(self):
        # RT166: R$ 80 recebidos adiantados; "Registrar ganhos" 10h–15h com R$ 330 em comandas = 110 + 10 = R$ 120 → 80 + 40.
        self.store.apply(self.card('payment', '80', date=BOOK))
        job = self.book('rt166')
        self.clock.return_value = PAID
        current = next(j for j in self.store.snapshot()['schedule'] if j['id'] == job)
        command(self.store, {'entity': 'agenda', 'action': 'complete', 'id': job, 'revision': current['revision'], 'start_time': '10:00', 'end_time': '15:00',
                             'closed_total': '330', 'date': DUE, 'request_key': 'ganhos-rt', 'same_job': True})
        self.assertEqual(self.active(), [('pending', 4000), ('received', 8000)])

    def test_hours_form_over_a_smaller_value(self):
        # Bar Hora: R$ 80 a receber; "Registrar freelance" a receber com 5h = R$ 150. "Sim": 80 + 70 = 150, e o "Desfazer" volta a 80.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '5', 'amounts': ['150'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        asked = question(lambda: self.store.apply(card))
        self.assertIn('a diferença das horas, R$ 70,00, entra a receber', asked['candidates'][0]['effect'])
        answer(self.store, card, same_job=True)
        self.assertEqual(self.active(), [('pending', 7000), ('pending', 8000)])
        self.undo(card)
        self.assertEqual(self.active(), [('pending', 8000)])


class TextsTest(Base):
    def test_scheduled_with_a_difference_says_it_becomes_to_receive(self):
        # R$ 50 programados; turno 5h × R$ 30 = R$ 150. A pergunta e o aviso dizem que o programado passa a a receber.
        self.store.apply(self.card('scheduled', '50', source='Bar Hora'))
        self.start(self.hourly)
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE})
        asked = question(lambda: self.store.apply(card))
        self.assertEqual(asked['candidates'][0]['effect'], 'Sim: os R$ 50,00 passam de programado para a receber, com a mesma previsão e a diferença de R$ 100,00 '
                                                          'do turno (R$ 150,00 no total) entra a receber.')
        message = answer(self.store, card, same_job=True)
        self.assertIn('Os R$ 50,00 já lançados são do mesmo trabalho e passaram de programado para a receber; a diferença de R$ 100,00 entra a receber', message)

    def test_editing_the_day_warns_that_the_own_scheduled_is_cancelled(self):
        self.store.apply(self.card('scheduled', '250', source='Central Fixa', work='2026-12-22'))
        known = {j['id'] for j in self.store.snapshot()['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agenda-25', 'state': 'confirmed', 'workplace_id': self.fixed, 'date': '2026-12-25',
                            'amount': '250', 'payment_date': '2026-12-30'})
        job = next(j for j in self.store.snapshot()['schedule'] if j['id'] not in known)
        move = {'entity': 'agenda', 'action': 'edit', 'id': job['id'], 'revision': job['revision'], 'date': '2026-12-22', 'request_key': 'mover'}
        asked = question(lambda: self.store.command(move))
        self.assertIn('O programado deste trabalho (R$ 250,00, previsto para 30/12) é cancelado, para não contar duas vezes.', asked['candidates'][0]['effect'])
        result = command(self.store, {**move, 'same_job': True})
        self.assertIn('O programado deste trabalho (R$ 250,00) foi cancelado, para não contar duas vezes', result['message'])


class ReceiveAnotherValueTest(Base):
    def test_waiting_list_receives_a_smaller_value_as_partial(self):
        # Decisão 7: "Recebi outro valor" em "Esperando você": R$ 200 previstos e R$ 150 → 150 + 50; o "Desfazer" volta a 200. Maior: vale o que entrou.
        self.store.apply(self.card('pending', '200', source='Central Fixa'))
        row = self.store.snapshot()['ledger'][0]
        result = self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'amount': '150', 'date': BOOK, 'request_key': 'outro'})
        self.assertIn('R$ 50,00 continuam a receber, ligados ao mesmo trabalho', result['message'])
        self.assertEqual(self.active(), [('pending', 5000), ('received', 15000)])
        self.store.command({'action': 'undo', 'event_id': result['event_id'], 'request_key': 'desfazer'})
        self.assertEqual(self.active(), [('pending', 20000)])
        row = self.store.snapshot()['ledger'][0] if self.store.snapshot()['ledger'][0]['status'] == 'pending' else next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')
        self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'amount': '250', 'date': BOOK, 'request_key': 'maior'})
        self.assertEqual(self.active(), [('received', 25000)])



class ChatReceiptWithoutDayTest(Base):
    def test_the_owners_own_message_asks_which_job(self):
        # "recebi 150 da A+" (a mensagem real do dono): com um único trabalho em aberto da A+ (R$ 200 a receber de 09/12), o chat pergunta
        # se é desse trabalho. "Sim" leva o dia ao cartão, e a confirmação faz o parcial: 150 + 50 = 200. "Não" segue como outro recebimento.
        import chat_rules
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia', work='2026-12-09'))
        state = self.store.snapshot()
        asked = chat_rules.interpret('recebi 150 da A+ Gastronomia', state)
        self.assertEqual((asked['proposal'], [o['label'] for o in asked['options']]), (None, ['Sim, desse trabalho', 'Não, é outro']))
        self.assertEqual(asked['reply'], 'Esse recebimento de R$ 150,00 é do trabalho de 09/12 (R$ 200,00 a receber de A+ Gastronomia)?')
        other = chat_rules.interpret('não', state, asked['draft'])
        self.assertNotIn('work_date', other['proposal'])
        yes = chat_rules.interpret('sim', state, asked['draft'])
        self.assertEqual((yes['proposal']['kind'], yes['proposal']['work_date']), ('payment', '2026-12-09'))
        answer(self.store, self.store.proposal(yes['proposal']), same_job=True)
        self.assertEqual(self.active(), [('pending', 5000), ('received', 15000)])



class CodeReviewOfTheAccountTest(Base):
    """Achados do code-review high da conta do trabalho (no worktree do PR #47), cada um com a soma feita à mão."""

    def cancel(self, row):
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': self.key('cancelar')})

    def pending_row(self):
        return next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')

    def test_cancelling_a_ticket_after_a_partial_before_the_shift_lowers_what_is_owed(self):
        # R$ 80 a receber, R$ 60 recebidos no dia (60 + 20); turno RT166 de R$ 110 → restante 50; comanda +10 → 60 (120); cancelar a
        # comanda → 50 (110). O valor da base (R$ 80) fica gravado no encerramento: a conta não usa o que ela mesma mudou.
        self.store.apply(self.card('pending', '80'))
        self.clock.return_value = WORK
        answer(self.store, self.card('payment', '60', date=WORK), same_job=True)
        shift = self.start()
        self.close()
        self.assert_job(shift, 11000)
        self.ticket(shift)
        self.assert_job(shift, 12000)
        self.cancel_ticket(shift)
        self.assert_job(shift, 11000)
        self.assertEqual(self.active(), [('pending', 5000), ('received', 6000)])

    def test_a_note_on_a_cancelled_entry_does_not_change_the_job(self):
        # R$ 80 recebidos antes; turno R$ 110 → diferença 30, cancelada pelo dono; nota na diferença cancelada; comanda +10 → R$ 10 a
        # receber (80 + 10 = 90). A nota não muda a conta.
        self.store.apply(self.card('payment', '80', date=BOOK))
        shift = self.start()
        self.close()
        diff = self.pending_row()
        self.cancel(diff)
        cancelled = next(r for r in self.store.snapshot()['ledger'] if r['id'] == diff['id'])
        self.store.command({'action': 'notes', 'id': cancelled['id'], 'revision': cancelled['revision'], 'notes': 'Cliente pagou só 80', 'request_key': self.key('nota')})
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 8000)])

    def test_legacy_fixed_shift_keeps_the_agreed_value_after_a_receipt(self):
        # R$ 100 a receber; turno de valor fixo de R$ 150 aberto numa versão anterior, encerrado com "Sim" (fica com R$ 100). Receber os
        # R$ 100 não cria "Restante do turno".
        from same_job_answer import legacy_fixed_shift
        self.store.apply(self.card('pending', '100', source='Central Fixa'))
        legacy_fixed_shift(self.store, self.fixed, WORK, '10:00', 15000)
        self.clock.return_value = WORK
        self.close()
        row = self.pending_row()
        self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'date': WORK, 'request_key': self.key('receber')})
        self.assertEqual(self.active(), [('received', 10000)])

    def test_hours_form_on_a_job_of_a_closed_shift_adds_nothing_by_the_side(self):
        # Bar Hora: R$ 80 a receber; turno 4h = R$ 120 → 80 + 40. Formulário com 5h e "Sim": o turno já registrou as horas; nada a mais.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        self.start(self.hourly, '11:00')
        self.close()
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '5', 'amounts': ['150'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        message = answer(self.store, card, same_job=True)
        self.assertNotIn('diferença das horas', message)
        self.assertEqual(self.active(), [('pending', 4000), ('pending', 8000)])

    def test_the_shift_stays_linked_to_an_active_entry_when_the_difference_goes_away(self):
        # R$ 110 recebidos antes; turno 110 + comanda de R$ 660 (÷ 33 = R$ 20) = R$ 130 → diferença 20 (ligada ao turno). Cancelar a comanda
        # (turno R$ 110): a diferença sai, e o turno passa para o recebido, que continua com "Comandas".
        self.store.apply(self.card('payment', '110', date=BOOK))
        shift = self.start()
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['660'], 'date': WORK}))
        self.close()
        self.assertEqual(self.active(), [('pending', 2000), ('received', 11000)])
        self.cancel_ticket(shift, 66000)
        state = self.store.snapshot()
        self.assertEqual(self.active(), [('received', 11000)])
        self.assertEqual([r['status'] for r in state['ledger'] if r['shift_id'] == shift], ['received'])

    def test_the_owners_edit_of_what_is_owed_is_kept(self):
        # R$ 80 recebidos antes; turno com comanda de R$ 330 = R$ 120 → diferença 40. O dono edita a diferença para R$ 30 (desconto).
        # Comanda +10: diferença 40 (30 + 10), não 50.
        self.store.apply(self.card('payment', '80', date=BOOK))
        shift = self.start()
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': WORK}))
        self.close()
        diff = self.pending_row()
        self.store.command({'action': 'edit', 'id': diff['id'], 'revision': diff['revision'], 'amount': '30', 'request_key': self.key('editar')})
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 4000), ('received', 8000)])

    def test_a_late_ticket_still_counts_when_the_shift_entry_was_cancelled_as_not_received(self):
        # Turno R$ 110 ("Não"/sem lançamento) recebido; comanda +10 → R$ 10 a receber. O dono cancela o recebido (não entrou). Outra comanda
        # (turno R$ 130): a conta continua (nada é recusado) e o que falta é o turno inteiro, R$ 130.
        shift = self.start()
        self.close()
        row = self.pending_row()
        self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'date': WORK, 'request_key': self.key('receber')})
        self.ticket(shift)
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        self.cancel(received)
        self.ticket(shift, time='14:30')
        self.assertEqual(self.active(), [('pending', 13000)])


if __name__ == '__main__':
    unittest.main()
