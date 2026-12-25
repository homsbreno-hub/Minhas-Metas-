"""Bateria 6 do PR #47 (revisão final de e527e12, 6 bloqueios). Trabalho sem turno com recebimento parcial (decisão 12) e a agenda dele.
Cada teste tem a soma feita à mão e falha em e527e12. Totais = (recebido, a receber). Dados fictícios."""
import unittest

from same_job_answer import answer
from test_bateria4_pr47 import LineHelpers
from test_conta_do_trabalho import BOOK, DUE, PAID, WORK


class EditBeforePartialTest(LineHelpers):
    """Bloqueio 1: a correção do dono feita ANTES do parcial já está no que o trabalho valia; não é descontada de novo."""

    def job(self, edit='180', path='central'):
        # A+ 200 a receber; o dono corrige para 180 (ou 220); "Outro valor" 150 → 150 recebidos + 30 (ou 70) a receber.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        line = self.pending()[0]
        self.edit(line, edit)
        if path == 'central':
            self.receive(self.row(line['id']), '150')
        else:  # "Já recebi 150" pelo cartão, com "Sim, desse trabalho"
            self.clock.return_value = PAID
            answer(self.store, self.card('payment', '150', source='A+ Gastronomia', date=PAID), same_job=True)
        return line

    def test_cancel_received_gives_back_the_corrected_value(self):
        # Pix não caiu: 150 voltam → 30 + 150 = 180 a receber (e527e12: 160, "R$ 130,00 voltam").
        for path in ('central', 'cartao'):
            with self.subTest(path=path):
                self.setUp()
                line = self.job(path=path)
                self.assertEqual(self.totals(), (15000, 3000))
                _, result = self.cancel(self.row(line['id']))
                self.assertEqual(self.totals(), (0, 18000))
                self.assertIn('R$ 150,00 voltam a receber', result['message'])

    def test_correct_received_keeps_the_rest_until_the_corrected_value(self):
        # Recebido 150 → 160: o restante vai a 180 − 160 = 20 (e527e12: cancelava o restante, 160 + 0).
        line = self.job()
        self.edit(self.row(line['id']), '160')
        self.assertEqual(self.totals(), (16000, 2000))

    def test_upward_edit_before_partial(self):
        # 200 → 220 → 150 + 70. Cancelar os 150: 220 a receber (e527e12: 240).
        line = self.job('220')
        self.assertEqual(self.totals(), (15000, 7000))
        self.cancel(self.row(line['id']))
        self.assertEqual(self.totals(), (0, 22000))

    def test_owner_discount_after_the_partial_still_counts(self):
        # Guarda: 200 → 150 + 50; o dono corrige o restante para 40 (desconto de 10, depois do parcial); cancelar os 150: 190 a receber.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        line = self.pending()[0]
        self.receive(line, '150')
        rest = next(r for r in self.pending() if r['id'] != line['id'])
        self.edit(rest, '40')
        self.cancel(self.row(line['id']))
        self.assertEqual(self.totals(), (0, 19000))


