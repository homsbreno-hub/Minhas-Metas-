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
                                                          'do turno (R$ 150,00 no total) entra a receber, prevista para 20/12, como o lançamento existente.')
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
        self.assertIn('comissão desta comanda: +R$ 10,00', message)  # bateria 3: a mensagem mostra só a comissão da comanda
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
                                                        'prevista para 20/12, como o lançamento existente, ligada ao mesmo trabalho (R$ 120,00 no total).')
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
                                                          'do turno (R$ 150,00 no total) entra a receber, prevista para 20/12, como o lançamento existente.')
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
        # Decisão 8: "Sim" é recebimento parcial, igual à tela. O cartão já diz o resultado: R$ 150 recebidos, R$ 50 continuam a receber.
        yes = chat_rules.interpret('sim', state, asked['draft'])
        self.assertEqual((yes['proposal']['kind'], yes['proposal']['amounts']), ('receive', ['150.00']))
        self.assertIn('Recebimento parcial do trabalho de 09/12 de A+ Gastronomia: R$ 150,00 recebidos, R$ 50,00 continuam a receber, ligados ao mesmo trabalho.',
                      yes['reply'])
        result = self.store.apply(self.store.proposal(yes['proposal']))
        self.assertIn('R$ 50,00 continuam a receber, ligados ao mesmo trabalho', result)
        self.assertEqual(self.active(), [('pending', 5000), ('received', 15000)])

    def test_more_than_what_is_open_counts_what_came_in(self):
        # Decisão 8 com valor maior (decisão 4): "recebi 250 da A+" sobre R$ 200 a receber → R$ 250 recebidos, nada fica a receber.
        import chat_rules
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia', work='2026-12-09'))
        state = self.store.snapshot()
        asked = chat_rules.interpret('recebi 250 da A+ Gastronomia', state)
        yes = chat_rules.interpret('sim', state, asked['draft'])
        self.assertIn('R$ 250,00 recebidos (eram R$ 200,00 a receber); nada fica a receber.', yes['reply'])
        self.store.apply(self.store.proposal(yes['proposal']))
        self.assertEqual(self.active(), [('received', 25000)])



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


