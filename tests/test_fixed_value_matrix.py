"""Issue #45, de ponta a ponta no servidor: matriz de estados do trabalho × antes, no dia e depois do dia.

Estados: valor fixo com e sem lançamento, por hora com e sem lançamento, pago antes do trabalho, turno de valor fixo aberto pela
agenda na versão anterior (o caso real do dono) e troca da forma do cliente com trabalhos já lançados. Para cada um, a forma do
trabalho (``pay_mode``, regra única do servidor), o turno pela agenda (permitido só por hora e só no dia), a lista "Esperando você"
e os lançamentos (valor, situação e data prevista) são conferidos. Os valores esperados foram somados à mão. Dados fictícios.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from domain import Store, money
from same_job_answer import answer, command, legacy_fixed_shift, question

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 500000})
BOOK, BEFORE, WORK, AFTER, DUE, PAID = '2026-12-05', '2026-12-09', '2026-12-10', '2026-12-11', '2026-12-15', '2026-12-08'
PHASES = {'antes': BEFORE, 'no dia': WORK, 'depois': AFTER}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        clock = patch('domain.today', return_value=BOOK)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.fixed = self.store.add_workplace({'name': 'Central Fixa', 'mode': 'fixed', 'amount': '250'})
        self.hourly = self.store.add_workplace({'name': 'Bar Hora', 'mode': 'hourly', 'amount': '30'})
        self.keys = 0

    def key(self, name):
        self.keys += 1
        return f'{name}-{self.keys}'

    def book(self, place, amount=None, day=WORK):
        known = {job['id'] for job in self.store.snapshot()['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': self.key('agendar'), 'state': 'confirmed', 'workplace_id': place,
                            'date': day, **({'amount': amount, 'payment_date': DUE} if amount else {})})
        return next(job['id'] for job in self.store.snapshot()['schedule'] if job['id'] not in known)

    def job(self, ident):
        return next(job for job in self.store.snapshot()['schedule'] if job['id'] == ident)

    def ledger(self):
        return sorted((r['source'], r['status'], r['amount_cents'], r['due_on'], r.get('received_on')) for r in self.store.snapshot()['ledger'])

    def start(self, place, agenda=None, day=WORK, fixed=None):
        payload = {'kind': 'start', 'date': day, 'start_time': '10:00', 'workplace_id': place}
        if fixed:
            payload['fixed_amount'] = fixed
        if agenda:
            payload['agenda_id'] = agenda
        return self.store.apply(self.store.proposal(payload))

    def legacy(self, place=None, fixed='250', day=WORK, agenda=None):
        """Turno de valor fixo: o início é recusado (turno só por hora, regra do dono); o turno aberto por uma versão anterior
        continua podendo ser encerrado, e é ele que os testes de encerramento usam."""
        place = place or self.fixed
        with self.assertRaisesRegex(ValueError, 'valor fixo'):
            self.start(place, day=day, fixed=fixed)
        return legacy_fixed_shift(self.store, place, day, '10:00', money(fixed), agenda)

    def close(self, day=WORK, same_job=True, **extra):
        # Issue #58: quando já existe lançamento do mesmo cliente e dia, a resposta "É o mesmo trabalho?" vai junto, com a prova da pergunta.
        return answer(self.store, self.store.proposal({'kind': 'close', 'date': day, 'end_time': '15:00', **extra}), same_job=same_job)

    def refused_start(self, place, agenda, pattern, day=WORK):
        before = self.ledger()
        with self.assertRaisesRegex(ValueError, pattern):
            self.start(place, agenda, day, fixed='250' if place == self.fixed else None)
        self.assertIsNone(self.store.snapshot()['active_shift'])
        self.assertEqual(self.ledger(), before)


class MatrixTest(Base):
    """Cada estado em cada fase: a forma do trabalho, o turno pela agenda e os lançamentos."""

    def build(self, state):
        """Monta o estado; devolve o trabalho da agenda e o lançamento esperado depois de montado."""
        if state == 'fixo com lançamento':
            return self.book(self.fixed, '250'), [('Central Fixa', 'scheduled', 25000, DUE, None)]
        if state == 'fixo sem lançamento':
            return self.book(self.fixed), []
        if state == 'por hora com lançamento':
            return self.book(self.hourly, '180'), [('Bar Hora', 'scheduled', 18000, DUE, None)]
        if state == 'por hora sem lançamento':
            return self.book(self.hourly), []
        if state == 'pago antes':
            job = self.book(self.fixed, '250')
            self.clock.return_value = PAID
            entry = next(r for r in self.store.snapshot()['ledger'])
            self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': PAID, 'request_key': self.key('receber')})
            return job, [('Central Fixa', 'received', 25000, DUE, PAID)]
        if state == 'troca de forma':
            job = self.book(self.fixed, '250')
            self.store.edit_workplace({'request_key': self.key('troca'), 'id': self.fixed, 'mode': 'hourly', 'amount': '20',
                                       'expected': {'mode': 'fixed', 'amount_cents': 25000}})
            return job, [('Central Fixa', 'scheduled', 25000, DUE, None)]
        raise AssertionError(state)

    EXPECTED_MODE = {'fixo com lançamento': 'fixed', 'fixo sem lançamento': 'fixed', 'por hora com lançamento': 'hourly',
                     'por hora sem lançamento': 'hourly', 'pago antes': 'fixed', 'troca de forma': 'fixed'}

    def test_matrix(self):
        for state, mode in self.EXPECTED_MODE.items():
            for phase, day in PHASES.items():
                with self.subTest(estado=state, fase=phase):
                    self.setUp()
                    job, rows = self.build(state)
                    self.clock.return_value = day
                    snap = self.store.snapshot()
                    current = self.job(job)
                    self.assertEqual(current['pay_mode'], mode)
                    self.assertEqual(self.ledger(), rows, 'montar o estado e mudar o dia não mexe em nenhum lançamento')
                    self.assertEqual(snap['due'], [], 'nada vence antes da previsão (15/12)')
                    place = self.hourly if state.startswith('por hora') else self.fixed
                    if mode == 'fixed':
                        # Valor fixo nunca usa turno pela agenda, em nenhum dia (inclusive depois da troca de forma do cliente).
                        self.refused_start(place, job, 'valor fixo', day)
                    elif phase != 'no dia':
                        self.refused_start(place, job, 'Confira o local e a data', day)
                    else:
                        self.start(place, job, day)
                        self.close(day, payment_date=DUE)
                        # Turno começado pelo trabalho da agenda: o lançamento dele é o mesmo trabalho (issue #58). Com lançamento, o
                        # valor e a previsão ficam (R$ 180, 15/12); sem, o turno lança 10h às 15h = 5h × R$ 30,00 = R$ 150,00.
                        expected = 18000 if rows else 15000
                        self.assertEqual(self.ledger(), [('Bar Hora', 'pending', expected, DUE, None)])
                        self.assertEqual(self.job(job)['state'], 'worked')
                    # A previsão chega: o lançamento em aberto aparece em "Esperando você" uma vez só.
                    self.clock.return_value = DUE
                    open_rows = [r for r in self.ledger() if r[1] in ('scheduled', 'pending')]
                    self.assertEqual(len(self.store.snapshot()['due']), len(open_rows))


class ValuesTest(Base):
    """Somas conferidas à mão, com a regra do dono (issue #58): "é o mesmo trabalho" mantém valor, data prevista e situação."""

    def test_fixed_shift_closes_on_the_booked_job_with_its_value_and_forecast(self):
        job = self.book(self.fixed, '250')
        self.clock.return_value = WORK
        self.legacy(fixed='250')  # turno de valor fixo aberto antes da regra "turno só por hora"
        message = self.close()  # "Sim": o lançamento de R$ 250 com previsão 15/12; o programado passa a a receber (decisão de 25/12)
        self.assertEqual(message, 'Turno encerrado e ligado ao trabalho que já existia: R$ 250,00 da Central Fixa, que passou de programado para a receber, '
                                  'previsto para 15/12. Valor e data prevista ficaram iguais; nada novo foi lançado.')
        self.assertEqual(self.ledger(), [('Central Fixa', 'pending', 25000, DUE, None)])
        self.assertEqual(self.job(job)['state'], 'worked')

    def test_hourly_shift_with_commission_rt166(self):
        # RT166 sem valor combinado: R$ 22,00/h; comissão = comandas ÷ 33 desde 13/11/2026. 10h às 15h = 5h × 22 = R$ 110,00; comandas
        # R$ 330 → R$ 10,00. Total R$ 120,00, num lançamento novo.
        job = self.book('rt166')
        self.clock.return_value = WORK
        self.start('rt166', job)
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': WORK}))
        self.close(payment_date=DUE)
        self.assertEqual(self.ledger(), [('RT166', 'pending', 12000, DUE, None)])
        # Com valor combinado na agenda (R$ 180), o turno pela agenda é o mesmo trabalho: os R$ 180 ficam.
        self.setUp()
        job = self.book('rt166', '180')
        self.clock.return_value = WORK
        self.start('rt166', job)
        self.close(payment_date=AFTER)
        self.assertEqual(self.ledger(), [('RT166', 'pending', 18000, DUE, None)])

    def test_paid_before_fixed_job_keeps_the_received_value_and_date(self):
        job = self.book(self.fixed, '250')
        self.clock.return_value = PAID
        entry = next(r for r in self.store.snapshot()['ledger'])
        self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': PAID, 'request_key': 'receber'})
        self.assertTrue(self.job(job)['awaiting_shift'])
        self.clock.return_value = WORK
        self.refused_start(self.fixed, job, 'valor fixo')
        self.legacy(fixed='300')
        self.assertIn('recebido em 08/12', self.close(payment_date=AFTER))
        self.assertEqual(self.ledger(), [('Central Fixa', 'received', 25000, DUE, PAID)])
        state = self.store.snapshot()
        self.assertEqual((state['received_cents'], state['pending_cents']), (25000, 0))

    def test_changing_the_client_keeps_old_jobs_value_date_and_mode(self):
        old_before = self.book(self.fixed, '250', day=BEFORE)
        old_day = self.book(self.fixed, '200', day=WORK)
        self.store.edit_workplace({'request_key': 'troca', 'id': self.fixed, 'mode': 'hourly', 'amount': '20', 'expected': {'mode': 'fixed', 'amount_cents': 25000}})
        new_after = self.book(self.fixed, day=AFTER)
        self.assertEqual([self.job(j)['pay_mode'] for j in (old_before, old_day, new_after)], ['fixed', 'fixed', 'hourly'])
        rows = [('Central Fixa', 'scheduled', 20000, DUE, None), ('Central Fixa', 'scheduled', 25000, DUE, None)]
        self.assertEqual(self.ledger(), rows)
        # No dia do trabalho de R$ 200 já lançado, o turno por hora pergunta; "Sim" mantém os R$ 200 (nada de horas por cima).
        self.clock.return_value = WORK
        self.refused_start(self.fixed, old_day, 'valor fixo')
        self.start(self.fixed)
        with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 200,00 da Central Fixa para 10/12\. É o mesmo trabalho\?$'):
            self.close(same_job=None)
        self.close()
        self.assertEqual(self.ledger(), [('Central Fixa', 'pending', 20000, DUE, None), ('Central Fixa', 'scheduled', 25000, DUE, None)])
        # O trabalho novo, lançado depois da troca, segue por hora: no dia dele, o turno pela agenda lança 5h × R$ 20 = R$ 100.
        self.clock.return_value = AFTER
        self.start(self.fixed, new_after, day=AFTER)
        self.close(day=AFTER, payment_date=DUE)
        self.assertEqual(self.job(new_after)['state'], 'worked')
        self.assertEqual(self.ledger(), [('Central Fixa', 'pending', 10000, DUE, None), ('Central Fixa', 'pending', 20000, DUE, None),
                                         ('Central Fixa', 'scheduled', 25000, DUE, None)])


class ServerRefusalsTest(Base):
    """O servidor é a última barreira: sem a resposta "É o mesmo trabalho?", nada é gravado; com ela, nada é sobrescrito."""

    def test_reused_entry_keeps_value_and_another_job_gets_its_own(self):
        self.book(self.fixed, '250')
        self.clock.return_value = WORK
        self.legacy(fixed='300')
        with self.assertRaisesRegex(ValueError, 'É o mesmo trabalho'):
            self.close(same_job=None)
        self.assertEqual(self.ledger(), [('Central Fixa', 'scheduled', 25000, DUE, None)])
        self.close(same_job=False, agreed_amount='280')  # "Não": trabalho novo, com o valor combinado informado
        self.assertEqual(self.ledger(), [('Central Fixa', 'pending', 28000, WORK, None), ('Central Fixa', 'scheduled', 25000, DUE, None)])

    def test_forecast_of_a_reused_entry_changes_only_when_asked(self):
        self.book(self.fixed, '250')
        self.clock.return_value = WORK
        self.legacy(fixed='250')
        self.close(payment_date=AFTER)  # "Sim": a previsão do lançamento (15/12) fica
        self.assertEqual(self.ledger(), [('Central Fixa', 'pending', 25000, DUE, None)])

    def test_entry_of_another_form_is_kept_on_the_same_job(self):
        # Lançamento manual por horas (3 × R$ 30 = R$ 90) e depois o cliente vira valor fixo: o turno fixo do dia, "Sim", não troca nada.
        self.clock.return_value = WORK
        self.store.apply(self.store.proposal({'kind': 'scheduled', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '3', 'amounts': ['90'],
                                              'date': DUE, 'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'}))
        self.store.edit_workplace({'request_key': 'troca', 'id': self.hourly, 'mode': 'fixed', 'amount': '100', 'expected': {'mode': 'hourly', 'amount_cents': 3000}})
        self.legacy(self.hourly, fixed='100')
        self.close()
        self.assertEqual(self.ledger(), [('Bar Hora', 'pending', 9000, DUE, None)])


class LegacyOpenShiftTest(Base):
    """O caso real do dono: turno de valor fixo aberto pela agenda na versão anterior (com vínculo gravado)."""

    def test_closing_keeps_value_and_forecast_in_every_phase(self):
        for phase, day in (('no dia', WORK), ('depois', AFTER)):
            with self.subTest(fase=phase):
                self.setUp()
                job = self.book(self.fixed, '250')
                self.clock.return_value = WORK
                self.legacy(fixed='250')
                shift = self.store.snapshot()['active_shift']
                with self.store.connection() as db:
                    db.execute('INSERT INTO shift_agenda VALUES(?,?)', (shift['id'], job))
                snap = self.store.snapshot()
                self.assertEqual((snap['active_shift']['agenda_id'], self.job(job)['pay_mode']), (job, 'fixed'))
                self.clock.return_value = day
                self.close(day=WORK)
                self.assertEqual(self.ledger(), [('Central Fixa', 'pending', 25000, DUE, None)])
                self.assertEqual(self.job(job)['state'], 'worked')

    def test_before_the_day_there_is_no_shift_for_the_job(self):
        job = self.book(self.fixed, '250')
        self.clock.return_value = BEFORE
        self.refused_start(self.fixed, job, 'valor fixo', BEFORE)


if __name__ == '__main__':
    unittest.main()


class SecondReviewTest(Base):
    """Code-review do PR #47 (nível high): um teste por achado."""

    def test_register_earnings_after_the_client_changed_form_uses_the_amount_in_reais(self):
        # Trabalho lançado por hora (R$ 30/h); o cliente passa a valor fixo de R$ 200. "Registrar ganhos" não multiplica as horas
        # pelo valor fixo (8h × R$ 200 = R$ 1.600): o valor vai em reais.
        job = self.book(self.hourly, '180')
        self.store.edit_workplace({'request_key': 'troca', 'id': self.hourly, 'mode': 'fixed', 'amount': '200', 'expected': {'mode': 'hourly', 'amount_cents': 3000}})
        self.assertEqual(self.job(job)['pay_mode'], 'hourly')
        self.clock.return_value = AFTER
        current = self.job(job)
        self.store.command({'entity': 'agenda', 'action': 'complete', 'id': job, 'revision': current['revision'], 'start_time': '10:00', 'end_time': '18:00',
                            'amount': '240', 'date': DUE, 'request_key': 'ganhos'})
        self.assertEqual(self.ledger(), [('Bar Hora', 'pending', 24000, DUE, None)])

    def test_fixed_shift_with_commission_on_the_same_job_keeps_the_booked_value(self):
        # RT166 passa a valor fixo de R$ 200; trabalho lançado depois, de R$ 200. "Sim" mantém os R$ 200; "Não" lança R$ 200 + 330 ÷ 33.
        for same_job, rows in ((True, [('RT166', 'pending', 20000, DUE, None)]), (False, [('RT166', 'pending', 21000, WORK, None), ('RT166', 'scheduled', 20000, DUE, None)])):
            with self.subTest(same_job=same_job):
                self.setUp()
                self.store.edit_workplace({'request_key': 'troca', 'id': 'rt166', 'mode': 'fixed', 'amount': '200', 'expected': {'mode': 'hourly', 'amount_cents': 2200}})
                self.book('rt166', '200')
                self.clock.return_value = WORK
                self.legacy('rt166', fixed='200')
                self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': WORK}))
                self.close(same_job=same_job)
                self.assertEqual(self.ledger(), rows)

    def test_registering_again_a_fixed_job_paid_before_asks_first(self):
        job = self.book(self.fixed, '250')
        self.clock.return_value = PAID
        entry = next(r for r in self.store.snapshot()['ledger'])
        self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': PAID, 'request_key': 'receber'})
        self.assertTrue(self.job(job)['awaiting_shift'])
        card = self.store.proposal({'kind': 'pending', 'source': 'Central Fixa', 'amounts': ['250'], 'date': DUE, 'work_date': WORK,
                                    'label': 'De novo', 'income_category': 'freelance'})
        with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 250,00 da Central Fixa para 10/12\. É o mesmo trabalho\?$'):
            self.store.apply(card)
        self.assertIn('nada novo foi lançado', answer(self.store, card, same_job=True))
        self.assertEqual(self.ledger(), [('Central Fixa', 'received', 25000, DUE, PAID)])


class AtomicChangeTest(Base):
    """A troca da forma do cliente vai na mesma transação do lançamento, do agendamento ou da edição da agenda (issue #45)."""

    def place(self, ident):
        return next((p['mode'], p['amount_cents']) for p in self.store.snapshot()['workplaces'] if p['id'] == ident)

    def changes(self):
        with self.store.connection() as db:
            return db.execute("SELECT COUNT(*) FROM action_events WHERE entity='workplace'").fetchone()[0]

    def change(self, place, mode, amount, expected):
        return {'id': place, 'mode': mode, 'amount': amount, 'expected': expected}

    def test_entry_and_change_are_saved_together(self):
        # Central Fixa (R$ 250 fixo) passa a cobrar por hora, R$ 40/h, junto com 3h de trabalho: 3 × R$ 40 = R$ 120.
        self.clock.return_value = WORK
        card = self.store.proposal({'kind': 'pending', 'source': 'Central Fixa', 'workplace_id': self.fixed, 'hours': '3', 'amounts': ['120'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance',
                                    'workplace_change': self.change(self.fixed, 'hourly', '40', {'mode': 'fixed', 'amount_cents': 25000})})
        self.store.apply(card)
        self.assertEqual(self.place(self.fixed), ('hourly', 4000))
        self.assertEqual(self.ledger(), [('Central Fixa', 'pending', 12000, DUE, None)])
        # Confirmar o mesmo cartão de novo não duplica nada.
        self.assertIn('já foi registrado', self.store.apply(card))
        self.assertEqual((self.changes(), len(self.ledger())), (1, 1))

    def test_refused_entry_keeps_the_client_as_it_was(self):
        # Horas com a forma trocada para valor fixo: o lançamento é recusado e a troca também não acontece.
        self.clock.return_value = WORK
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '3', 'amounts': ['90'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance',
                                    'workplace_change': self.change(self.hourly, 'fixed', '100', {'mode': 'hourly', 'amount_cents': 3000})})
        with self.assertRaises(ValueError):
            self.store.apply(card)
        self.assertEqual((self.place(self.hourly), self.changes(), self.ledger()), (('hourly', 3000), 0, []))

    def test_booking_and_change_are_saved_together_and_repeat_safely(self):
        request = {'entity': 'agenda', 'action': 'create', 'request_key': 'agendar-com-troca', 'state': 'confirmed', 'workplace_id': self.hourly, 'date': WORK,
                   'amount': '200', 'payment_date': DUE, 'workplace_change': self.change(self.hourly, 'fixed', '200', {'mode': 'hourly', 'amount_cents': 3000})}
        self.store.command(request)
        self.assertEqual(self.place(self.hourly), ('fixed', 20000))
        job = self.store.snapshot()['schedule'][0]
        self.assertEqual((job['pay_mode'], job['agreed_cents']), ('fixed', 20000))
        self.assertTrue(self.store.command(request)['repeated'])
        self.assertEqual((self.changes(), len(self.store.snapshot()['schedule']), len(self.ledger())), (1, 1, 1))

    def test_refused_booking_keeps_the_client_as_it_was(self):
        # Valor combinado sem previsão: o agendamento é recusado e a forma do cliente não muda.
        with self.assertRaisesRegex(ValueError, 'previsão de recebimento'):
            self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'sem-previsao', 'state': 'confirmed', 'workplace_id': self.hourly,
                                'date': WORK, 'amount': '200', 'workplace_change': self.change(self.hourly, 'fixed', '200', {'mode': 'hourly', 'amount_cents': 3000})})
        self.assertEqual((self.place(self.hourly), self.changes(), self.store.snapshot()['schedule']), (('hourly', 3000), 0, []))

    def test_two_tabs_with_an_old_form_are_refused_clearly(self):
        stale = {'mode': 'hourly', 'amount_cents': 3000}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'aba-1', 'state': 'confirmed', 'workplace_id': self.hourly, 'date': WORK,
                            'workplace_change': self.change(self.hourly, 'fixed', '200', stale)})
        with self.assertRaisesRegex(ValueError, 'A forma de pagamento deste cliente mudou em outra ação. Atualize e confira antes de salvar.'):
            self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'aba-2', 'state': 'confirmed', 'workplace_id': self.hourly, 'date': AFTER,
                                'workplace_change': self.change(self.hourly, 'hourly', '35', stale)})
        self.assertEqual((self.place(self.hourly), self.changes(), len(self.store.snapshot()['schedule'])), (('fixed', 20000), 1, 1))

    def test_editing_a_job_with_an_entry_does_not_change_its_form(self):
        job = self.book(self.fixed, '250')
        current = self.job(job)
        with self.assertRaisesRegex(ValueError, 'Este trabalho já tem lançamento.*cancele o trabalho .* e agende de novo. Nada foi alterado.'):
            self.store.command({'entity': 'agenda', 'action': 'edit', 'id': job, 'revision': current['revision'], 'request_key': 'editar-forma',
                                'workplace_id': self.fixed, 'workplace_change': self.change(self.fixed, 'hourly', '30', {'mode': 'fixed', 'amount_cents': 25000})})
        self.assertEqual((self.place(self.fixed), self.changes(), self.job(job)['pay_mode']), (('fixed', 25000), 0, 'fixed'))
        # Sem lançamento, a edição muda a forma do cliente junto.
        other = self.book(self.fixed, day=AFTER)
        self.store.command({'entity': 'agenda', 'action': 'edit', 'id': other, 'revision': self.job(other)['revision'], 'request_key': 'editar-sem-lancamento',
                            'workplace_id': self.fixed, 'workplace_change': self.change(self.fixed, 'hourly', '30', {'mode': 'fixed', 'amount_cents': 25000})})
        self.assertEqual((self.place(self.fixed), self.job(other)['pay_mode'], self.job(job)['pay_mode']), (('hourly', 3000), 'hourly', 'fixed'))