class HoursDifferenceFamilyTest(LineHelpers):
    """Bloqueios 2 e 3: o trabalho vale a soma das linhas dele no parcial (a base e a diferença das horas), não só a base."""

    def job_150(self):
        # Bar Hora: R$ 80 a receber; "Registrar freelance" a receber com 5h = R$ 150, "Sim": 80 + 70 (diferença das horas, ligada).
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '5', 'amounts': ['150'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        answer(self.store, card, same_job=True)
        self.assertEqual(self.totals(), (0, 15000))
        return next(r for r in self.pending() if r['amount_cents'] == 8000)

    def test_partial_on_base_then_cancel(self):
        # "Outro valor" 60 nos 80 → 60 + 20 + 70 = 150. Pix não cai: 150 a receber (e527e12: 90, nenhum aviso).
        base = self.job_150()
        self.receive(base, '60')
        self.assertEqual(self.totals(), (6000, 9000))
        _, result = self.cancel(self.row(base['id']))
        self.assertEqual(self.totals(), (0, 15000))
        self.assertIn('R$ 60,00 voltam a receber', result['message'])

    def test_partial_on_base_then_correct(self):
        # Recebido 60 → 70: 70 + 10 + 70 = 150; a diferença das horas fica (e527e12: cancelava os 70 da diferença).
        base = self.job_150()
        self.receive(base, '60')
        self.edit(self.row(base['id']), '70')
        self.assertEqual(self.totals(), (7000, 8000))
        self.assertIn(('pending', 7000), self.active())

    def test_more_on_base_spreads_then_cancel(self):
        # "Outro valor" 100 nos 80 → 80 + 20 da diferença recebidos, 50 a receber. Cancelar os 80: 20 + 130 = 150 (e527e12: 20 + 110).
        base = self.job_150()
        self.receive(base, '100')
        self.assertEqual(self.totals(), (10000, 5000))
        _, result = self.cancel(self.row(base['id']))
        self.assertEqual(self.totals(), (2000, 13000))
        self.assertIn('R$ 80,00 voltam a receber', result['message'])

    def test_full_receipt_corrected_keeps_the_job_value(self):
        # Guarda (como em e527e12; sem turno, a regra do trabalho sem turno): base recebida inteira e corrigida 80 → 70; o trabalho de
        # 150 continua: 70 + 80.
        base = self.job_150()
        self.receive(base)
        self.edit(self.row(base['id']), '70')
        self.assertEqual(self.totals(), (7000, 8000))

    def test_more_than_the_whole_job_then_cancel(self):
        # "Outro valor" 200 nos 80: 80 + 120 da diferença (vale o que entrou). Cancelar os 80: o trabalho vale 150 e já entraram 120 →
        # 120 + 30 (o que passou do trabalho não volta a receber).
        base = self.job_150()
        self.receive(base, '200')
        self.assertEqual(self.totals(), (20000, 0))
        self.cancel(self.row(base['id']))
        self.assertEqual(self.totals(), (12000, 3000))

    def test_undo_of_the_same_job_answer_removes_the_mark(self):
        # "Desfazer" do "Sim" que lançou a diferença das horas: volta só os 80; "Recebi" e cancelar sai como num lançamento sozinho.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '5', 'amounts': ['150'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        answer(self.store, card, same_job=True)
        self.undo(card)
        self.assertEqual(self.totals(), (0, 8000))
        base = self.pending()[0]
        self.receive(base)
        self.cancel(self.row(base['id']))
        self.assertEqual(self.totals(), (0, 0))


class StaleMarkAfterUndoTest(LineHelpers):
    """Bloqueio 5: o "Desfazer" do parcial tira a marca; o trabalho volta a se comportar como um lançamento sem parcial."""

    def undone_partial_then_full(self):
        # A+ 200; "Outro valor" 150 e "Desfazer" (volta a 200, sem restante); depois "Recebi" 200.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        line = self.pending()[0]
        key = self.key('parcial')
        self.receive(line, '150', key=key)
        self.undo(key)
        self.assertEqual(self.totals(), (0, 20000))
        self.receive(self.row(line['id']))
        self.assertEqual(self.totals(), (20000, 0))
        return line

    def test_cancel_after_undone_partial(self):
        # Como sem o parcial: o recebido cancelado sai (0 a receber; e527e12: 200 voltavam).
        line = self.undone_partial_then_full()
        self.cancel(self.row(line['id']))
        self.assertEqual(self.totals(), (0, 0))

    def test_correct_after_undone_partial(self):
        # Como sem o parcial: 180 recebidos e nada a receber (e527e12: criava 20 a receber).
        line = self.undone_partial_then_full()
        self.edit(self.row(line['id']), '180')
        self.assertEqual(self.totals(), (18000, 0))

    def test_new_partial_after_undo_uses_the_new_value(self):
        # Desfazer o parcial, corrigir para 180 e receber 100: o trabalho vale 180 (não os 200 da marca antiga). Cancelar: 180 a receber.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
        line = self.pending()[0]
        key = self.key('parcial')
        self.receive(line, '150', key=key)
        self.undo(key)
        self.edit(self.row(line['id']), '180')
        self.receive(self.row(line['id']), '100')
        self.assertEqual(self.totals(), (10000, 8000))
        self.cancel(self.row(line['id']))
        self.assertEqual(self.totals(), (0, 18000))


class ReceivedBaseWithHoursDiffTest(LineHelpers):
    """Decisão 13 do dono: as horas registradas definem o valor do trabalho, como o turno; corrigir o recebido só diz quanto entrou."""

    def hours_job(self):
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '5', 'amounts': ['150'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        answer(self.store, card, same_job=True)
        return next(r for r in self.pending() if r['amount_cents'] == 8000)

    def test_correcting_the_received_base_keeps_the_hours_value(self):
        # Bar Hora 80 + 70 (5h × 30 = 150, "Sim"); "Recebi" nos 80; turno 10h–13h = 3h × 30 = 90, "Sim": o trabalho vale max(90, 150) =
        # 150. O recebido 80 → 70 (o Pix foi de 70): 70 recebidos + 80 a receber = 150, como sem turno (12f1b0f: 70 + 70).
        base = self.hours_job()
        self.receive(base)
        self.start(self.hourly)
        self.close(end='13:00', entry=base['id'])
        self.assertEqual(self.totals(), (8000, 7000))
        self.edit(self.row(base['id']), '70')
        self.assertEqual(self.totals(), (7000, 8000))

    def test_same_without_shift(self):
        # O mesmo sem turno: 70 + 80 = 150.
        base = self.hours_job()
        self.receive(base)
        self.edit(self.row(base['id']), '70')
        self.assertEqual(self.totals(), (7000, 8000))

    def test_shift_longer_than_the_hours(self):
        # Turno 10h–17h = 7h × 30 = 210 > 150 das horas: o trabalho vale 210 → 80 recebidos + 130; corrigido para 70: 70 + 140.
        base = self.hours_job()
        self.receive(base)
        self.start(self.hourly)
        self.close(end='17:00', entry=base['id'])
        self.assertEqual(self.totals(), (8000, 13000))
        self.edit(self.row(base['id']), '70')
        self.assertEqual(self.totals(), (7000, 14000))

    def test_base_without_hours_still_corrects_its_value(self):
        # Guarda (base só com valor lançado, sem horas): base de 150 recebida, turno de 90 "Sim"; o recebido 150 → 140 dá 140.
        self.store.apply(self.card('pending', '150', source='Bar Hora'))
        base = self.pending()[0]
        self.receive(base)
        self.start(self.hourly)
        self.close(end='13:00')
        self.edit(self.row(base['id']), '140')
        self.assertEqual(self.totals(), (14000, 0))

    def test_base_paid_in_part_keeps_its_value(self):
        # Guarda: base de 80 com "Outro valor" 50 (parcial: 50 + 30), turno de 90 "Sim": o trabalho vale 90 (50 + 40). O recebido 50 → 40
        # não muda o valor da base: o restante acompanha (40 + 50 = 90).
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        base = self.pending()[0]
        self.receive(base, '50')
        self.start(self.hourly)
        self.close(end='13:00', entry=base['id'])
        self.assertEqual(self.totals(), (5000, 4000))
        self.edit(self.row(base['id']), '40')
        self.assertEqual(self.totals(), (4000, 5000))


class AgendaOnReturnedValueTest(LineHelpers):
    """Bloqueio 6: o recebido de um parcial cancelado (o Pix não caiu) volta a receber; o trabalho não foi cancelado, a agenda fica."""

    def scheduled(self):
        # Central Fixa (valor fixo, R$ 200) agendada para 26/12, previsão 30/12. "Outro valor" 150 em 12/12: 150 + 50; a agenda fica
        # concluída pelo pagamento antecipado ("Recebido em parte · R$ 50,00 a receber").
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar', 'state': 'confirmed', 'workplace_id': self.fixed,
                            'date': '2026-12-26', 'start_time': '19:00', 'amount': '200', 'payment_date': '2026-12-30'})
        line = self.store.snapshot()['ledger'][0]
        self.receive(line, '150')
        self.assertEqual(self.totals(), (15000, 5000))
        job = self.store.snapshot(PAID)['schedule'][0]
        self.assertEqual((job['state'], job['awaiting_shift'], job['entry_id']), ('worked', True, line['id']))
        return line, job

    def cancel_by(self, path, line):
        if path == 'central':
            return self.cancel(self.row(line['id']))[0]
        row = self.row(line['id'])
        card = self.store.proposal({'kind': 'cancel_entry', 'entry_id': row['id'], 'entry_revision': row['revision'], 'source': row['source'],
                                    'amount_cents': row['amount_cents']})
        self.store.apply(card)
        return card

    def test_agenda_stays_with_the_value_to_receive_and_undo_restores(self):
        for path in ('central', 'chat'):
            with self.subTest(path=path):
                self.setUp()
                line, before = self.scheduled()
                key = self.cancel_by(path, line)
                # 150 voltam: 200 a receber num só a receber (o restante, mesma previsão); a agenda continua (confirmada, aguardando o
                # recebimento), ligada a ele (e527e12: agenda cancelada, o trabalho sumia da Agenda).
                self.assertEqual(self.totals(), (0, 20000))
                rest = self.pending()[0]
                job = self.store.snapshot(PAID)['schedule'][0]
                self.assertEqual((job['state'], job['entry_id'], rest['amount_cents'], rest['due_on']), ('confirmed', rest['id'], 20000, '2026-12-30'))
                # A reconciliação da agenda não a cancela depois.
                with self.store.connection() as db:
                    self.store._reconcile_agenda(db)
                self.assertEqual(self.store.snapshot(PAID)['schedule'][0]['state'], 'confirmed')
                # "Desfazer" volta tudo: 150 + 50 e a agenda como estava.
                self.undo(key)
                self.assertEqual(self.totals(), (15000, 5000))
                job = self.store.snapshot(PAID)['schedule'][0]
                self.assertEqual((job['state'], job['entry_id']), ('worked', line['id']))

    def test_cancelling_the_returned_rest_keeps_the_agenda_on_the_received_part(self):
        # Achado do fuzz ampliado: 150 + 50; "Recebi" nos 50; o Pix dos 150 não cai (voltam: 150 a receber, a agenda passa para eles); o
        # dono cancela esses 150 (o cliente não vai pagar). O trabalho continua com os 50 recebidos: a agenda não é cancelada, fica
        # ligada a eles (concluída pelo pagamento antecipado).
        line, _ = self.scheduled()
        rest = self.pending()[0]
        self.receive(rest)
        self.cancel(self.row(line['id']))
        self.assertEqual(self.totals(), (5000, 15000))
        back = self.pending()[0]
        self.assertEqual(self.store.snapshot(PAID)['schedule'][0]['entry_id'], back['id'])
        self.cancel(back)
        self.assertEqual(self.totals(), (5000, 0))
        job = self.store.snapshot(PAID)['schedule'][0]
        self.assertEqual((job['state'], job['entry_id'], job['awaiting_shift']), ('worked', rest['id'], True))

    def test_full_payment_cancelled_still_cancels_the_agenda(self):
        # Guarda (regra de antes, sem parcial): "Recebi" 200 antes do trabalho e cancelar: nada volta, a agenda é cancelada.
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar', 'state': 'confirmed', 'workplace_id': self.fixed,
                            'date': '2026-12-26', 'start_time': '19:00', 'amount': '200', 'payment_date': '2026-12-30'})
        line = self.store.snapshot()['ledger'][0]
        self.receive(line)
        self.cancel(self.row(line['id']))
        self.assertEqual(self.totals(), (0, 0))
        self.assertEqual(self.store.snapshot(PAID)['schedule'][0]['state'], 'cancelled')