class CodeReviewOfTheFinalDiffTest(Base):
    """Achados do code-review high no diff final da bateria 2 (5f37fdf..f985179), cada um com a soma feita à mão."""

    def cancel(self, row):
        key = self.key('cancelar')
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': key})
        return key

    def row(self, ident):
        return next(r for r in self.store.snapshot()['ledger'] if r['id'] == ident)

    def linked(self, shift):
        """Lançamentos ativos com o vínculo do turno: onde a tela mostra "Comandas"."""
        return sorted((r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger'] if r['shift_id'] == shift and r['status'] != 'cancelled')

    def base_and_difference(self):
        # R$ 80 a receber antes; turno RT166 10h–15h = 5h × R$ 22 = R$ 110, "Sim" → 80 + diferença de 30 (a diferença fica com o vínculo).
        self.store.apply(self.card('pending', '80'))
        base = self.store.snapshot()['ledger'][0]['id']
        shift = self.start()
        self.close()
        diff = next(r for r in self.store.snapshot()['ledger'] if r['id'] != base)
        return shift, base, diff

    def test_undo_of_receiving_more_on_the_base_works_and_brings_back_the_difference(self):
        # "Recebi outro valor" R$ 110 na base de R$ 80, com a diferença de 30 em aberto: vale sobre o trabalho (bateria 3), 80 + 30
        # recebidos. O "Desfazer" (antes recusado com "O registro recebeu outra alteração") volta a 80 + 30 a receber, com o vínculo na
        # diferença.
        shift, base, diff = self.base_and_difference()
        self.assertEqual(self.linked(shift), [('pending', 3000)])
        row = self.row(base)
        result = self.store.command({'action': 'receive', 'id': base, 'revision': row['revision'], 'amount': '110', 'date': WORK, 'request_key': 'maior'})
        self.assertEqual(self.active(), [('received', 3000), ('received', 8000)])
        self.assert_job(shift, 11000)
        self.store.command({'action': 'undo', 'event_id': result['event_id'], 'request_key': 'desfazer-maior'})
        self.assertEqual(self.active(), [('pending', 3000), ('pending', 8000)])
        self.assert_job(shift, 11000)
        self.assertEqual(self.linked(shift), [('pending', 3000)])

    def test_late_ticket_on_a_job_cancelled_entirely_is_refused(self):
        # O dono cancela a diferença (30) e depois a base (80): o cliente não vai pagar o trabalho. Comanda tardia de R$ 330: recusada,
        # nada volta (antes, com base, criava "Restante do turno" de R$ 10). Soma: 0.
        shift, base, diff = self.base_and_difference()
        self.cancel(diff)
        self.cancel(self.row(base))
        self.assertEqual(self.active(), [])
        with self.assertRaisesRegex(ValueError, 'O lançamento deste turno está cancelado'):
            self.ticket(shift)
        self.assertEqual(self.active(), [])
        self.assert_job(shift, 0)

    def test_cancelling_the_entry_with_the_link_keeps_comandas_on_the_job(self):
        # R$ 80 recebidos antes; turno R$ 110 → diferença 30, com o vínculo. O dono cancela a diferença: o vínculo passa para o recebido
        # ("Comandas" continua). Comanda +10 → R$ 10 a receber; 80 + 10 = 90. O "Desfazer" do cancelamento devolve 80 + 30 e o vínculo.
        self.store.apply(self.card('payment', '80', date=BOOK))
        shift = self.start()
        self.close()
        diff = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')
        key = self.cancel(diff)
        self.assertEqual(self.linked(shift), [('received', 8000)])
        self.undo(key)
        self.assertEqual(self.active(), [('pending', 3000), ('received', 8000)])
        self.assertEqual(self.linked(shift), [('pending', 3000)])
        self.assert_job(shift, 11000)
        self.cancel(self.row(diff['id']))
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 8000)])
        self.assert_job(shift, 9000)
        self.assertEqual(self.linked(shift), [('received', 8000)])

    def test_register_earnings_on_a_job_of_a_closed_shift_does_not_promise_a_difference(self):
        # Bar Hora: R$ 80 a receber; turno 11h–15h = 4h × R$ 30 = R$ 120 → 80 + 40. "Registrar ganhos" de 5h (R$ 150) na agenda do dia:
        # a pergunta não promete diferença (o turno já registrou as horas) e o "Sim" não lança nada: 80 + 40 = 120.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        shift = self.start(self.hourly, '11:00')
        self.close()
        known = {j['id'] for j in self.store.snapshot()['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar', 'state': 'confirmed', 'workplace_id': self.hourly, 'date': WORK})
        job = next(j for j in self.store.snapshot()['schedule'] if j['id'] not in known)
        self.clock.return_value = PAID
        complete = {'entity': 'agenda', 'action': 'complete', 'id': job['id'], 'revision': job['revision'], 'start_time': '10:00', 'end_time': '15:00',
                    'date': DUE, 'request_key': 'ganhos'}
        asked = question(lambda: self.store.command(complete))
        effect = asked['candidates'][0]['effect']
        self.assertNotIn('diferença das horas', effect)
        self.assertIn('As horas desse dia já estão no turno encerrado de 10/12', effect)
        result = command(self.store, {**complete, 'same_job': True})
        self.assertIn('Nada novo foi lançado', result['message'])
        self.assertEqual(self.active(), [('pending', 4000), ('pending', 8000)])
        self.assert_job(shift, 12000)
        # O formulário com horas também: a pergunta não promete a diferença.
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '5', 'amounts': ['150'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        self.assertNotIn('diferença das horas', question(lambda: self.store.apply(card))['candidates'][0]['effect'])

    def test_correcting_a_received_value_does_not_lower_what_the_job_is_worth(self):
        # Turno R$ 110 sem lançamento antes; "Já recebi R$ 60" → 60 + 50. O dono corrige o recebido para R$ 50 (digitou errado). Comanda
        # +10 (turno R$ 120): 50 recebidos + 70 a receber = 120 (antes: 50 + 60 = 110, com R$ 10 do cliente perdidos).
        shift = self.start()
        self.close()
        self.pay('60')
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        self.store.command({'action': 'edit', 'id': received['id'], 'revision': received['revision'], 'amount': '50', 'request_key': self.key('corrigir')})
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 7000), ('received', 5000)])
        self.assert_job(shift, 12000)

    def test_correcting_the_received_base_lowers_what_the_base_was_worth(self):
        # R$ 150 recebidos antes (mais que o turno de R$ 110): fica 150. O dono corrige para R$ 140. Comanda +10 (turno R$ 120): o
        # trabalho vale o que entrou, 140; nada a receber (antes: "Restante do turno" de R$ 10 pelos R$ 150 de antes da correção).
        self.store.apply(self.card('payment', '150', date=BOOK))
        shift = self.start()
        self.close()
        self.assertEqual(self.active(), [('received', 15000)])
        base = self.store.snapshot()['ledger'][0]
        self.store.command({'action': 'edit', 'id': base['id'], 'revision': base['revision'], 'amount': '140', 'request_key': self.key('corrigir')})
        self.ticket(shift)
        self.assertEqual(self.active(), [('received', 14000)])
        self.assert_job(shift, 14000)

    def test_an_entry_of_one_closed_shift_does_not_join_a_second_shift(self):
        # Dois turnos RT166 no mesmo dia. O primeiro (10h–15h, R$ 110) fica com a base de R$ 80 + 30. No segundo (16h–18h = 2h × R$ 22 =
        # R$ 44), "Sim" no mesmo trabalho é recusado (um lançamento é de uma conta só); "Não" lança os R$ 44. Somas: 110 e 44.
        first, base, diff = self.base_and_difference()
        second = self.start(time='16:00')
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '18:00', 'payment_date': DUE})
        asked = question(lambda: self.store.apply(card))
        self.assertIn('Sim não é possível: esse lançamento já é do trabalho do turno encerrado de 10/12', asked['candidates'][0]['effect'])
        with self.assertRaisesRegex(ValueError, 'já é do trabalho do turno encerrado de 10/12'):
            self.store.apply(card, same_job=True, same_job_entry=asked['candidates'][0]['entry_id'], same_job_token=asked['token'])
        self.assertEqual(self.store.snapshot()['active_shift']['id'], second)  # nada foi gravado: o turno continua aberto
        answer(self.store, card, same_job=False)
        self.assert_job(first, 11000)
        self.assert_job(second, 4400)
        self.assertEqual(self.active(), [('pending', 3000), ('pending', 4400), ('pending', 8000)])

    def test_chat_asks_about_a_job_split_in_base_and_difference(self):
        # Bar Hora: R$ 80 a receber + diferença de R$ 40 do turno (4h = R$ 120), as duas do dia 10/12. "recebi 150 da Bar Hora" pergunta
        # do trabalho de 10/12 (R$ 120,00 a receber). "Não, é outro" não repete o aviso "descarte este cartão" sobre esse mesmo trabalho.
        import chat_rules
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        self.start(self.hourly, '11:00')
        self.close()
        self.clock.return_value = PAID
        state = self.store.snapshot()
        asked = chat_rules.interpret('recebi 150 da Bar Hora', state)
        self.assertEqual(asked['reply'], 'Esse recebimento de R$ 150,00 é do trabalho de 10/12 (R$ 120,00 a receber de Bar Hora)?')
        other = chat_rules.interpret('não', state, asked['draft'])
        self.assertNotIn('Se este recebimento for desse trabalho', other['reply'])
        self.assertNotIn('work_date', other['proposal'])
        # "Sim" (decisão 8): dois lançamentos em aberto no dia; o cartão leva o dia, e a confirmação pergunta "É o mesmo trabalho?" com o
        # resultado do trabalho: 150 recebidos sobre os R$ 120 em aberto (vale o que entrou), nada a receber.
        yes = chat_rules.interpret('sim', state, asked['draft'])
        self.assertEqual((yes['proposal']['kind'], yes['proposal']['work_date']), ('payment', WORK))
        card = self.store.proposal(yes['proposal'])
        asked = question(lambda: self.store.apply(card))
        self.assertEqual(asked['candidates'][0]['effect'], 'Sim: os R$ 120,00 a receber passam a recebidos em 12/12, com os R$ 150,00 que entraram.')
        answer(self.store, card, same_job=True)
        self.assertEqual(sum(a for s, a in self.active() if s == 'received'), 15000)
        self.assertEqual([s for s, _ in self.active()], ['received', 'received'])


