"""Trabalho agendado pago antes de ser registrado: o turno feito depois reaproveita o lançamento já recebido."""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

from cloud_app import CloudApplication, SESSION_COOKIE
from domain import Store, money
from same_job_answer import answer, command, legacy_fixed_shift, question

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 50000})
BOOKED, PAID, WORK, DUE, ASKED = '2026-12-03', '2026-12-04', '2026-12-05', '2026-12-10', '2026-12-15'


class Scenario(unittest.TestCase):
    """Agenda confirmada de R$ 200 em um local fictício de valor combinado."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.open_store()
        day = patch('domain.today', return_value=BOOKED)
        self.clock = day.start()
        self.addCleanup(day.stop)
        self.place = self.store.add_workplace({'name': 'Buffet fictício', 'mode': 'fixed', 'amount': '150'})
        self.job_id = self.book('agendar')

    def restart(self):
        """Base nova para cada variação do mesmo cenário."""
        self.tmp.cleanup()
        self.setUp()

    def open_store(self):
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))

    def book(self, key, amount='200', state='confirmed', day=WORK):
        known = {job['id'] for job in self.store.snapshot()['schedule']}
        # Outro trabalho com valor no mesmo local e dia: o agendamento pergunta "É o mesmo trabalho?" (issue #58); aqui é outro ("Não").
        command(self.store, {'entity': 'agenda', 'action': 'create', 'request_key': key, 'state': state, 'workplace_id': self.place,
                             'date': day, 'same_job': False, **({'amount': amount, 'payment_date': DUE} if amount else {})})
        return next(job['id'] for job in self.store.snapshot()['schedule'] if job['id'] not in known)

    def job(self, ident=None):
        return next(job for job in self.store.snapshot()['schedule'] if job['id'] == (ident or self.job_id))

    def entry(self, ident=None):
        return next(r for r in self.store.snapshot()['ledger'] if r['id'] == self.job(ident)['entry_id'])

    def pay(self, how='central', day=PAID):
        """Confirma o recebimento antes de o trabalho ser registrado."""
        self.clock.return_value = day
        entry = self.entry()
        if how == 'central':
            event = self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': day, 'request_key': 'receber'})
        else:
            self.store.apply(self.store.proposal({'kind': 'receive', 'entry_id': entry['id'], 'date': day}))
            event = None
        self.assertEqual((self.job()['state'], self.entry()['status']), ('worked', 'received'))
        return event

    def start(self, linked, amount='200', time='10:00', agenda=None):
        self.clock.return_value = WORK
        payload = {'kind': 'start', 'date': WORK, 'start_time': time, 'workplace_id': self.place, 'fixed_amount': amount}
        if linked:
            # Issue #45: o local é de valor fixo, que não usa turno pela agenda. O vínculo é recusado sem gravar nada e o turno
            # segue pelo botão geral, sem agenda; o fechamento acha o trabalho pelo local e dia, como antes.
            kept = lambda: {name: rows for name, rows in self.tables().items() if name in ('ledger', 'agenda', 'shifts', 'shift_agenda', 'job_dates', 'entry_versions')}
            before = kept()
            with self.assertRaisesRegex(ValueError, 'valor fixo'):
                self.store.apply(self.store.proposal({**payload, 'agenda_id': agenda or self.job_id}))
            self.assertEqual(kept(), before)
        # Turno só por hora (regra do dono): o botão geral também recusa o valor fixo. O turno de valor fixo que ficou aberto numa
        # versão anterior continua podendo ser encerrado; é ele que estes cenários encerram.
        with self.assertRaisesRegex(ValueError, 'valor fixo'):
            self.store.apply(self.store.proposal(payload))
        return legacy_fixed_shift(self.store, self.place, WORK, time, money(amount) if amount else 15000)  # sem valor: o do local

    def refused_link(self, agenda=None, amount='200', time='10:00'):
        """Turno pela agenda num local de valor fixo: recusado (issue #45), sem gravar nada."""
        self.clock.return_value = WORK
        with self.assertRaisesRegex(ValueError, 'valor fixo'):
            self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': time, 'workplace_id': self.place,
                                                  'fixed_amount': amount, 'agenda_id': agenda or self.job_id}))

    def closing(self, time='15:00'):
        return self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': time, 'payment_date': ASKED})

    def close(self, time='15:00', same_job=True, entry=None):
        # Issue #58: o turno do dia é o mesmo trabalho do lançamento que já existe (a resposta da pergunta "É o mesmo trabalho?").
        return answer(self.store, self.closing(time), same_job=same_job, same_job_entry=entry)

    def tables(self):
        return self.store.export()['tables']

    def totals(self):
        state = self.store.snapshot()
        return {'geral': (state['received_cents'], state['pending_cents']),
                'mês': (state['monthly_received_cents'], state['monthly_pending_cents']),
                'metas gerais': [(g['received_cents'], g['pending_cents']) for g in state['general_goals']],
                'metas mensais': {c['month']: (c['received_cents'], c['pending_cents']) for c in state['monthly_cycles']}}

    def assert_totals(self, received, pending):
        self.assertEqual(self.totals(), {'geral': (received, pending), 'mês': (received, pending),
                                         'metas gerais': [(received, pending)], 'metas mensais': {'2026-12': (received, pending)}})

    def assert_one_received_entry(self, amount=20000, paid_on=PAID):
        state = self.store.snapshot()
        self.assertEqual(len(state['ledger']), 1)
        row = state['ledger'][0]
        self.assertEqual((row['status'], row['amount_cents'], row['received_on'], row['work_on'], row['due_on']), ('received', amount, paid_on, WORK, DUE))
        self.assertIsNotNone(row['shift_id'])
        self.assertEqual((row['shift_detail']['total_cents'], row['shift_detail']['minutes']), (amount, 300))
        self.assertIsNone(state['active_shift'])
        self.assertEqual(state['due'], [])
        job = self.job()
        self.assertEqual((job['state'], job['entry_id']), ('worked', row['id']))
        self.assert_totals(amount, 0)
        report = self.store.report({'from': '2026-12-01', 'to': '2026-12-31'})['totals']
        self.assertEqual((report['count'], report['received_cents'], report['pending_cents'], report['scheduled_cents']), (1, amount, 0, 0))