class MidnightWorkDayTest(LineHelpers):
    """Achado do fuzz ampliado: o a receber que a conta refaz depois (sem a base no pedido) leva o dia do trabalho da base."""

    def test_returned_value_keeps_the_work_day_of_the_base(self):
        # RT166: R$ 80 lançados para o trabalho de 01/12; turno de 30/11 22h a 01/12 2h (4h × 22 = 88), "Sim": 80 + 8. O dono cancela os
        # 80 a receber (o cliente não vai pagar); "Recebi" nos 8 e o Pix não cai: os 8 voltam num "Restante do turno de 30/11" do
        # trabalho de 01/12 (dezembro), não de 30/11 (e527e12: 30/11, a meta de novembro).
        self.clock.return_value = '2026-11-30'
        self.store.apply(self.card('pending', '80', work='2026-12-01', date=DUE))
        base = self.store.snapshot()['ledger'][0]
        self.store.apply(self.store.proposal({'kind': 'start', 'date': '2026-11-30', 'start_time': '22:00', 'workplace_id': 'rt166'}))
        self.clock.return_value = '2026-12-01'
        answer(self.store, self.store.proposal({'kind': 'close', 'date': '2026-12-01', 'end_time': '02:00', 'payment_date': DUE}), same_job=True)
        self.assertEqual(self.totals(), (0, 8800))
        self.cancel(self.row(base['id']))
        diff = self.pending()[0]
        self.receive(diff)
        self.cancel(self.row(diff['id']))
        back = self.pending()
        self.assertEqual([(r['amount_cents'], r['work_on']) for r in back], [(800, '2026-12-01')])