class CodeReviewOfDecisions8And9Test(Base):
    """Achados do code-review high sobre 1d8c079 e dc00ede, cada um com a soma feita à mão."""

    def difference_holds_the_link(self):
        # R$ 80 recebidos antes; turno RT166 R$ 110 → diferença de 30 com o vínculo do turno.
        self.store.apply(self.card('payment', '80', date=BOOK))
        shift = self.start()
        self.close()
        return shift, next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')

    def linked(self, shift):
        return sorted((r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger'] if r['shift_id'] == shift and r['status'] != 'cancelled')

    def test_cancel_by_chat_keeps_comandas_and_a_late_ticket_works(self):
        # O dono cancela a diferença pelo chat (cartão "cancel_entry"): o vínculo passa para o recebido. Comanda +10: R$ 10 a receber,
        # sem erro de banco (antes, o cancelado ficava com o vínculo e o "Restante do turno" novo batia no shift_id único). 80 + 10 = 90.
        shift, diff = self.difference_holds_the_link()
        card = self.store.proposal({'kind': 'cancel_entry', 'entry_id': diff['id'], 'entry_revision': diff['revision']})
        self.store.apply(card)
        self.assertEqual(self.linked(shift), [('received', 8000)])
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 8000)])
        self.assert_job(shift, 9000)
        # Desfazer o cancelamento depois da comanda (bateria 4): recusado, o trabalho mudou depois; fica 80 + 10 = 90.
        with self.assertRaisesRegex(ValueError, 'Este trabalho mudou depois desta ação'):
            self.undo(card)
        self.assert_job(shift, 9000)

    def test_a_cancelled_row_that_still_holds_the_link_does_not_break_the_ticket(self):
        # Cancelado que ainda tem o vínculo (gravado por uma versão anterior): a comanda solta o vínculo e cria o restante. 80 + 10 = 90.
        shift, diff = self.difference_holds_the_link()
        with self.store.connection() as db:
            db.execute("INSERT INTO entry_versions VALUES(?,?,NULL,'cancelled') ON CONFLICT(entry_id) DO UPDATE SET status_override='cancelled',revision=revision+1",
                       (diff['id'], diff['revision'] + 1))
            # Como o dono cancelando: o evento conta o cancelamento na conta.
            self.store._record_change(db, 'ledger', diff['id'], {**diff, 'status': 'pending'}, {**diff, 'status': 'cancelled'}, diff['revision'] + 1, 'antigo-cancelar')
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 8000)])
        self.assert_job(shift, 9000)

    def test_the_owners_edit_on_a_row_cancelled_by_the_account_still_counts(self):
        # R$ 80 recebidos; turno com comanda de R$ 330 = R$ 120 → diferença 40. O dono dá desconto: 30 (ajuste de 10). Cancelar a comanda
        # (turno 110): a diferença cai a 20. Mais 2 comandas de R$ 330 (turno 130): 130 − 10 − 80 = 40, não 50.
        self.store.apply(self.card('payment', '80', date=BOOK))
        shift = self.start()
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': WORK}))
        self.close()
        diff = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')
        self.store.command({'action': 'edit', 'id': diff['id'], 'revision': diff['revision'], 'amount': '30', 'request_key': self.key('desconto')})
        self.cancel_ticket(shift)
        self.assert_job(shift, 10000)
        self.ticket(shift, time='14:10')
        self.ticket(shift, time='14:20')
        self.assert_job(shift, 12000)
        self.assertEqual(self.active(), [('pending', 4000), ('received', 8000)])

    def test_agenda_shift_on_an_entry_of_another_closed_shift_asks(self):
        # Agenda paga antes (R$ 150 recebidos, Bar Hora). Turno 1 pela agenda (10h–15h = R$ 150): o recebido é o trabalho. O segundo turno
        # pela agenda é recusado no início ("Este trabalho já está registrado"); pelo botão geral (16h–18h = R$ 60) o encerramento não
        # trava: a pergunta mostra que "Sim" não é possível e "Não" lança os R$ 60. (O encerramento pela agenda também deixa de usar o
        # lançamento de outro turno sem perguntar; esse caminho não é alcançável pela tela hoje.)
        known = {j['id'] for j in self.store.snapshot()['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar', 'state': 'confirmed', 'workplace_id': self.hourly, 'date': WORK,
                            'amount': '150', 'payment_date': BOOK})
        job = next(j for j in self.store.snapshot()['schedule'] if j['id'] not in known)
        answer(self.store, self.card('payment', '150', source='Bar Hora', date=BOOK), same_job=True)  # pago antes, na agenda
        first = self.start(self.hourly, agenda=job['id'])
        answer(self.store, self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE}), same_job=True)
        self.assert_job(first, 15000)
        with self.assertRaisesRegex(ValueError, 'Este trabalho já está registrado'):
            self.start(self.hourly, time='16:00', agenda=job['id'])
        second = self.start(self.hourly, time='16:00')
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '18:00', 'payment_date': DUE})
        asked = question(lambda: self.store.apply(card))
        self.assertIn('Sim não é possível', asked['candidates'][0]['effect'])
        answer(self.store, card, same_job=False)
        self.assert_job(first, 15000)
        self.assert_job(second, 6000)