class ShiftAfterEarlyPaymentTest(Scenario):
    def check(self, linked, how):
        self.pay(how)
        self.assert_totals(20000, 0)
        self.start(linked)
        message = self.close()
        # Issue #58: "é o mesmo trabalho" mantém valor, data prevista e situação; o turno só ganha o vínculo e o tempo.
        self.assertEqual(message, 'Turno encerrado e ligado ao trabalho que já existia: R$ 200,00 da Buffet fictício, recebido em 04/12. '
                                  'Valor, data prevista e situação ficaram iguais; nada novo foi lançado.')
        self.assert_one_received_entry()
        with self.store.connection() as db:
            links = [tuple(r) for r in db.execute('SELECT agenda_id FROM shift_agenda')]
        self.assertEqual(links, [])  # local de valor fixo: o turno nunca fica ligado à agenda (issue #45)
        self.open_store()
        self.assert_one_received_entry()

    def test_a_shift_linked_to_the_paid_job_reuses_the_received_entry(self):
        self.check(linked=True, how='central')

    def test_b_shift_without_link_reuses_the_received_entry(self):
        self.check(linked=False, how='central')

    def test_a_payment_confirmed_in_the_chat_then_linked_shift(self):
        self.check(linked=True, how='chat')

    def test_b_payment_confirmed_in_the_chat_then_shift_without_link(self):
        self.check(linked=False, how='chat')

    def test_payment_confirmed_while_the_shift_is_open_is_not_counted_again(self):
        for linked in (True, False):
            with self.subTest(linked=linked):
                self.restart()
                self.start(linked)
                self.pay(day=WORK)
                self.close()
                self.assert_one_received_entry(paid_on=WORK)

    def test_job_concluded_when_the_store_opened_also_waits_for_the_shift(self):
        entry = self.entry()
        with self.store.connection() as db:  # base antiga: recebido sem a agenda ter acompanhado
            db.execute("UPDATE ledger SET status='received', received_on=? WHERE id=?", (PAID, entry['id']))
        self.open_store()
        self.assertEqual(self.job()['state'], 'worked')
        self.start(linked=False)
        self.close()
        self.assert_one_received_entry()

    def test_old_base_with_two_jobs_on_the_same_entry_still_counts_once(self):
        with self.store.connection() as db:
            payload = db.execute('SELECT payload FROM agenda WHERE id=?', (self.job_id,)).fetchone()[0]
            db.execute("INSERT INTO agenda VALUES('agenda-duplicada',?,0)", (payload,))
        self.pay()
        self.assertEqual([job['state'] for job in self.store.snapshot()['schedule']], ['worked', 'worked'])
        self.start(linked=False)
        self.close()
        self.assert_one_received_entry()

    def test_c_different_amount_asks_and_keeps_the_received_or_adds_a_new_job(self):
        # Issue #58: turno de R$ 250 no dia do trabalho já recebido (R$ 200). Sem resposta, a pergunta volta e nada muda; "Sim" mantém
        # os R$ 200 recebidos e só liga o turno; "Não" registra um trabalho novo de R$ 250 a receber.
        for same_job, expected in ((True, [('received', 20000, True)]), (False, [('pending', 25000, True), ('received', 20000, False)])):
            with self.subTest(same_job=same_job):
                self.restart()
                self.pay()
                self.start(linked=False, amount='250')
                closing = self.closing()
                before = self.tables()
                with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 200,00 da Buffet fictício para 05/12\. É o mesmo trabalho\?$'):
                    self.store.apply(closing)
                self.assertEqual(self.tables(), before)
                self.assertEqual(self.store.snapshot()['active_shift']['status'], 'open')
                answer(self.store, closing, same_job=same_job)
                rows = sorted((r['status'], r['amount_cents'], bool(r['shift_id'])) for r in self.store.snapshot()['ledger'])
                self.assertEqual(rows, expected)
                self.assert_totals(20000, 25000 if same_job is False else 0)

    def test_shift_goes_first_to_the_job_still_waiting_and_then_to_the_paid_one(self):
        self.pay()
        other = self.book('segundo-trabalho', amount='150')
        self.start(linked=False, amount='150', time='08:00')
        self.close('12:00', entry=self.job(other)['entry_id'])  # há dois lançamentos no dia: a resposta diz qual é o mesmo trabalho
        state = self.store.snapshot()
        rows = {r['id']: (r['status'], r['amount_cents'], bool(r['shift_id'])) for r in state['ledger']}
        self.assertEqual(rows, {self.job(other)['entry_id']: ('pending', 15000, True), self.job()['entry_id']: ('received', 20000, False)})
        self.assertEqual(self.job(other)['state'], 'worked')
        self.assert_totals(20000, 15000)
        self.start(linked=False, time='13:00')
        self.close('18:00', entry=self.job()['entry_id'])
        state = self.store.snapshot()
        rows = {r['id']: (r['status'], r['amount_cents'], bool(r['shift_id'])) for r in state['ledger']}
        self.assertEqual(rows, {self.job(other)['entry_id']: ('pending', 15000, True), self.job()['entry_id']: ('received', 20000, True)})
        self.assert_totals(20000, 15000)

    def test_job_registered_in_the_central_and_paid_later_is_not_an_early_payment(self):
        job = self.job()
        self.clock.return_value = WORK
        self.store.command({'entity': 'agenda', 'action': 'complete', 'id': job['id'], 'revision': job['revision'], 'amount': '200',
                            'date': DUE, 'request_key': 'registrar-ganhos'})
        entry = self.entry()
        self.assertEqual(entry['status'], 'pending')
        self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': WORK, 'request_key': 'receber-depois'})
        registered = self.entry()
        before = self.tables()
        self.refused_link(amount='250')
        self.store.discard(next(p['id'] for p in self.store.snapshot()['pending_proposals']))
        self.assertEqual({k: v for k, v in self.tables().items() if k != 'proposals'}, {k: v for k, v in before.items() if k != 'proposals'})
        # Issue #58: um turno do mesmo local e dia pergunta se é o mesmo trabalho; "Sim" mantém o recebido (R$ 200) e só liga o turno.
        self.start(linked=False, amount='250')
        with self.assertRaisesRegex(ValueError, 'É o mesmo trabalho'):
            self.close(same_job=None)
        self.assertEqual(self.entry(), registered)
        self.close()
        rows = self.store.snapshot()['ledger']
        self.assertEqual([(r['id'], r['status'], r['amount_cents'], bool(r['shift_id'])) for r in rows], [(registered['id'], 'received', 20000, True)])