class RegisteredThenShiftTest(Base):
    """Trabalho concluído pela agenda e turno do mesmo local e dia pelo botão geral: nada conta duas vezes, nas duas ordens."""

    def register(self, job, amount='200'):
        current = self.job(job)
        self.store.command({'entity': 'agenda', 'action': 'complete', 'id': job, 'revision': current['revision'], 'start_time': '10:00', 'end_time': '15:00',
                            'amount': amount, 'date': DUE, 'request_key': self.key('ganhos')})

    def test_both_orders_and_both_forms_keep_one_entry(self):
        # Por hora: 10h às 15h = 5h × R$ 30 = R$ 150. Valor fixo: R$ 200. Em cada caso, um lançamento só.
        cases = {('hourly', 'ganhos primeiro'): 15000, ('hourly', 'turno primeiro'): 15000, ('fixed', 'ganhos primeiro'): 20000, ('fixed', 'turno primeiro'): 20000}
        for (mode, order), cents in cases.items():
            with self.subTest(forma=mode, ordem=order):
                self.setUp()
                place = self.hourly if mode == 'hourly' else self.fixed
                if mode == 'fixed':
                    self.store.edit_workplace({'request_key': 'fixo-200', 'id': place, 'mode': 'fixed', 'amount': '200', 'expected': {'mode': 'fixed', 'amount_cents': 25000}})
                job = self.book(place)
                self.clock.return_value = WORK
                name = 'Bar Hora' if mode == 'hourly' else 'Central Fixa'
                if order == 'ganhos primeiro':
                    self.register(job)
                    (self.legacy(place, fixed='200') if mode == 'fixed' else self.start(place))
                    with self.assertRaisesRegex(ValueError, 'É o mesmo trabalho'):
                        self.close(payment_date=DUE, same_job=None)
                    self.assertIn('nada novo foi lançado', self.close(payment_date=DUE))
                else:
                    (self.legacy(place, fixed='200') if mode == 'fixed' else self.start(place))
                    self.close(payment_date=DUE)
                    with self.assertRaisesRegex(ValueError, r'^Este trabalho já está registrado: R\$ [\d.,]+, a receber, em “Turno de 10/12 — 5h00”\. Para não contar duas vezes, nada novo foi lançado; para mudar o valor ou a data, edite esse lançamento em Registros\.$'):
                        self.register(job)
                self.assertEqual(self.ledger(), [(name, 'pending', cents, DUE, None)])
                self.assertEqual(self.job(job)['state'], 'worked')
                state = self.store.snapshot()
                self.assertEqual((state['pending_cents'], state['monthly_pending_cents']), (cents, cents))

    def test_registered_job_and_a_shift_with_another_value(self):
        # Registrado pela agenda: R$ 200. Turno fixo de R$ 300 no mesmo dia: "Sim" mantém os R$ 200; "Não" lança mais R$ 300.
        for same_job, rows in ((True, [('Central Fixa', 'pending', 20000, DUE, None)]), (False, [('Central Fixa', 'pending', 20000, DUE, None), ('Central Fixa', 'pending', 30000, WORK, None)])):
            with self.subTest(same_job=same_job):
                self.setUp()
                self.store.edit_workplace({'request_key': 'fixo-200', 'id': self.fixed, 'mode': 'fixed', 'amount': '200', 'expected': {'mode': 'fixed', 'amount_cents': 25000}})
                job = self.book(self.fixed)
                self.clock.return_value = WORK
                self.register(job, '200')
                self.legacy(fixed='300')
                self.close(same_job=same_job)
                self.assertEqual(self.ledger(), rows)