class Decision9BaseCancelledTest(Base):
    """Decisão 9 do dono (#58): cancelar a base depois do encerramento tira o valor dela da conta. Fica só o que o dono não cancelou,
    e nada é recriado sozinho. Somas feitas à mão."""

    def cancel(self, row):
        key = self.key('cancelar')
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': key})
        return key

    def closed_with_base(self, kind):
        # Base de R$ 80 (recebida antes ou a receber); turno RT166 10h–15h = 5h × R$ 22 = R$ 110, "Sim" → base 80 + diferença 30 = 110.
        self.store.apply(self.card(kind, '80', date=BOOK if kind == 'payment' else None))
        base = self.store.snapshot()['ledger'][0]
        shift = self.start()
        self.close()
        self.assert_job(shift, 11000)
        return shift, next(r for r in self.store.snapshot()['ledger'] if r['id'] == base['id'])

    def test_cancelled_base_with_the_difference_open(self):
        # Base a receber cancelada (decisão 9): fica só a diferença, 110 − 80 = 30. Base RECEBIDA cancelada (decisão 11): o dinheiro não
        # entrou e volta a receber, 30 + 80 = 110.
        for kind, rows in (('pending', [('pending', 3000)]), ('payment', [('pending', 11000)])):
            with self.subTest(base=kind):
                self.setUp()
                shift, base = self.closed_with_base(kind)
                self.cancel(base)
                self.assertEqual(self.active(), rows)
                self.assert_job(shift, sum(a for _, a in rows))

    def test_cancelled_base_then_a_late_ticket(self):
        # Base a receber cancelada → 30. Comanda de R$ 330 (÷ 33 = R$ 10; turno R$ 120): a diferença vai a 40 = 120 − 80. Cancelar a
        # comanda volta a 30 (110 − 80).
        shift, base = self.closed_with_base('pending')
        self.cancel(base)
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 4000)])
        self.assert_job(shift, 4000)
        self.cancel_ticket(shift)
        self.assertEqual(self.active(), [('pending', 3000)])
        self.assert_job(shift, 3000)

    def test_undo_of_the_base_cancellation(self):
        # Desfazer o cancelamento logo depois: a base volta, 80 + 30 = 110. Com a comanda no meio (bateria 4), o "Desfazer" é recusado:
        # o trabalho mudou depois; fica 40 a receber (120 − 80).
        shift, base = self.closed_with_base('pending')
        key = self.cancel(base)
        self.undo(key)
        self.assertEqual(self.active(), [('pending', 3000), ('pending', 8000)])
        self.assert_job(shift, 11000)
        base = next(r for r in self.store.snapshot()['ledger'] if r['id'] == base['id'])
        key = self.cancel(base)
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 4000)])
        with self.assertRaisesRegex(ValueError, 'Este trabalho mudou depois desta ação'):
            self.undo(key)
        self.assertEqual(self.active(), [('pending', 4000)])