class LaterHoursTest(LineHelpers):
    """Confirmação de e933cba: vale a medida de horas mais recente (decisão 13), também depois de um parcial ou de outra medida, com
    ordem fixa (não depende dos ids sorteados)."""

    def hours(self, h, amount):
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': h, 'amounts': [amount], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        return answer(self.store, card, same_job=True)

    def after_partial(self):
        # 80 a receber; "Outro valor" 50 → 50 + 30; depois 5h "Sim" (150) → +70: 50 recebidos + 100 a receber.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        base = self.pending()[0]
        self.receive(base, '50')
        self.hours('5', '150')
        self.assertEqual(self.totals(), (5000, 10000))
        return base

    def test_hours_after_partial_then_cancel(self):
        # Pix dos 50 não cai: 150 a receber (e933cba: 100, sem aviso).
        base = self.after_partial()
        self.cancel(self.row(base['id']))
        self.assertEqual(self.totals(), (0, 15000))

    def test_hours_after_partial_then_correct(self):
        # Recebido 50 → 40: 40 + 110 = 150 (e933cba: 40 + 40).
        base = self.after_partial()
        self.edit(self.row(base['id']), '40')
        self.assertEqual(self.totals(), (4000, 11000))

    def two_measures(self):
        # 80 a receber; 5h "Sim" (80 + 70); 6h "Sim" (+30) = 180; "Recebi" nos 80.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        base = self.pending()[0]
        self.hours('5', '150')
        self.hours('6', '180')
        self.assertEqual(self.totals(), (0, 18000))
        self.receive(self.row(base['id']))
        return base

    def test_two_measures_cancel(self):
        # Cancelar os 80: 180 a receber (e933cba: 150; e527e12: 180).
        base = self.two_measures()
        self.cancel(self.row(base['id']))
        self.assertEqual(self.totals(), (0, 18000))

    def test_two_measures_correct(self):
        # Corrigir 80 → 70: 70 + 110 = 180 (e933cba: 70 + 80).
        base = self.two_measures()
        self.edit(self.row(base['id']), '70')
        self.assertEqual(self.totals(), (7000, 11000))

    def test_two_measures_with_shift_is_stable(self):
        # Turno 3h (90) "Sim" e corrigir 80 → 70: sempre 70 + 110 (e933cba: 70 + 80 ou 70 + 110, conforme os ids sorteados). Repetido
        # para cobrir as duas ordens dos ids.
        for _ in range(8):
            with self.subTest():
                self.setUp()
                base = self.two_measures()
                self.start(self.hourly)
                self.close(end='13:00', entry=base['id'])
                self.assertEqual(self.totals(), (8000, 10000))
                self.edit(self.row(base['id']), '70')
                self.assertEqual(self.totals(), (7000, 11000))


if __name__ == '__main__':
    unittest.main()