class UndoAroundEarlyPaymentTest(Scenario):
    def undo(self, event, key='desfazer'):
        return self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': key})

    def test_undoing_the_payment_before_the_close_leaves_one_amount_to_receive(self):
        event = self.pay()
        self.start(linked=True)
        self.undo(event)
        self.assertEqual((self.job()['state'], self.entry()['status']), ('confirmed', 'scheduled'))
        message = self.close()
        self.assertIn('a receber, previsto para 10/12', message)
        state = self.store.snapshot()
        # "Sim" mantém valor e data prevista (10/12); o programado passa a "a receber", porque o trabalho aconteceu.
        self.assertEqual([(r['status'], r['amount_cents'], r['due_on'], bool(r['shift_id'])) for r in state['ledger']], [('pending', 20000, DUE, True)])
        self.assertEqual((self.job()['state'], self.job()['entry_id']), ('worked', state['ledger'][0]['id']))
        self.assert_totals(0, 20000)

    def test_undoing_the_payment_after_the_close_is_refused(self):
        for linked in (True, False):
            with self.subTest(linked=linked):
                self.restart()
                event = self.pay()
                self.start(linked)
                self.close()
                before = self.tables()
                # Bateria 4 do PR #47: o trabalho mudou depois do pagamento (o encerramento); a recusa diz isso.
                with self.assertRaisesRegex(ValueError, 'recebeu outra alteração|Este trabalho mudou depois desta ação'):
                    self.undo(event)
                self.assertEqual(self.tables(), before)
                self.assert_one_received_entry()

    def test_central_does_not_register_the_paid_job_again(self):
        self.pay()
        self.clock.return_value = WORK
        other = self.book('outra-agenda', amount=None)
        before = self.tables()
        job = self.job()
        attempts = [({'id': job['id'], 'revision': job['revision'], 'action': 'complete', 'amount': '200', 'date': DUE}, r'já está registrado: R\$ 200,00, recebido'),
                    ({'id': job['id'], 'revision': job['revision'], 'action': 'cancel'}, 'já foi concluído'),
                    ({'id': other, 'revision': self.job(other)['revision'], 'action': 'complete', 'amount': '200', 'date': DUE}, r'^Já existe R\$ 200,00 da Buffet fictício para 05/12\. É o mesmo trabalho\?$')]
        for index, (attempt, reason) in enumerate(attempts):
            with self.subTest(attempt['action'], agenda='paga' if attempt['id'] == job['id'] else 'outra'):
                with self.assertRaisesRegex(ValueError, reason):
                    self.store.command({'entity': 'agenda', 'request_key': f'central-{index}', **attempt})
                self.assertEqual(self.tables(), before)
        self.assertEqual([(r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger']], [('received', 20000)])
        self.assert_totals(20000, 0)

    def test_e_undo_of_a_confirmation_is_refused_after_the_entry_changed(self):
        changes = {'valor': {'action': 'edit', 'amount': '250'},
                   'previsão': {'action': 'reschedule', 'date': '2026-12-12'},
                   'nota': {'action': 'notes', 'notes': 'combinado por mensagem'},
                   'recebimento': {'action': 'receive', 'date': BOOKED}}
        for name, change in changes.items():
            with self.subTest(name):
                self.restart()
                idea = self.book('possibilidade', amount=None, state='possible', day='2026-12-08')
                self.assertNotIn('entry_id', self.job(idea))
                self.assert_totals(0, 20000)
                confirmed = self.store.command({'entity': 'agenda', 'action': 'confirm', 'id': idea, 'revision': self.job(idea)['revision'],
                                                'amount': '300', 'payment_date': DUE, 'request_key': 'confirmar'})
                created = self.entry(idea)
                self.assertEqual((created['status'], created['amount_cents'], created['revision']), ('scheduled', 30000, 0))
                self.assert_totals(0, 50000)
                self.store.command({'id': created['id'], 'revision': 0, 'request_key': 'outra-acao', **change})
                updated, job, before = self.entry(idea), self.job(idea), self.tables()
                self.assertEqual(updated['revision'], 1)
                with self.assertRaisesRegex(ValueError, 'já mudou|recebeu outra alteração'):
                    self.undo(confirmed)
                self.assertEqual(self.tables(), before)
                self.assertEqual((self.entry(idea), self.job(idea)), (updated, job))
                self.assertNotEqual(updated['status'], 'cancelled')
                self.assertEqual(sum(sum(pair) for pair in self.totals()['metas gerais']), 45000 if name == 'valor' else 50000)
                self.assertEqual(self.job(idea)['state'], 'worked' if name == 'recebimento' else 'confirmed')


class CancelThroughTheEntryTest(Scenario):
    def test_d_cancelled_entry_and_job_stay_coherent_after_reopening(self):
        self.assert_totals(0, 20000)
        entry = self.entry()
        self.store.command({'action': 'cancel', 'id': entry['id'], 'revision': entry['revision'], 'request_key': 'cancelar-lancamento'})
        for reopened in (False, True, True):
            with self.subTest(reopened=reopened):
                before = self.tables()
                if reopened:
                    self.open_store()
                    self.assertEqual(self.tables(), before)
                state = self.store.snapshot()
                self.assertEqual([(j['state'], j['entry_id']) for j in state['schedule']], [('cancelled', entry['id'])])
                self.assertEqual([(r['id'], r['status'], r['amount_cents']) for r in state['ledger']], [(entry['id'], 'cancelled', 20000)])
                self.assertEqual((state['mapped_cents'], state['due']), (0, []))
                self.assert_totals(0, 0)
                report = self.store.report({'from': '2026-12-01', 'to': '2026-12-31'})['totals']
                self.assertEqual((report['mapped_cents'], report['received_cents'], report['pending_cents'], report['scheduled_cents']), (0, 0, 0, 0))
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM action_events WHERE request_key LIKE 'reconcile:%'").fetchone()[0], 0)
        # O trabalho cancelado não volta a receber um turno: o que for feito no dia gera o próprio lançamento.
        self.start(linked=False)
        self.close()
        state = self.store.snapshot()
        self.assertEqual(sorted((r['status'], r['amount_cents']) for r in state['ledger']), [('cancelled', 20000), ('pending', 20000)])
        self.assertEqual(self.job()['state'], 'cancelled')
        self.assert_totals(0, 20000)


class CancelAfterEarlyPaymentTest(Scenario):
    """Lançamento cancelado cancela a agenda, também quando ela só constava concluída pelo pagamento antecipado."""

    def cancel_entry(self, key='cancelar-recebido'):
        entry = self.entry()
        return self.store.command({'action': 'cancel', 'id': entry['id'], 'revision': entry['revision'], 'request_key': key})

    def test_cancelling_the_received_entry_cancels_the_job_and_undo_restores_both(self):
        self.pay()
        event = self.cancel_entry()
        self.assertEqual((self.job()['state'], self.entry()['status']), ('cancelled', 'cancelled'))
        self.assert_totals(0, 0)
        before = self.tables()
        self.open_store()
        self.assertEqual(self.tables(), before)
        self.assertEqual(self.job()['state'], 'cancelled')
        self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'desfazer-cancelamento'})
        self.assertEqual((self.job()['state'], self.entry()['status'], self.entry()['received_on']), ('worked', 'received', PAID))
        self.assert_totals(20000, 0)
        # De volta ao estado de pago antes: o turno do dia ainda reaproveita o lançamento recebido.
        self.start(linked=True)
        self.close()
        self.assert_one_received_entry()

    def test_cancelled_job_no_longer_receives_the_shift_of_the_day(self):
        self.pay()
        self.cancel_entry()
        self.refused_link()
        self.store.discard(next(p['id'] for p in self.store.snapshot()['pending_proposals']))
        self.start(linked=False)
        self.close()
        state = self.store.snapshot()
        self.assertEqual(sorted((r['status'], r['amount_cents'], bool(r['shift_id'])) for r in state['ledger']),
                         [('cancelled', 20000, False), ('pending', 20000, True)])
        self.assertEqual(self.job()['state'], 'cancelled')
        self.assert_totals(0, 20000)

    def test_job_worked_through_the_shift_is_not_cancelled_with_the_entry(self):
        """Depois do turno, quem concluiu a agenda foi o trabalho: cancelar o registro não desfaz o trabalho feito."""
        self.pay()
        self.start(linked=True)
        self.close()
        self.cancel_entry()
        self.assertEqual((self.job()['state'], self.entry()['status']), ('worked', 'cancelled'))

    def test_base_left_with_a_paid_job_on_a_cancelled_entry_is_reconciled_once(self):
        self.pay()
        entry = self.entry()
        with self.store.connection() as db:  # estado deixado pela versão anterior: lançamento cancelado, agenda ainda concluída
            db.execute("UPDATE entry_versions SET status_override='cancelled', revision=revision+1 WHERE entry_id=?", (entry['id'],))
        self.assertEqual((self.job()['state'], self.entry()['status']), ('worked', 'cancelled'))
        for _ in range(2):
            self.open_store()
            self.assertEqual(self.job()['state'], 'cancelled')
            with self.store.connection() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM action_events WHERE request_key LIKE 'reconcile:%'").fetchone()[0], 1)


class PaidJobStillWaitsForTheShiftTest(Scenario):
    """A tela precisa saber que o trabalho já pago ainda espera o turno, e o turno aberto com valor errado precisa de saída."""

    def awaiting(self):
        return [(job['state'], job['awaiting_shift']) for job in self.store.snapshot()['schedule']]

    def test_snapshot_marks_only_the_job_paid_before_the_work(self):
        self.book('possibilidade', amount=None, state='possible', day='2026-12-08')
        self.assertEqual(sorted(self.awaiting()), [('confirmed', False), ('possible', False)])
        event = self.pay()
        self.assertEqual(sorted(self.awaiting()), [('possible', False), ('worked', True)])
        self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'desfazer'})
        self.assertEqual(sorted(self.awaiting()), [('confirmed', False), ('possible', False)])
        self.pay(how='chat')
        self.assertTrue(self.job()['awaiting_shift'])
        self.start(linked=True)
        self.assertTrue(self.job()['awaiting_shift'])
        self.close()
        self.assertEqual((self.job()['state'], self.job()['awaiting_shift']), ('worked', False))

    def test_cancelled_or_centrally_registered_jobs_do_not_wait_for_a_shift(self):
        self.pay()
        entry = self.entry()
        self.store.command({'action': 'cancel', 'id': entry['id'], 'revision': entry['revision'], 'request_key': 'cancelar'})
        self.assertEqual(self.awaiting(), [('cancelled', False)])
        self.restart()
        job = self.job()
        self.clock.return_value = WORK
        self.store.command({'entity': 'agenda', 'action': 'complete', 'id': job['id'], 'revision': job['revision'], 'amount': '200',
                            'date': DUE, 'request_key': 'registrar-ganhos'})
        entry = self.entry()
        self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': WORK, 'request_key': 'receber-depois'})
        self.assertEqual(self.awaiting(), [('worked', False)])

    def test_open_shift_with_another_agreed_amount_keeps_the_received_value(self):
        # Issue #58: o turno aberto com R$ 150 (o padrão do local) e o trabalho já recebido de R$ 200. "Sim" mantém os R$ 200.
        self.pay()
        self.start(linked=False, amount='')
        self.assertEqual(self.store.snapshot()['active_shift']['fixed_cents'], 15000)
        message = self.close()
        self.assertIn('R$ 200,00 da Buffet fictício, recebido em 04/12', message)
        self.assertEqual([(r['status'], r['amount_cents'], bool(r['shift_id'])) for r in self.store.snapshot()['ledger']], [('received', 20000, True)])
        self.assert_totals(20000, 0)

    def test_agreed_amount_at_closing_counts_for_a_new_job(self):
        # Sem lançamento no dia, o valor combinado corrigido no encerramento vale para o lançamento novo: R$ 180.
        with self.store.connection() as db:
            entry = self.job()['entry_id']
        job = self.job()
        self.store.command({'entity': 'agenda', 'action': 'cancel', 'id': job['id'], 'revision': job['revision'], 'request_key': 'sem-agenda'})
        self.start(linked=False, amount='150')
        self.store.apply(self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': ASKED, 'agreed_amount': '180,00'}))
        rows = [(r['status'], r['amount_cents'], r['due_on'], bool(r['shift_id'])) for r in self.store.snapshot()['ledger'] if r['id'] != entry]
        self.assertEqual(rows, [('pending', 18000, ASKED, True)])

    def test_agreed_amount_at_closing_is_refused_when_invalid_or_for_hourly_shifts(self):
        self.start(linked=True, amount='150')
        before = self.tables()
        for value in ('abc', '-5', '0'):
            with self.subTest(value=value):
                proposal = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': ASKED, 'agreed_amount': value})
                with self.assertRaises(ValueError):
                    self.store.apply(proposal)
                self.store.discard(proposal)
                self.assertEqual({k: v for k, v in self.tables().items() if k != 'proposals'}, {k: v for k, v in before.items() if k != 'proposals'})
        self.restart()
        self.clock.return_value = WORK
        hourly = self.store.add_workplace({'name': 'Bar fictício', 'mode': 'hourly', 'amount': '30'})
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': hourly}))
        before = self.tables()
        proposal = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': ASKED, 'agreed_amount': '200'})
        with self.assertRaisesRegex(ValueError, 'valor combinado'):
            self.store.apply(proposal)
        self.store.discard(proposal)
        self.assertEqual({k: v for k, v in self.tables().items() if k != 'proposals'}, {k: v for k, v in before.items() if k != 'proposals'})
        self.assertEqual(self.store.snapshot()['active_shift']['status'], 'open')


class ManualEntryForThePaidJobTest(Scenario):
    """Registrar à mão o trabalho que já foi pago antes criava um segundo valor nas metas, sem aviso."""

    def register(self, kind='pending', **changes):
        self.clock.return_value = WORK
        payload = {'kind': kind, 'source': 'Buffet fictício', 'label': 'Trabalho feito', 'date': ASKED if kind == 'pending' else WORK,
                   'work_date': WORK, 'amounts': ['200'], 'income_category': 'freelance', **changes}
        return self.store.proposal(payload)

    def test_manual_or_chat_entry_for_the_paid_job_asks_if_it_is_the_same_job(self):
        # Issue #58: o mesmo cliente e dia já tem R$ 200 recebidos. Sem resposta, nada é gravado; "Sim" não lança nada; "Não" lança.
        self.pay()
        for kind in ('pending', 'payment'):
            with self.subTest(kind=kind):
                proposal = self.register(kind)
                before = self.tables()
                with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 200,00 da Buffet fictício para 05/12\. É o mesmo trabalho\?$'):
                    self.store.apply(proposal)
                self.assertEqual(self.tables(), before)
                self.assertIn('nada novo foi lançado', answer(self.store, proposal, same_job=True))
        self.assertEqual([(r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger']], [('received', 20000)])
        self.assert_totals(20000, 0)
        answer(self.store, self.register('pending', label='Outro trabalho do dia'), same_job=False)
        self.assertEqual(sorted((r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger']), [('pending', 20000), ('received', 20000)])
        self.assert_totals(20000, 20000)

    def test_other_places_days_and_income_types_are_not_affected(self):
        self.pay()
        self.store.apply(self.register(source='Outro local fictício', label='Outro local'))
        self.store.apply(self.register(work_date='2026-12-04', label='Outro dia'))
        self.store.apply(self.register(income_category='project', label='Projeto'))
        self.store.apply(self.register('scheduled', date=ASKED, work_date='2026-12-09', label='Outro agendado'))
        self.assertEqual(len(self.store.snapshot()['ledger']), 5)

    def test_after_the_shift_another_job_of_the_day_can_be_registered(self):
        self.pay()
        self.start(linked=True)
        self.close()
        answer(self.store, self.register(amounts=['80'], label='Segundo trabalho do dia'), same_job=False)  # "Não": outro trabalho
        self.assertEqual(sorted((r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger']), [('pending', 8000), ('received', 20000)])
        self.assert_totals(20000, 8000)

    def test_job_without_early_payment_is_still_linked_to_the_manual_entry(self):
        other = self.book('sem-valor', amount=None, day='2026-12-08')
        self.clock.return_value = '2026-12-08'
        self.store.apply(self.register(amounts=['90'], work_date='2026-12-08', label='Sem pagamento antecipado'))
        created = next(r for r in self.store.snapshot()['ledger'] if r['label'] == 'Sem pagamento antecipado')
        self.assertEqual((self.job(other)['state'], self.job(other)['entry_id']), ('worked', created['id']))


class PlaceTypedWithAnotherCaseTest(Scenario):
    """A origem é texto livre no formulário: 'buffet fictício' é o mesmo local cadastrado como 'Buffet fictício'."""

    TYPED = ('buffet fictício', '  BUFFET FICTICIO ', 'Buffet  Fictício')
    register = ManualEntryForThePaidJobTest.register

    def test_paid_job_asks_whatever_the_case_or_accents_typed(self):
        self.pay()
        for typed in self.TYPED:
            for kind in ('pending', 'payment'):
                with self.subTest(typed=typed, kind=kind):
                    proposal = self.register(kind, source=typed)
                    before = self.tables()
                    with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 200,00 da Buffet fictício para 05/12\. É o mesmo trabalho\?$'):
                        self.store.apply(proposal)
                    self.assertEqual(self.tables(), before)
                    self.store.discard(proposal)
        self.assertEqual([(r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger']], [('received', 20000)])
        self.assert_totals(20000, 0)

    def test_job_without_value_is_linked_and_the_shift_does_not_count_it_again(self):
        for typed in self.TYPED:
            with self.subTest(typed=typed):
                self.restart()
                other = self.book('sem-valor', amount=None, day='2026-12-08')
                self.clock.return_value = '2026-12-08'
                self.store.apply(self.register(source=typed, amounts=['200'], work_date='2026-12-08', label='Sem pagamento antecipado'))
                created = next(r for r in self.store.snapshot()['ledger'] if r['label'] == 'Sem pagamento antecipado')
                # A origem fica com o nome cadastrado do local, como nos lançamentos feitos pela agenda e pelo turno.
                self.assertEqual(created['source'], 'Buffet fictício')
                self.assertEqual((self.job(other)['state'], self.job(other)['entry_id']), ('worked', created['id']))
                # A agenda já está concluída por esse lançamento: o turno por ela não registra o mesmo trabalho outra vez.
                payload = {'kind': 'start', 'date': '2026-12-08', 'start_time': '10:00', 'workplace_id': self.place, 'fixed_amount': '200', 'agenda_id': other}
                with self.assertRaisesRegex(ValueError, 'valor fixo'):
                    self.store.apply(self.store.proposal(payload))
                self.assertEqual([(r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger'] if r['work_on'] == '2026-12-08'], [('pending', 20000)])

    def test_other_sources_keep_what_was_typed(self):
        self.store.apply(self.register(source='buffet fictício 2', work_date='2026-12-09', label='Outro local'))
        self.assertEqual(next(r for r in self.store.snapshot()['ledger'] if r['label'] == 'Outro local')['source'], 'buffet fictício 2')


class CancelledJobDoesNotHideTheConfirmedOneTest(Scenario):
    """Mesmo local e dia: uma agenda concluída cujo lançamento foi cancelado não pode impedir o turno de concluir a confirmada."""

    def test_shift_without_link_concludes_the_confirmed_job(self):
        self.start(linked=True)
        self.close()
        first = self.entry()
        self.store.command({'action': 'cancel', 'id': first['id'], 'revision': first['revision'], 'request_key': 'cancelar-primeiro'})
        self.assertEqual((self.job()['state'], self.entry()['status']), ('worked', 'cancelled'))
        other = self.book('segunda-agenda', amount=None)
        self.start(linked=False, time='16:00')
        self.close('20:00')
        created = next(r for r in self.store.snapshot()['ledger'] if r['status'] != 'cancelled')
        self.assertEqual((self.job(other)['state'], self.job(other)['entry_id']), ('worked', created['id']))
        # A agenda cancelada continua com o lançamento cancelado: nada foi ligado duas vezes.
        self.assertEqual((self.job()['state'], self.job()['entry_id']), ('worked', first['id']))
        self.refused_link(agenda=other, time='21:00')
        self.assert_totals(0, 20000)

    def test_without_a_confirmed_job_the_cancelled_one_is_relinked(self):
        """Cancelar e relançar continua ligando a agenda concluída cujo lançamento foi cancelado."""
        self.start(linked=True)
        self.close()
        first = self.entry()
        self.store.command({'action': 'cancel', 'id': first['id'], 'revision': first['revision'], 'request_key': 'cancelar-primeiro'})
        self.start(linked=False, time='16:00')
        self.close('20:00')
        created = next(r for r in self.store.snapshot()['ledger'] if r['status'] != 'cancelled')
        self.assertEqual((self.job()['state'], self.job()['entry_id']), ('worked', created['id']))
        self.assert_totals(0, 20000)


class DuplicatedJobsOnTheSameEntryTest(Scenario):
    """Base antiga: duas agendas confirmadas apontando para o mesmo lançamento são um destino só."""

    def setUp(self):
        super().setUp()
        with self.store.connection() as db:
            payload = db.execute('SELECT payload FROM agenda WHERE id=?', (self.job_id,)).fetchone()[0]
            db.execute("INSERT INTO agenda VALUES('agenda-duplicada',?,0)", (payload,))

    def jobs(self):
        return sorted((job['state'], job['entry_id']) for job in self.store.snapshot()['schedule'])

    def assert_one_entry_to_receive(self):
        state = self.store.snapshot()
        self.assertEqual([(r['status'], r['amount_cents'], bool(r['shift_id'])) for r in state['ledger']], [('pending', 20000, True)])
        self.assertEqual(self.jobs(), [('worked', state['ledger'][0]['id'])] * 2)
        self.assert_totals(0, 20000)

    def test_shift_reuses_the_scheduled_entry_with_or_without_link(self):
        for linked in (False, True):
            with self.subTest(linked=linked):
                if linked:
                    self.restart()
                self.start(linked)
                self.close()
                self.assert_one_entry_to_receive()
                self.open_store()
                self.assert_one_entry_to_receive()

    def test_payment_undone_before_the_close_still_ends_with_one_entry(self):
        event = self.pay()
        self.start(linked=False)
        self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'desfazer-recebimento'})
        self.close()
        self.assert_one_entry_to_receive()

    def test_cancelling_one_job_in_the_central_cancels_the_other_and_undo_restores_both(self):
        entry = self.entry()
        job = self.job()
        event = self.store.command({'entity': 'agenda', 'action': 'cancel', 'id': job['id'], 'revision': job['revision'], 'request_key': 'cancelar-agenda'})
        self.assertEqual(self.jobs(), [('cancelled', entry['id'])] * 2)
        self.assertEqual(self.entry()['status'], 'cancelled')
        before = self.tables()
        self.open_store()
        self.assertEqual(self.tables(), before)
        self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'desfazer-cancelamento'})
        self.assertEqual(self.jobs(), [('confirmed', entry['id'])] * 2)
        self.assertEqual(self.entry()['status'], 'scheduled')
        self.assert_totals(0, 20000)

    def test_manual_entry_links_both_jobs_and_undo_restores_both(self):
        with self.store.connection() as db:  # agendas sem valor combinado: o registro manual é o caminho previsto
            for row in db.execute('SELECT id,payload FROM agenda').fetchall():
                payload = {k: v for k, v in json.loads(row['payload']).items() if k not in ('agreed_cents', 'due_on')}
                db.execute('UPDATE agenda SET payload=? WHERE id=?', (json.dumps(payload), row['id']))
        scheduled = self.entry()
        self.store.command({'action': 'cancel', 'id': scheduled['id'], 'revision': scheduled['revision'], 'request_key': 'limpar'})
        with self.store.connection() as db:
            for row in db.execute('SELECT id,payload FROM agenda').fetchall():
                db.execute('UPDATE agenda SET payload=? WHERE id=?', (json.dumps({**json.loads(row['payload']), 'state': 'confirmed'}), row['id']))
        self.clock.return_value = WORK
        proposal = self.store.proposal({'kind': 'pending', 'source': 'Buffet fictício', 'label': 'Trabalho feito', 'date': ASKED, 'work_date': WORK,
                                        'amounts': ['90'], 'income_category': 'freelance'})
        self.store.apply(proposal)
        created = next(r for r in self.store.snapshot()['ledger'] if r['label'] == 'Trabalho feito')
        self.assertEqual(self.jobs(), [('worked', created['id'])] * 2)
        with self.store.connection() as db:
            event = db.execute('SELECT id FROM action_events WHERE request_key=?', (proposal,)).fetchone()['id']
        self.store.command({'action': 'undo', 'event_id': event, 'request_key': 'desfazer-registro'})
        self.assertEqual(self.jobs(), [('confirmed', scheduled['id'])] * 2)


class TwoPaidJobsOnTheSameDayTest(Scenario):
    """Dois trabalhos diferentes do mesmo local e dia, ambos pagos antes: o turno sem vínculo vai para o de valor igual."""

    def pay_both(self, second='150'):
        self.other = self.book('segundo-trabalho', amount=second)
        self.clock.return_value = PAID
        for index, ident in enumerate((self.job_id, self.other)):
            entry = self.entry(ident)
            self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': PAID, 'request_key': f'receber-{index}'})
        self.assert_totals(20000 + money_cents(second), 0)

    def rows(self):
        return sorted((r['status'], r['amount_cents'], bool(r['shift_id'])) for r in self.store.snapshot()['ledger'])

    def test_each_shift_goes_to_the_paid_job_the_answer_names(self):
        # Issue #58: dois trabalhos pagos antes no mesmo dia (R$ 200 e R$ 150). Cada turno pergunta; a resposta diz qual é o mesmo
        # trabalho, e o recebido fica como está (soma conferida: R$ 350 recebidos, nada a receber).
        self.pay_both()
        self.start(linked=False, amount='200', time='08:00')
        card = self.closing('12:00')
        with self.assertRaisesRegex(ValueError, r'^Já existem 2 lançamentos da Buffet fictício para 05/12\. Algum deles é o mesmo trabalho\?$'):
            self.store.apply(card)
        asked = question(lambda: self.store.apply(card))
        self.assertEqual(sorted(c['amount_cents'] for c in asked['candidates']), [15000, 20000])  # a pergunta mostra os dois
        with self.assertRaisesRegex(ValueError, 'mesmo trabalho'):
            self.store.apply(card, same_job=True, same_job_token=asked['token'])  # "Sim" sem dizer qual dos dois: a pergunta volta
        self.assertIn('recebido em 04/12', answer(self.store, card, same_job=True, same_job_entry=self.entry()['id']))
        self.assertEqual(self.rows(), [('received', 15000, False), ('received', 20000, True)])
        self.assertEqual((self.job()['awaiting_shift'], self.job(self.other)['awaiting_shift']), (False, True))
        self.start(linked=False, amount='150', time='13:00')
        self.close('18:00', entry=self.entry(self.other)['id'])
        self.assertEqual(self.rows(), [('received', 15000, True), ('received', 20000, True)])
        self.assert_totals(35000, 0)

    def test_a_shift_that_is_another_job_adds_one_entry(self):
        self.pay_both()
        self.start(linked=False, amount='100')
        self.close(same_job=False)
        self.assertEqual(self.rows(), [('pending', 10000, True), ('received', 15000, False), ('received', 20000, False)])
        self.assert_totals(35000, 10000)


def money_cents(text):
    return int(text) * 100


class UndoAfterTheShiftClosedTest(Scenario):
    """Cancelar, encerrar o turno e desfazer o cancelamento dentro dos 10 s não pode contar o trabalho duas vezes."""

    def check(self, through, linked):
        self.start(linked)
        if through == 'lançamento':
            entry = self.entry()
            event = self.store.command({'action': 'cancel', 'id': entry['id'], 'revision': entry['revision'], 'request_key': 'cancelar'})
        else:
            job = self.job()
            event = self.store.command({'entity': 'agenda', 'action': 'cancel', 'id': job['id'], 'revision': job['revision'], 'request_key': 'cancelar'})
        self.assertEqual((self.job()['state'], self.entry()['status']), ('cancelled', 'cancelled'))
        self.close()
        before = self.tables()
        with self.assertRaisesRegex(ValueError, 'outro lançamento deste local nesta data'):
            self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'desfazer'})
        self.assertEqual(self.tables(), before)
        state = self.store.snapshot()
        self.assertEqual(sorted((r['status'], r['amount_cents'], bool(r['shift_id'])) for r in state['ledger']), [('cancelled', 20000, False), ('pending', 20000, True)])
        self.assertEqual(self.job()['state'], 'cancelled')
        self.assert_totals(0, 20000)

    def test_undo_is_refused_when_the_shift_already_created_the_entry(self):
        for through in ('lançamento', 'agenda'):
            for linked in (False, True):
                with self.subTest(through=through, linked=linked):
                    self.restart()
                    self.check(through, linked)

    def test_undo_still_works_while_no_other_entry_was_registered(self):
        for through in ('lançamento', 'agenda'):
            with self.subTest(through=through):
                self.restart()
                self.start(linked=False)
                target = self.entry() if through == 'lançamento' else self.job()
                event = self.store.command({'action': 'cancel', 'id': target['id'], 'revision': target['revision'], 'request_key': 'cancelar',
                                            **({'entity': 'agenda'} if through == 'agenda' else {})})
                self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'desfazer'})
                self.assertEqual((self.job()['state'], self.entry()['status']), ('confirmed', 'scheduled'))
                self.close()
                state = self.store.snapshot()
                self.assertEqual([(r['status'], r['amount_cents'], bool(r['shift_id'])) for r in state['ledger']], [('pending', 20000, True)])
                self.assert_totals(0, 20000)

    def test_entry_of_another_place_or_day_does_not_block_the_undo(self):
        entry = self.entry()
        event = self.store.command({'action': 'cancel', 'id': entry['id'], 'revision': entry['revision'], 'request_key': 'cancelar'})
        for index, changes in enumerate(({'source': 'Outro local fictício'}, {'work_date': '2026-12-06'})):
            self.store.apply(self.store.proposal({'kind': 'pending', 'source': 'Buffet fictício', 'label': f'Outro {index}', 'date': ASKED, 'work_date': WORK,
                                                  'amounts': ['50'], 'income_category': 'freelance', **changes}))
        self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'desfazer'})
        self.assertEqual((self.job()['state'], self.entry()['status']), ('confirmed', 'scheduled'))


class PaidAfterTheWorkDayTest(Scenario):
    """Recebido depois do dia do trabalho não é pagamento antecipado: a agenda só fica concluída, sem esperar turno."""

    def test_job_paid_after_its_day_does_not_wait_for_a_shift_nor_block_other_entries(self):
        self.pay(day=DUE)
        self.assertEqual((self.job()['state'], self.job()['awaiting_shift']), ('worked', False))
        self.clock.return_value = ASKED
        for kind in ('pending', 'payment'):
            with self.subTest(kind=kind):
                answer(self.store, self.store.proposal({'kind': kind, 'source': 'Buffet fictício', 'label': 'Hora extra ' + kind,
                                                      'date': ASKED, 'work_date': WORK, 'amounts': ['50'], 'income_category': 'freelance'}), same_job=False)
        self.assertEqual(sorted((r['status'], r['amount_cents']) for r in self.store.snapshot()['ledger']),
                         [('pending', 5000), ('received', 5000), ('received', 20000)])
        self.assertEqual(self.job()['state'], 'worked')

    def test_cancelling_a_payment_made_after_the_day_still_cancels_the_job_it_concluded(self):
        """A agenda só constava concluída por esse recebimento: segue o cancelamento, ao vivo e ao reabrir."""
        self.pay(day=DUE)
        entry = self.entry()
        self.store.command({'action': 'cancel', 'id': entry['id'], 'revision': entry['revision'], 'request_key': 'cancelar'})
        live = self.job()['state']
        self.open_store()
        self.assertEqual((live, self.job()['state'], self.job()['awaiting_shift']), ('cancelled', 'cancelled', False))


class EarlyPaymentHttpTest(Scenario):
    def setUp(self):
        super().setUp()
        root = Path(self.tmp.name)
        (root / 'config.json').write_text(json.dumps(CONFIG))
        password = 'senha-ficticia-apenas-teste'
        salt = bytes(range(16))
        (root / 'owner-auth.json').write_text(json.dumps({'salt': salt.hex(), 'iterations': 600000,
            'password_hash': hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600000).hex()}))
        self.app = CloudApplication(root, 'https://example.test')
        self.store = self.app.server.store
        self.cookie = ''
        login = self.http('/entrar', {'password': password})
        cookie = SimpleCookie()
        cookie.load(login['headers']['Set-Cookie'])
        self.cookie = SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value

    def http(self, path, payload):
        body = json.dumps(payload).encode()
        result = {}
        env = {'PATH_INFO': path, 'REQUEST_METHOD': 'POST', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https',
               'HTTP_COOKIE': self.cookie, 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
               'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': '127.0.0.1'}

        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))
        result['body'] = json.loads(b''.join(self.app(env, start)))
        return result

    def act(self, key, **payload):
        """Mesmo caminho da tela: prepara o lançamento e confirma."""
        proposed = self.http('/api/propose', {**payload, 'request_key': key})
        self.assertEqual(proposed['status'], 200)
        return self.http('/api/apply', {'id': proposed['body']['id'], 'revision': 0})

    def test_screen_flow_ends_with_one_received_entry_or_a_clear_refusal(self):
        entry = self.entry()
        self.clock.return_value = PAID
        paid = self.http('/api/action', {'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': PAID, 'request_key': 'receber'})
        self.assertEqual((paid['status'], paid['body']['state']['schedule'][0]['state']), (200, 'worked'))
        self.clock.return_value = WORK
        linked = self.act('iniciar-pela-agenda', kind='start', date=WORK, start_time='10:00', workplace_id=self.place, fixed_amount='250', agenda_id=self.job_id)
        self.assertEqual(linked['status'], 400)  # valor fixo não usa turno pela agenda (issue #45)
        started = self.act('iniciar', kind='start', date=WORK, start_time='10:00', workplace_id=self.place, fixed_amount='250')
        self.assertEqual(started['status'], 400)  # turno só por hora: o botão geral também recusa o valor fixo
        legacy_fixed_shift(self.store, self.place, WORK, '10:00', 25000)  # turno aberto por uma versão anterior
        before = self.tables()
        # Issue #58, pela API: sem a resposta, 400 com a pergunta e o lançamento existente; nada muda.
        asked = self.act('encerrar', kind='close', date=WORK, end_time='15:00', payment_date=ASKED)
        self.assertEqual(asked['status'], 400)
        self.assertEqual(asked['body']['error'], 'Já existe R$ 200,00 da Buffet fictício para 05/12. É o mesmo trabalho?')
        question = asked['body']['question']
        self.assertEqual((question['entry_id'], question['amount_cents'], question['status'], question['received_on']), (entry['id'], 20000, 'received', PAID))
        after = self.tables()
        for table in ('ledger', 'shifts', 'agenda', 'entry_versions', 'action_events', 'shift_agenda', 'shift_settlements', 'job_dates'):
            self.assertEqual(after[table], before[table], table)
        card = next(p['id'] for p in self.store.snapshot()['pending_proposals'] if p['kind'] == 'close')
        wrong = self.http('/api/apply', {'id': card, 'revision': 0, 'same_job': 'sim'})
        self.assertEqual((wrong['status'], wrong['body']['error']), (400, 'Responda se é o mesmo trabalho.'))
        # Resposta sem a prova da pergunta, ou com uma prova inventada: a pergunta volta e nada muda.
        unproven = self.http('/api/apply', {'id': card, 'revision': 0, 'same_job': True, 'same_job_entry': question['entry_id']})
        forged = self.http('/api/apply', {'id': card, 'revision': 0, 'same_job': True, 'same_job_entry': question['entry_id'], 'same_job_token': 'f' * 40})
        self.assertEqual((unproven['status'], unproven['body']['question']['stale']), (400, False))
        self.assertEqual((forged['status'], forged['body']['question']['stale']), (400, True))
        self.assertEqual(self.tables()['ledger'], before['ledger'])
        closed = self.http('/api/apply', {'id': card, 'revision': 0, 'same_job': True, 'same_job_entry': question['entry_id'], 'same_job_token': question['token']})
        self.assertEqual(closed['status'], 200)
        self.assertEqual(closed['body']['message'], 'Turno encerrado e ligado ao trabalho que já existia: R$ 200,00 da Buffet fictício, recebido em 04/12. '
                                                    'Valor, data prevista e situação ficaram iguais; nada novo foi lançado.')
        state = closed['body']['state']
        self.assertEqual([(r['status'], r['amount_cents'], r['due_on']) for r in state['ledger']], [('received', 20000, DUE)])
        self.assertEqual((state['received_cents'], state['pending_cents']), (20000, 0))
        self.assertIn('event_id', closed['body'])  # o encerramento pode ser desfeito por 10 segundos

if __name__ == '__main__':
    unittest.main()