class FrozenClockAccountTest(Base):
    """Homologação do PR #57 sobre 2716617 (decisão 9): com o relógio parado (o mesmo instante no encerramento e no cancelamento, como
    na homologação e num aparelho com o relógio atrasado), o cancelamento da base não entrava na conta, e a comanda seguinte punha o
    valor da base de volta no a receber. A conta agora segue a ordem dos eventos, não o horário. Somas feitas à mão."""

    def setUp(self):
        super().setUp()
        import datetime as _dt
        import domain
        import operations
        from domain import TZ

        class Frozen(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                moment = _dt.datetime(2026, 12, 10, 15, 30, tzinfo=TZ)
                return moment.astimezone(tz) if tz else moment.replace(tzinfo=None)

        for module in (domain, operations):
            frozen = patch.object(module, 'datetime', Frozen)
            frozen.start()
            self.addCleanup(frozen.stop)

    def cancel(self, row):
        key = self.key('cancelar')
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': key})
        return key

    def test_scheduled_base_cancelled_then_ticket(self):
        # Rodada hora-lancado-antes: R$ 80 programados antes; turno RT166 10h–15h = R$ 110, "Sim" → 80 (a receber) + 30. O dono cancela a
        # base → 30. Comanda de R$ 330 (+R$ 10): 30 + 10 = 40 (= 120 − 80). Antes: 120 (os 80 voltavam).
        self.store.apply(self.card('scheduled', '80'))
        base = self.store.snapshot()['ledger'][0]
        shift = self.start()
        self.close()
        self.assertEqual(self.active(), [('pending', 3000), ('pending', 8000)])
        self.cancel(next(r for r in self.store.snapshot()['ledger'] if r['id'] == base['id']))
        self.assertEqual(self.active(), [('pending', 3000)])
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 4000)])
        self.assert_job(shift, 4000)

    def test_received_base_cancelled_then_ticket(self):
        # Rodada hora-pago-parcial: R$ 20 recebidos do mesmo trabalho; turno R$ 110, "Sim" → 20 + 90. O dono cancela os R$ 20 (não
        # entraram) → 90. Comanda +10: 90 + 10 = 100 (= 120 − 20). Antes: 120.
        self.store.apply(self.card('payment', '20', date=BOOK))
        base = self.store.snapshot()['ledger'][0]
        shift = self.start()
        self.close()
        self.assertEqual(self.active(), [('pending', 9000), ('received', 2000)])
        # Bateria 4 (decisão 11): a base RECEBIDA cancelada volta a receber, 90 + 20 = 110; a comanda soma só a comissão: 120.
        self.cancel(next(r for r in self.store.snapshot()['ledger'] if r['id'] == base['id']))
        self.assertEqual(self.active(), [('pending', 11000)])
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 12000)])
        self.assert_job(shift, 12000)

    def test_partially_received_base_cancelled_then_ticket(self):
        # Base recebida em parte: R$ 80 a receber, "Já recebi R$ 60" → 60 + 20. Turno R$ 110, "Sim": o restante (o a receber mais novo do
        # trabalho) passa a 50 → 60 + 50. O dono cancela os R$ 60 recebidos → 50 (= 110 − 60). Comanda +10 → 60 (= 120 − 60). Cancelar a
        # comanda → 50. Os R$ 60 nunca voltam.
        self.store.apply(self.card('pending', '80'))
        answer(self.store, self.card('payment', '60', date=BOOK), same_job=True)
        shift = self.start()
        self.close()
        self.assertEqual(self.active(), [('pending', 5000), ('received', 6000)])
        received = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'received')
        # Bateria 4 (decisão 11): a parte recebida da base, cancelada, volta a receber: 50 + 60 = 110; comanda → 120; cancelá-la → 110.
        self.cancel(received)
        self.assertEqual(sum(a for _, a in self.active()), 11000)
        self.ticket(shift)
        self.assert_job(shift, 12000)
        self.cancel_ticket(shift)
        self.assert_job(shift, 11000)

    def test_cancelled_difference_with_the_clock_stopped(self):
        # Mesmo relógio parado: a diferença cancelada pelo dono não volta. 80 recebidos + comanda 10 = 90 (antes: 80 + 40).
        self.store.apply(self.card('payment', '80', date=BOOK))
        shift = self.start()
        self.close()
        diff = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')
        self.cancel(diff)
        self.ticket(shift)
        self.assertEqual(self.active(), [('pending', 1000), ('received', 8000)])
        self.assert_job(shift, 9000)


if __name__ == '__main__':
    unittest.main()