class ThirdReviewTest(Base):
    """Code-review do PR #47 depois da transação única: um teste por achado."""

    def place(self, ident):
        return next((p['mode'], p['amount_cents']) for p in self.store.snapshot()['workplaces'] if p['id'] == ident)

    def test_second_shift_of_the_day_asks_and_never_overwrites(self):
        # Manhã registrada pela agenda: 10h às 15h × R$ 30 = R$ 150. Turno à noite, 2h = R$ 60: pergunta; "Não" lança os R$ 60 à parte.
        job = self.book(self.hourly)
        self.clock.return_value = WORK
        current = self.job(job)
        self.store.command({'entity': 'agenda', 'action': 'complete', 'id': job, 'revision': current['revision'], 'start_time': '10:00', 'end_time': '15:00',
                            'date': DUE, 'request_key': 'ganhos'})
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '16:00', 'workplace_id': self.hourly}))
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '18:00'})
        with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 150,00 da Bar Hora para 10/12\. É o mesmo trabalho\?$'):
            self.store.apply(card)
        self.assertEqual(self.ledger(), [('Bar Hora', 'pending', 15000, DUE, None)])
        answer(self.store, card, same_job=False)
        self.assertEqual(self.ledger(), [('Bar Hora', 'pending', 6000, WORK, None), ('Bar Hora', 'pending', 15000, DUE, None)])

    def test_undo_of_a_booking_with_a_change_also_undoes_the_change(self):
        event = self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'agendar-troca', 'state': 'confirmed', 'workplace_id': self.fixed,
                                    'date': WORK, 'workplace_change': {'id': self.fixed, 'mode': 'hourly', 'amount': '30', 'expected': {'mode': 'fixed', 'amount_cents': 25000}}})
        self.assertEqual(self.place(self.fixed), ('hourly', 3000))
        self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'desfazer-agenda'})
        self.assertEqual((self.place(self.fixed), self.store.snapshot()['schedule'][0]['state']), (('fixed', 25000), 'cancelled'))

    def test_undo_of_an_entry_with_a_change_also_undoes_the_change(self):
        self.clock.return_value = WORK
        card = self.store.proposal({'kind': 'pending', 'source': 'Central Fixa', 'workplace_id': self.fixed, 'hours': '2', 'amounts': ['60'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance',
                                    'workplace_change': {'id': self.fixed, 'mode': 'hourly', 'amount': '30', 'expected': {'mode': 'fixed', 'amount_cents': 25000}}})
        self.store.apply(card)
        event = next(e for e in self.store.export()['tables']['action_events'] if e['entity'] == 'ledger' and e['before_json'] is None)
        self.store.command({'action': 'undo', 'event_id': event['id'], 'request_key': 'desfazer-lancamento'})
        self.assertEqual((self.place(self.fixed), self.ledger()), (('fixed', 25000), [('Central Fixa', 'cancelled', 6000, DUE, None)]))

    def test_editing_the_card_keeps_the_change_rules(self):
        self.clock.return_value = WORK
        card = self.store.proposal({'kind': 'pending', 'source': 'Central Fixa', 'workplace_id': self.fixed, 'hours': '5', 'amounts': ['100'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance',
                                    'workplace_change': {'id': self.fixed, 'mode': 'hourly', 'amount': '20', 'expected': {'mode': 'fixed', 'amount_cents': 25000}}})
        # Horas editadas: a conta usa o valor da hora novo do cartão (6h × R$ 20 = R$ 120), como a confirmação grava.
        self.store.edit_proposal(card, {'hours': '6'})
        self.assertEqual(next(p for p in self.store.snapshot()['pending_proposals'] if p['id'] == card)['amounts'], ['120.00'])
        # Cliente trocado no cartão: a troca era do cliente anterior e sai do cartão; o cadastro dele não muda.
        self.store.edit_proposal(card, {'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '2'})
        edited = next(p for p in self.store.snapshot()['pending_proposals'] if p['id'] == card)
        self.assertNotIn('workplace_change', edited)
        self.store.apply(card)
        self.assertEqual((self.place(self.fixed), self.ledger()), (('fixed', 25000), [('Bar Hora', 'pending', 6000, DUE, None)]))


class Issue58VariantsTest(Base):
    """Issue #58: as cinco variantes da auditoria. Nada conta duas vezes sem a resposta do dono; somas conferidas à mão."""

    def entry(self, kind, amount, work=WORK, date=None, place='Central Fixa', **answer):
        card = self.store.proposal({'kind': kind, 'source': place, 'amounts': [amount], 'date': date or (WORK if kind == 'payment' else DUE),
                                    'work_date': work, 'label': 'Lançamento fictício', 'income_category': 'freelance'})
        return globals()['answer'](self.store, card, **answer)

    def totals(self):
        state = self.store.snapshot()
        return state['received_cents'], state['pending_cents']

    def test_1_early_payment_without_agenda_then_the_shift(self):
        # Pago antes (R$ 200, sem agenda) e o turno do dia: "Sim" fica R$ 200 recebidos; "Não" soma mais R$ 250 a receber.
        for same_job, totals in ((True, (20000, 0)), (False, (20000, 25000))):
            with self.subTest(same_job=same_job):
                self.setUp()
                self.clock.return_value = PAID
                self.entry('payment', '200', date=PAID)
                self.clock.return_value = WORK
                self.legacy(fixed='250')
                with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 200,00 da Central Fixa para 10/12\. É o mesmo trabalho\?$'):
                    self.close(same_job=None)
                self.close(same_job=same_job)
                self.assertEqual(self.totals(), totals)

    def test_2_received_after_the_day_then_a_retroactive_shift(self):
        self.clock.return_value = AFTER
        self.entry('payment', '200', date=AFTER)
        self.legacy(fixed='200', day=WORK)
        self.close(day=WORK)  # "Sim": o recebido de 11/12 fica, o turno só ganha o vínculo
        self.assertEqual(self.ledger(), [('Central Fixa', 'received', 20000, None, AFTER)])
        self.assertEqual(self.totals(), (20000, 0))

    def test_3_shift_closed_then_the_same_job_in_the_form(self):
        # Turno fixo encerrado (R$ 200 a receber) e o mesmo trabalho pelo formulário: Já recebi, A receber ou Programado.
        for kind in ('payment', 'pending', 'scheduled'):
            with self.subTest(kind=kind):
                self.setUp()
                self.clock.return_value = WORK
                self.legacy(fixed='200')
                self.close(payment_date=DUE)
                with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 200,00 da Central Fixa para 10/12\. É o mesmo trabalho\?$'):
                    self.entry(kind, '200')
                self.assertIn('nada novo foi lançado', self.entry(kind, '200', same_job=True).lower())
                # "Já recebi" do mesmo trabalho marca o a receber como recebido (R$ 200); os outros mantêm R$ 200 a receber.
                self.assertEqual(self.totals(), (20000, 0) if kind == 'payment' else (0, 20000))
                self.entry(kind, '90', same_job=False)  # outro trabalho do dia
                self.assertEqual(self.totals(), (29000, 0) if kind == 'payment' else (0, 29000))

    def test_4_register_earnings_with_the_linked_shift_still_open(self):
        job = self.book(self.hourly)
        self.clock.return_value = WORK
        self.start(self.hourly, job)
        current = self.job(job)
        with self.assertRaisesRegex(ValueError, r'^O turno deste trabalho ainda está aberto\. Encerre o turno: o encerramento registra o trabalho\. Nada foi lançado\.$'):
            self.store.command({'entity': 'agenda', 'action': 'complete', 'id': job, 'revision': current['revision'], 'start_time': '10:00',
                                'end_time': '15:00', 'date': DUE, 'request_key': 'ganhos'})
        self.close(payment_date=DUE)  # 5h × R$ 30 = R$ 150, um lançamento só
        self.assertEqual(self.ledger(), [('Bar Hora', 'pending', 15000, DUE, None)])

    def test_5_agenda_paid_after_the_day_explains_and_asks(self):
        job = self.book(self.hourly, '180')
        self.clock.return_value = AFTER
        entry = next(r for r in self.store.snapshot()['ledger'])
        self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': AFTER, 'request_key': 'receber'})
        self.assertEqual(self.job(job)['state'], 'worked')
        self.clock.return_value = WORK
        with self.assertRaisesRegex(ValueError, r'^Este trabalho já está registrado \(R\$ 180,00, recebido\)\. Para registrar o horário, inicie o turno pelo botão geral'):
            self.start(self.hourly, job)
        self.start(self.hourly)
        with self.assertRaisesRegex(ValueError, 'É o mesmo trabalho'):
            self.close(same_job=None)
        self.close()
        self.assertEqual(self.ledger(), [('Bar Hora', 'received', 18000, DUE, AFTER)])

    def test_hourly_close_keeps_the_forecast_of_the_reused_entry(self):
        self.book(self.hourly, '180')
        self.clock.return_value = WORK
        self.start(self.hourly)
        self.close(payment_date=WORK)  # a tela mandaria hoje; "Sim" mantém a previsão (15/12) e o valor (R$ 180)
        self.assertEqual(self.ledger(), [('Bar Hora', 'pending', 18000, DUE, None)])


class UndoCloseTest(Base):
    """Desfazer o encerramento volta exatamente ao estado anterior: turno aberto, lançamento, agenda e vínculo."""

    def tables(self):
        exported = self.store.export()['tables']
        return {name: exported[name] for name in ('ledger', 'agenda', 'job_dates', 'shift_agenda')}

    def undo_last_close(self):
        event = next(e for e in self.store.export()['tables']['action_events'] if e['entity'] == 'shift' and not e['undone'])
        return self.store.command({'action': 'undo', 'event_id': event['id'], 'request_key': self.key('desfazer')})

    def effective(self):
        return [(r['status'], r['amount_cents'], r['due_on'], bool(r['shift_id'])) for r in self.store.snapshot()['ledger']]

    def test_undo_of_a_close_that_created_the_entry(self):
        job = self.book(self.hourly)
        self.clock.return_value = WORK
        self.start(self.hourly, job)
        before = (self.store.snapshot()['active_shift']['id'], self.job(job)['state'])
        self.close(payment_date=DUE)
        self.assertEqual((self.effective(), self.job(job)['state']), ([('pending', 15000, DUE, True)], 'worked'))
        self.undo_last_close()
        state = self.store.snapshot()
        self.assertEqual((state['active_shift']['id'], self.job(job)['state']), before)
        self.assertEqual(self.effective(), [('cancelled', 15000, DUE, False)])  # sai das metas; fica só no histórico
        self.assertEqual((state['received_cents'], state['pending_cents']), (0, 0))
        # Encerrar de novo não duplica: um lançamento ativo, o da agenda.
        self.close(payment_date=DUE)
        self.assertEqual(sorted(self.effective()), [('cancelled', 15000, DUE, False), ('pending', 15000, DUE, True)])
        self.assertEqual(self.store.snapshot()['pending_cents'], 15000)

    def test_undo_of_a_close_on_the_same_job(self):
        job = self.book(self.fixed, '250')
        self.clock.return_value = WORK
        self.legacy(fixed='250')
        shift = self.store.snapshot()['active_shift']['id']
        before = self.tables()
        self.close()
        self.assertEqual(self.effective(), [('pending', 25000, DUE, True)])
        self.undo_last_close()
        self.assertEqual(self.effective(), [('scheduled', 25000, DUE, False)])
        after = self.tables()
        self.assertEqual([(r['id'], json_state(r)) for r in after['agenda']], [(r['id'], json_state(r)) for r in before['agenda']])
        self.assertEqual(self.store.snapshot()['active_shift']['id'], shift)
        self.assertEqual(self.job(job)['state'], 'confirmed')
        # Algo mudou depois do encerramento: o desfazer é recusado.
        self.close()
        entry = next(r for r in self.store.snapshot()['ledger'])
        self.store.command({'action': 'edit', 'id': entry['id'], 'revision': entry['revision'], 'amount': '260', 'request_key': 'editar'})
        with self.assertRaisesRegex(ValueError, 'mudou depois do encerramento|Este trabalho mudou depois desta ação'):
            self.undo_last_close()


def json_state(row):
    return json.loads(row['payload'])['state']


class FourthReviewTest(Base):
    """Code-review depois da pergunta "É o mesmo trabalho?": um teste por achado."""

    def entry(self, kind, amount, place='Central Fixa', **extra):
        card = self.store.proposal({'kind': kind, 'source': place, 'amounts': [amount], 'date': WORK if kind == 'payment' else DUE,
                                    'work_date': WORK, 'label': 'Lançamento fictício', 'income_category': 'freelance', **extra})
        return card

    def test_undo_of_register_earnings_answered_same_job_keeps_the_existing_entry(self):
        self.clock.return_value = WORK
        self.store.apply(self.entry('scheduled', '200'))
        job = self.book(self.fixed)
        current = self.job(job)
        event = command(self.store, {'entity': 'agenda', 'action': 'complete', 'id': job, 'revision': current['revision'], 'amount': '250',
                                     'date': DUE, 'request_key': 'ganhos', 'same_job': True})
        self.assertEqual(self.ledger(), [('Central Fixa', 'pending', 20000, DUE, None)])  # programado → a receber; valor fica
        self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'desfazer'})
        self.assertEqual(self.ledger(), [('Central Fixa', 'scheduled', 20000, DUE, None)])  # nada cancelado; volta como estava
        self.assertEqual(self.job(job)['state'], 'confirmed')

    def test_undo_of_a_second_shift_keeps_the_first_shift_link(self):
        self.clock.return_value = WORK
        self.start(self.hourly)
        self.close(payment_date=DUE)  # turno A: 5h × R$ 30 = R$ 150
        first = self.store.snapshot()['ledger'][0]
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '16:00', 'workplace_id': self.hourly}))
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '18:00'})
        # Bateria 2: o lançamento do turno A é da conta dele; "Sim" no turno B é recusado sem gravar nada, e "Não" lança as horas de B.
        with self.assertRaisesRegex(ValueError, 'já é do trabalho do turno encerrado de 10/12'):
            answer(self.store, card, same_job=True)
        self.assertEqual(next(r for r in self.store.snapshot()['ledger'] if r['id'] == first['id'])['shift_id'], first['shift_id'])
        answer(self.store, card, same_job=False)
        event = next(e for e in self.store.export()['tables']['action_events'] if e['entity'] == 'shift' and not e['undone'] and e['entity_id'] != first['shift_id'])
        self.store.command({'action': 'undo', 'event_id': event['id'], 'request_key': 'desfazer'})
        self.assertEqual(next(r for r in self.store.snapshot()['ledger'] if r['id'] == first['id'])['shift_id'], first['shift_id'])
        # Os R$ 60 do turno B (2h × R$ 30) saem com o desfazer e ficam no histórico, cancelados; o turno A continua com R$ 150.
        self.assertEqual(self.ledger(), [('Bar Hora', 'cancelled', 6000, WORK, None), ('Bar Hora', 'pending', 15000, DUE, None)])

    def test_receipt_answered_same_job_marks_the_entry_received(self):
        self.clock.return_value = WORK
        self.store.apply(self.entry('pending', '200'))
        message = answer(self.store, self.entry('payment', '200'), same_job=True)
        self.assertEqual(message, 'É o mesmo trabalho: R$ 200,00 da Central Fixa marcado como recebido em 10/12. Nada novo foi lançado.')
        self.assertEqual(self.ledger(), [('Central Fixa', 'received', 20000, DUE, WORK)])
        state = self.store.snapshot()
        self.assertEqual((state['received_cents'], state['pending_cents']), (20000, 0))

    def test_same_job_with_a_change_of_form_is_refused_and_changes_nothing(self):
        self.clock.return_value = WORK
        self.store.apply(self.entry('pending', '200'))
        card = self.entry('pending', '150', workplace_id=self.fixed,
                          workplace_change={'id': self.fixed, 'mode': 'hourly', 'amount': '50', 'expected': {'mode': 'fixed', 'amount_cents': 25000}})
        with self.assertRaisesRegex(ValueError, 'muda a forma de pagamento do cliente, mas é o mesmo trabalho'):
            answer(self.store, card, same_job=True)
        place = next(p for p in self.store.snapshot()['workplaces'] if p['id'] == self.fixed)
        self.assertEqual(((place['mode'], place['amount_cents']), self.ledger()), (('fixed', 25000), [('Central Fixa', 'pending', 20000, DUE, None)]))
