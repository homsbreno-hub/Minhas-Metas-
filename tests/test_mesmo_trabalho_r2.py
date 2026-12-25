"""Bateria de revisão do PR #47 e decisões do dono de 25/12 (issue #58): "É o mesmo trabalho?" em todos os caminhos.

Um teste por achado, no servidor: recebimento parcial com "Desfazer", programado que passa a a receber, pergunta no agendamento e na
edição da agenda, turno pela agenda com pagamento feito durante ele (horas e comissão da RT166), vários lançamentos no dia, resposta
velha de outro aparelho, resposta sem a prova da pergunta, "Não trabalhei" com o turno aberto e o pagamento antecipado do chat.
Cada soma foi conferida à mão. Dados fictícios.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chat_rules
from domain import SameJobQuestion, Store
from operations import ActionValidationError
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
        self.fixed = self.store.add_workplace({'name': 'Central Fixa', 'mode': 'fixed', 'amount': '200'})
        self.hourly = self.store.add_workplace({'name': 'Bar Hora', 'mode': 'hourly', 'amount': '30'})
        self.keys = 0

    def key(self, name):
        self.keys += 1
        return f'{name}-{self.keys}'

    def book(self, place, amount=None, day=WORK, same_job=None):
        known = {job['id'] for job in self.store.snapshot()['schedule']}
        command(self.store, {'entity': 'agenda', 'action': 'create', 'request_key': self.key('agendar'), 'state': 'confirmed', 'workplace_id': place,
                             'date': day, 'same_job': same_job, **({'amount': amount, 'payment_date': DUE} if amount else {})})
        return next(job['id'] for job in self.store.snapshot()['schedule'] if job['id'] not in known)

    def job(self, ident):
        return next(job for job in self.store.snapshot()['schedule'] if job['id'] == ident)

    def card(self, kind, amount, source='Central Fixa', work=WORK, date=None, **extra):
        return self.store.proposal({'kind': kind, 'source': source, 'amounts': [amount], 'date': date or (PAID if kind == 'payment' else DUE),
                                    'work_date': work, 'label': 'Trabalho fictício', 'income_category': 'freelance', **extra})

    def rows(self):
        return sorted((r['status'], r['amount_cents'], r['due_on'], r['received_on'], r['work_on']) for r in self.store.snapshot()['ledger'] if r['status'] != 'cancelled')

    def totals(self):
        s = self.store.snapshot()
        return {'recebido': s['received_cents'], 'a receber': s['pending_cents'], 'mês recebido': s['monthly_received_cents'],
                'mês a receber': s['monthly_pending_cents']}

    def financial(self):
        tables = self.store.export()['tables']
        return {name: tables[name] for name in ('ledger', 'entry_versions', 'agenda', 'job_dates', 'shifts', 'shift_agenda', 'entry_terms')}

    def undo(self, event_id):
        return self.store.command({'action': 'undo', 'event_id': event_id, 'request_key': self.key('desfazer')})

    def event_of(self, proposal_id):
        with self.store.connection() as db:
            return db.execute('SELECT id FROM action_events WHERE request_key=?', (proposal_id,)).fetchone()['id']


class PartialReceiptTest(Base):
    """Decisão 1: "Sim" com valor menor é recebimento parcial. Nada some, e o "Desfazer" volta exatamente ao estado anterior."""

    def test_partial_receipt_keeps_the_rest_to_receive_and_undo_restores_everything(self):
        job = self.book(self.fixed, '200')  # R$ 200 programados, previsão 20/12
        self.clock.return_value = PAID
        before, totals_before = self.financial(), self.totals()
        self.assertEqual(totals_before, {'recebido': 0, 'a receber': 20000, 'mês recebido': 0, 'mês a receber': 20000})
        card = self.card('payment', '150')
        asked = question(lambda: self.store.apply(card))
        self.assertEqual(asked['candidates'][0]['effect'], 'Sim: recebimento parcial. R$ 150,00 ficam recebidos em 12/12 e R$ 50,00 continuam a receber, '
                                                          'previstos para 20/12, ligados ao mesmo trabalho.')
        message = answer(self.store, card, same_job=True)
        self.assertEqual(message, 'É o mesmo trabalho: recebimento parcial. R$ 150,00 da Central Fixa ficaram recebidos em 12/12 e R$ 50,00 continuam a receber, '
                                  'previstos para 20/12 (“Restante de Trabalho agendado de 2026-12-10”). Se o cliente pagou menos de propósito, cancele o restante em Registros.')
        # Registros: R$ 150 recebidos + R$ 50 a receber = R$ 200, os dois do trabalho de 10/12, com a previsão de 20/12.
        self.assertEqual(self.rows(), [('pending', 5000, DUE, None, WORK), ('received', 15000, DUE, PAID, WORK)])
        # Metas (geral e do mês): 150 recebidos e 50 a receber; nada some, nada conta duas vezes.
        self.assertEqual(self.totals(), {'recebido': 15000, 'a receber': 5000, 'mês recebido': 15000, 'mês a receber': 5000})
        self.assertEqual(self.job(job)['state'], 'worked')
        # "Esperando você": no dia previsto, só o restante de R$ 50 aparece.
        self.clock.return_value = DUE
        self.assertEqual([(r['amount_cents'], r['label']) for r in self.store.snapshot()['due']], [(5000, 'Restante de Trabalho agendado de 2026-12-10')])
        # Desfazer (o evento tem a chave da proposta, como a rota /api/apply procura): volta aos R$ 200 programados, agenda confirmada.
        self.clock.return_value = PAID
        self.undo(self.event_of(card))
        self.assertEqual(self.rows(), [('scheduled', 20000, DUE, None, WORK)])
        self.assertEqual(self.totals(), totals_before)
        self.assertEqual(self.job(job)['state'], 'confirmed')
        after = self.financial()
        self.assertEqual([r for r in after['ledger'] if r['request_key'] != 'partial:' + card], before['ledger'])  # o restante fica cancelado, no histórico
        self.assertEqual([json.loads(r['payload']) for r in after['agenda']], [json.loads(r['payload']) for r in before['agenda']])

    def test_receipt_equal_or_greater_and_its_undo(self):
        for value, rows, message in (('200', [('received', 20000, DUE, PAID, WORK)], 'É o mesmo trabalho: R$ 200,00 da Central Fixa marcado como recebido em 12/12. Nada novo foi lançado.'),
                                     ('250', [('received', 25000, DUE, PAID, WORK)], 'É o mesmo trabalho: a Central Fixa pagou R$ 250,00 (eram R$ 200,00 previstos), '
                                                                                      'marcados como recebidos em 12/12. Nada novo foi lançado.')):
            with self.subTest(value=value):
                self.setUp()
                self.book(self.fixed, '200')
                self.clock.return_value = PAID
                card = self.card('payment', value)
                self.assertEqual(answer(self.store, card, same_job=True), message)
                self.assertEqual(self.rows(), rows)
                # Decisão do dono (25/12, item 4): vale o que entrou. 200 previstos e 250 recebidos: R$ 250 recebidos, nada a receber.
                self.assertEqual((self.totals()['recebido'], self.totals()['a receber']), (int(value) * 100, 0))
                # "Já recebi" com "Sim" também tem "Desfazer" (achado: antes não tinha).
                self.undo(self.event_of(card))
                self.assertEqual(self.rows(), [('scheduled', 20000, DUE, None, WORK)])


class ScheduledBecomesPendingTest(Base):
    """Decisão 2: programado com "Sim" ao registrar o trabalho feito passa a a receber, com a mesma previsão, e nunca a recebido."""

    def test_every_path_of_work_done(self):
        for path in ('turno', 'agenda', 'formulário'):
            with self.subTest(caminho=path):
                self.setUp()
                self.store.apply(self.card('scheduled', '200', source='Bar Hora'))  # R$ 200 programados para 10/12, previsão 20/12
                self.clock.return_value = WORK
                if path == 'turno':
                    self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.hourly}))
                    message = answer(self.store, self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00'}), same_job=True)
                    self.assertEqual(message, 'Turno encerrado e ligado ao trabalho que já existia: R$ 200,00 da Bar Hora, que passou de programado para a receber, '
                                              'previsto para 20/12. Valor e data prevista ficaram iguais; nada novo foi lançado.')
                elif path == 'agenda':
                    job = self.book(self.hourly)
                    self.clock.return_value = PAID
                    current = self.job(job)
                    result = command(self.store, {'entity': 'agenda', 'action': 'complete', 'id': job, 'revision': current['revision'], 'start_time': '10:00',
                                                  'end_time': '15:00', 'date': DUE, 'request_key': 'ganhos', 'same_job': True})
                    self.assertEqual(result['message'], 'É o mesmo trabalho: R$ 200,00 da Bar Hora passou de programado para a receber, previsto para 20/12, '
                                                        'e ficou ligado a este trabalho da agenda. Nada novo foi lançado.')
                else:
                    message = answer(self.store, self.card('pending', '200', source='Bar Hora'), same_job=True)
                    self.assertEqual(message, 'É o mesmo trabalho: R$ 200,00 da Bar Hora passou de programado para a receber, previsto para 20/12. '
                                              'Valor e data prevista ficaram iguais; nada novo foi lançado.')
                self.assertEqual(self.rows(), [('pending', 20000, DUE, None, WORK)])  # a receber, nunca recebido
                self.assertEqual(self.totals()['recebido'], 0)

    def test_registering_a_job_already_received_through_the_agenda_says_the_truth(self):
        self.clock.return_value = PAID
        self.store.apply(self.card('payment', '220', date=PAID))
        job = self.book(self.fixed, day=WORK)
        current = self.job(job)
        result = command(self.store, {'entity': 'agenda', 'action': 'complete', 'id': job, 'revision': current['revision'], 'amount': '220',
                                      'date': DUE, 'request_key': 'ganhos', 'same_job': True})
        self.assertEqual(result['message'], 'É o mesmo trabalho: R$ 220,00 da Central Fixa, recebido em 12/12, ficou ligado a este trabalho da agenda. Nada novo foi lançado.')
        self.assertEqual(self.rows(), [('received', 22000, None, PAID, WORK)])


class AgendaAsksTest(Base):
    """Decisão 3: Agendar e Editar/Confirmar com valor perguntam antes de criar outro programado."""

    def test_scheduling_the_same_job_twice(self):
        first = self.book(self.fixed, '180')
        before = self.financial()
        with self.assertRaisesRegex(SameJobQuestion, r'^Já existe R\$ 180,00 da Central Fixa para 10/12\. É o mesmo trabalho\?$'):
            self.book(self.fixed, '180')
        self.assertEqual(self.financial(), before)
        # "Sim": o trabalho já está na agenda; nada novo é agendado nem lançado (R$ 180 programados, uma vez; uma agenda só).
        result = command(self.store, {'entity': 'agenda', 'action': 'create', 'request_key': 'de-novo', 'state': 'confirmed', 'workplace_id': self.fixed,
                                      'date': WORK, 'amount': '180', 'payment_date': DUE, 'same_job': True})
        self.assertEqual(result['message'], 'É o mesmo trabalho: R$ 180,00 da Central Fixa já está na agenda de 10/12. Nada novo foi agendado.')
        self.assertEqual(self.financial(), before)
        self.assertEqual([j['id'] for j in self.store.snapshot()['schedule']], [first])
        self.assertEqual(self.totals()['a receber'], 18000)
        # Com troca da forma do cliente no mesmo pedido, "Sim" é recusado (como no lançamento) e nada muda, nem o cadastro.
        with self.assertRaisesRegex(ActionValidationError, 'muda a forma de pagamento do cliente'):
            command(self.store, {'entity': 'agenda', 'action': 'create', 'request_key': 'com-troca', 'state': 'confirmed', 'workplace_id': self.fixed,
                                 'date': WORK, 'amount': '180', 'payment_date': DUE, 'same_job': True,
                                 'workplace_change': {'id': self.fixed, 'mode': 'hourly', 'amount': '30', 'expected': {'mode': 'fixed', 'amount_cents': 20000}}})
        self.assertEqual(self.financial(), before)
        self.assertEqual([(p['mode'], p['amount_cents']) for p in self.store.snapshot()['workplaces'] if p['id'] == self.fixed], [('fixed', 20000)])
        # "Não": outro trabalho no mesmo dia. 180 + 180 = R$ 360.
        self.book(self.fixed, '180', same_job=False)
        self.assertEqual(self.totals()['a receber'], 36000)

    def test_scheduling_a_job_already_paid_and_undo(self):
        self.clock.return_value = '2026-12-08'
        self.store.apply(self.card('payment', '250', date='2026-12-08'))  # pagamento antecipado, sem agenda
        self.clock.return_value = '2026-12-08'
        known = {job['id'] for job in self.store.snapshot()['schedule']}
        event = command(self.store, {'entity': 'agenda', 'action': 'create', 'request_key': 'agendar-pago', 'state': 'confirmed', 'workplace_id': self.fixed,
                                     'date': WORK, 'amount': '250', 'payment_date': DUE, 'same_job': True})
        job = next(j['id'] for j in self.store.snapshot()['schedule'] if j['id'] not in known)
        self.assertEqual(event['message'], 'Agenda ligada ao lançamento que já existia: R$ 250,00 da Central Fixa, recebido em 08/12. Nenhum programado novo foi lançado.')
        self.assertEqual(self.rows(), [('received', 25000, None, '2026-12-08', WORK)])  # R$ 250 recebidos, nada a receber
        # Pago antes do dia do trabalho: a agenda mostra "Recebido antes do trabalho", como no pagamento antecipado ligado à agenda.
        self.assertEqual((self.job(job)['state'], self.job(job)['entry_id'], self.job(job)['awaiting_shift']), ('worked', self.store.snapshot()['ledger'][0]['id'], True))
        self.undo(event['event_id'])
        self.assertEqual([j['state'] for j in self.store.snapshot()['schedule'] if j['id'] == job and j['state'] != 'cancelled'], [])
        with self.store.connection() as db:  # a marca de pago antes gravada pelo "Sim" sai junto com o desfazer
            self.assertEqual(db.execute("SELECT count(*) FROM action_events WHERE request_key LIKE 'ledger-agenda:same-job:%' AND undone=0").fetchone()[0], 0)
        self.assertEqual(self.rows(), [('received', 25000, None, '2026-12-08', WORK)])  # o recebido não é cancelado pelo desfazer

    def test_editing_or_confirming_with_a_value(self):
        self.store.apply(self.card('scheduled', '200'))
        job = self.book(self.fixed)  # sem valor: não cria lançamento, não pergunta
        current = self.job(job)
        edit = {'entity': 'agenda', 'action': 'edit', 'id': job, 'revision': current['revision'], 'amount': '200', 'payment_date': DUE, 'request_key': 'editar'}
        with self.assertRaisesRegex(SameJobQuestion, 'É o mesmo trabalho'):
            self.store.command(edit)
        result = command(self.store, {**edit, 'same_job': True})
        self.assertEqual(self.rows(), [('scheduled', 20000, DUE, None, WORK)])
        self.assertIn('Nenhum programado novo foi lançado', result['message'])
        # Levar um trabalho com programado próprio para um dia que já tem lançamento também pergunta. Esse lançamento já é de outro
        # trabalho da agenda: "Sim" é recusado (a agenda não mostra o mesmo trabalho duas vezes) e nada muda.
        other = self.book(self.fixed, '200', day='2026-12-11')
        current = self.job(other)
        move = {'entity': 'agenda', 'action': 'edit', 'id': other, 'revision': current['revision'], 'date': WORK, 'request_key': 'mudar-dia'}
        before = self.financial()
        with self.assertRaisesRegex(SameJobQuestion, 'É o mesmo trabalho'):
            self.store.command(move)
        with self.assertRaisesRegex(ActionValidationError, 'já está ligado a outro trabalho da agenda'):
            command(self.store, {**move, 'same_job': True})
        self.assertEqual(self.financial(), before)
        # Sem agenda no lançamento do dia, "Sim" tira o programado em dobro e o "Desfazer" devolve.
        self.setUp()
        self.store.apply(self.card('scheduled', '200'))
        other = self.book(self.fixed, '200', day='2026-12-11')
        current = self.job(other)
        moved = command(self.store, {'entity': 'agenda', 'action': 'edit', 'id': other, 'revision': current['revision'], 'date': WORK, 'request_key': 'mudar',
                                     'same_job': True})
        self.assertEqual(self.rows(), [('scheduled', 20000, DUE, None, WORK)])  # R$ 200 uma vez
        self.undo(moved['event_id'])
        self.assertEqual(self.rows(), [('scheduled', 20000, DUE, None, WORK), ('scheduled', 20000, DUE, None, '2026-12-11')])


class ShiftFromTheAgendaWithAPaymentDuringItTest(Base):
    """Decisão 3: turno pela agenda e pagamento feito durante ele. A pergunta vem no encerramento; horas e comissão não se perdem."""

    def run_case(self, same_job):
        job = self.book('rt166')  # RT166: R$ 22,00/h; comissão = comandas ÷ 33
        self.clock.return_value = WORK
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': 'rt166', 'agenda_id': job}))
        # Durante o turno, "recebi 80 da RT166 pelo trabalho de hoje": não há pergunta (o turno ainda não é lançamento) e a agenda não
        # é ligada a esse pagamento enquanto o turno estiver aberto.
        self.assertIn('recebido registrado', self.store.apply(self.card('payment', '80', source='RT166', date=WORK)))
        self.assertEqual(self.job(job)['state'], 'confirmed')
        self.store.apply(self.store.proposal({'kind': 'tickets', 'amounts': ['330'], 'date': WORK}))
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE})
        asked = question(lambda: self.store.apply(card))
        self.assertEqual(asked['candidates'][0]['effect'], 'Sim: os R$ 80,00 ficam como estão (recebido) e a diferença de R$ 40,00 do turno (R$ 120,00 no total) entra a receber.')
        return job, card, answer(self.store, card, same_job=same_job)

    def test_yes_keeps_the_payment_and_adds_the_difference(self):
        # 10h às 15h = 5h × R$ 22 = R$ 110; comandas R$ 330 ÷ 33 = R$ 10; turno = R$ 120. Pago R$ 80 → R$ 40 a receber. Total R$ 120.
        job, card, message = self.run_case(True)
        self.assertEqual(message, 'Turno encerrado: R$ 120,00 no total. Os R$ 80,00 já lançados são do mesmo trabalho e ficam como estão '
                                  '(recebido em 10/12); a diferença de R$ 40,00 entra a receber, prevista para 20/12.')
        self.assertEqual(self.rows(), [('pending', 4000, DUE, None, WORK), ('received', 8000, None, WORK, WORK)])
        totals = self.totals()
        self.assertEqual(totals['recebido'] + totals['a receber'], 12000)
        self.assertEqual(self.job(job)['state'], 'worked')
        # Desfazer o encerramento: o turno volta aberto, a diferença sai e o pagamento fica como estava.
        with self.store.connection() as db:
            event = db.execute("SELECT id FROM action_events WHERE entity='shift' AND request_key=?", (card,)).fetchone()['id']
        self.undo(event)
        self.assertEqual(self.rows(), [('received', 8000, None, WORK, WORK)])
        self.assertIsNotNone(self.store.snapshot()['active_shift'])

    def test_a_late_ticket_adds_its_commission_to_receive_and_its_undo_restores_everything(self):
        # Decisão do dono (25/12, item 6): comanda da RT166 incluída depois do encerramento com pagamento ligado. A comissão da comanda
        # (R$ 330 ÷ 33 = R$ 10, divisor do dia) soma ao a receber do turno; os R$ 80 recebidos não mudam. 80 + 50 = R$ 130, o turno.
        self.run_case(True)
        shift = next(r['shift_id'] for r in self.store.snapshot()['ledger'] if r['shift_id'])
        before = self.financial()
        card = self.store.proposal({'kind': 'tickets', 'shift_id': shift, 'amounts': ['330'], 'ticket_times': ['14:00']})
        message = self.store.apply(card)
        self.assertEqual(message, 'Comanda registrada no turno encerrado (R$ 130,00 no total do turno; comissão desta comanda: +R$ 10,00): o a receber deste trabalho passa a R$ 50,00 '
                                  '(+R$ 10,00). O que já foi recebido não muda.')
        self.assertEqual(self.rows(), [('pending', 5000, DUE, None, WORK), ('received', 8000, None, WORK, WORK)])
        totals = self.totals()
        self.assertEqual(totals['recebido'] + totals['a receber'], 13000)
        # Desfazer a comanda volta exatamente ao estado anterior: R$ 40 a receber e a comanda fora da conta (cancelada, no histórico).
        self.undo(self.event_of(card))
        self.assertEqual(self.rows(), [('pending', 4000, DUE, None, WORK), ('received', 8000, None, WORK, WORK)])
        after = self.financial()
        self.assertEqual([(r['id'], r['amount_cents'], r['status']) for r in after['ledger']], [(r['id'], r['amount_cents'], r['status']) for r in before['ledger']])
        with self.store.connection() as db:
            self.assertEqual(self.store.shift_summary(db, db.execute('SELECT * FROM shifts WHERE id=?', (shift,)).fetchone())['total_cents'], 12000)

    def test_late_tickets_after_the_difference_was_received_create_a_new_amount_to_receive(self):
        # Diferença de R$ 40 já recebida: a comissão de uma comanda nova (R$ 330 ÷ 33 = R$ 10) vira um a receber novo, ligado ao turno.
        # 80 + 40 recebidos + 10 a receber = R$ 130. Cancelar essa comanda tira os R$ 10 (cancelado, no histórico); nada recebido muda.
        self.run_case(True)
        rest = next(r for r in self.store.snapshot()['ledger'] if r['status'] == 'pending')
        self.store.command({'action': 'receive', 'id': rest['id'], 'revision': rest['revision'], 'date': WORK, 'request_key': 'recebi-diferenca'})
        shift = rest['shift_id']
        message = self.store.apply(self.store.proposal({'kind': 'tickets', 'shift_id': shift, 'amounts': ['330'], 'ticket_times': ['14:00']}))
        self.assertIn('o a receber deste trabalho passa a R$ 10,00 (+R$ 10,00). O que já foi recebido não muda.', message)
        self.assertEqual([r['label'] for r in self.store.snapshot()['ledger'] if r['status'] == 'pending'], ['Restante do turno de 10/12'])  # pelo que é
        self.assertEqual(self.rows(), [('pending', 1000, DUE, None, WORK), ('received', 4000, DUE, WORK, WORK), ('received', 8000, None, WORK, WORK)])
        with self.store.connection() as db:
            ticket = db.execute("SELECT id FROM tickets WHERE shift_id=? ORDER BY created_at DESC LIMIT 1", (shift,)).fetchone()['id']
        self.store.apply(self.store.proposal({'kind': 'ticket_delete', 'ticket_id': ticket}))
        self.assertEqual(self.rows(), [('received', 4000, DUE, WORK, WORK), ('received', 8000, None, WORK, WORK)])  # R$ 120, o turno

class SeveralEntriesAndStaleAnswersTest(Base):
    """Decisão 3: com mais de um lançamento no dia a pergunta mostra todos; resposta velha de outro aparelho é recusada e refeita."""

    def setUp(self):
        super().setUp()
        self.store.apply(self.card('pending', '100'))
        answer(self.store, self.card('pending', '200'), same_job=False)
        rows = {r['amount_cents']: r['id'] for r in self.store.snapshot()['ledger']}
        self.morning, self.afternoon = rows[10000], rows[20000]
        self.clock.return_value = PAID

    def test_the_question_shows_all_and_the_answer_names_one(self):
        card = self.card('payment', '200')
        asked = question(lambda: self.store.apply(card))
        self.assertEqual([(c['entry_id'], c['amount_cents']) for c in asked['candidates']], [(self.morning, 10000), (self.afternoon, 20000)])
        with self.assertRaisesRegex(SameJobQuestion, r'^Já existem 2 lançamentos da Central Fixa para 10/12\. Algum deles é o mesmo trabalho\?$'):
            self.store.apply(card)
        answer(self.store, card, same_job=True, same_job_entry=self.afternoon)
        # A tarde (R$ 200) foi recebida; a manhã (R$ 100) continua a receber. Total R$ 300, contado uma vez.
        self.assertEqual(self.rows(), [('pending', 10000, DUE, None, WORK), ('received', 20000, DUE, PAID, WORK)])

    def test_no_with_the_list_seen_registers_another_job(self):
        answer(self.store, self.card('payment', '50'), same_job=False)
        self.assertEqual(self.totals()['recebido'] + self.totals()['a receber'], 35000)  # 100 + 200 + 50

    def test_stale_yes_from_another_device_is_refused_and_asked_again(self):
        # Celular: pergunta sobre a tarde. Antes da resposta, o computador cancela a tarde e lança outro trabalho de R$ 500.
        card = self.card('payment', '200')
        asked = question(lambda: self.store.apply(card))
        row = next(r for r in self.store.snapshot()['ledger'] if r['id'] == self.afternoon)
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': 'outro-aparelho'})
        answer(self.store, self.card('pending', '500'), same_job=False)
        before = self.financial()
        with self.assertRaises(SameJobQuestion) as again:
            self.store.apply(card, same_job=True, same_job_entry=self.afternoon, same_job_token=asked['token'])
        self.assertTrue(again.exception.question['stale'])
        self.assertTrue(str(again.exception).startswith('Os lançamentos desse dia mudaram depois da pergunta'))
        self.assertEqual(self.financial(), before)  # nada foi gravado: os R$ 500 não viram recebidos

    def test_stale_no_with_a_new_entry_of_the_day_is_asked_again(self):
        card = self.card('payment', '200')
        asked = question(lambda: self.store.apply(card))
        answer(self.store, self.card('pending', '300'), same_job=False)  # outro aparelho lança mais um trabalho do dia
        before = self.financial()
        with self.assertRaises(SameJobQuestion) as again:
            self.store.apply(card, same_job=False, same_job_token=asked['token'])
        self.assertEqual((again.exception.question['stale'], len(again.exception.question['candidates'])), (True, 3))
        self.assertEqual(self.financial(), before)

    def test_yes_on_an_entry_that_was_cancelled_meanwhile_is_refused(self):
        card = self.card('payment', '150', work='2026-12-09')
        self.store.apply(self.card('pending', '200', work='2026-12-09'))
        asked = question(lambda: self.store.apply(card))
        row = next(r for r in self.store.snapshot()['ledger'] if r['id'] == asked['entry_id'])
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': 'cancelado-no-outro'})
        before = self.financial()
        with self.assertRaisesRegex(ActionValidationError, 'mudaram depois da pergunta'):
            self.store.apply(card, same_job=True, same_job_entry=row['id'], same_job_token=asked['token'])
        self.assertEqual(self.financial(), before)

    def test_answer_without_the_proof_or_embedded_in_the_proposal_is_not_accepted(self):
        before = self.financial()
        for answer_kw in ({'same_job': True, 'same_job_entry': self.morning}, {'same_job': False}):
            with self.subTest(**answer_kw):
                with self.assertRaises(SameJobQuestion):
                    self.store.apply(self.card('payment', '100'), **answer_kw)  # sem a prova
                embedded = self.card('payment', '100', **answer_kw, same_job_token='inventado')
                with self.assertRaises(SameJobQuestion):
                    self.store.apply(embedded)  # a resposta gravada na proposta não vale
        self.assertEqual(self.financial(), before)
        with self.assertRaisesRegex(ValueError, 'Responda se é o mesmo trabalho'):
            self.store.apply(self.card('payment', '100'), same_job='sim')


class HourlyJobPaidBeforeThenScheduledTest(Base):
    def test_entry_registered_to_receive_and_paid_early_keeps_the_job_waiting_for_the_shift(self):
        # Revisão: a receber R$ 150 para 10/12, recebido em 05/12; depois agendado 10/12 por hora com "Sim". É pago antes do trabalho:
        # a agenda espera o turno (como no recebimento antecipado), e o turno pela agenda reaproveita o recebido.
        self.store.apply(self.card('pending', '150', source='Bar Hora'))
        entry = self.store.snapshot()['ledger'][0]
        self.store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': BOOK, 'request_key': 'receber-antes'})
        job = self.book(self.hourly, '150', same_job=True)
        self.assertEqual((self.job(job)['state'], self.job(job)['awaiting_shift']), ('worked', True))
        self.clock.return_value = WORK
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.hourly, 'agenda_id': job}))
        self.store.apply(self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE}))
        self.assertEqual(self.rows(), [('received', 15000, DUE, BOOK, WORK)])  # R$ 150 recebidos, nada novo


class EntryBeforeTheShiftTest(Base):
    """Decisão do dono (25/12, item 5): turno por hora sobre um valor lançado antes, com "Sim": a diferença fica a receber, pela mesma
    regra do pagamento lançado durante o turno; o total nunca passa do valor do turno e nada conta duas vezes."""

    def close_over(self, amount, kind='payment'):
        self.store.apply(self.card(kind, amount, source='Bar Hora', date=BOOK if kind == 'payment' else DUE))  # lançado antes do turno
        self.clock.return_value = WORK
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.hourly}))
        return answer(self.store, self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE}), same_job=True)

    def test_value_launched_before_and_smaller_than_the_shift(self):
        # 10h às 15h = 5h × R$ 30 = R$ 150. Lançados antes R$ 80 (recebidos): R$ 80 + R$ 70 a receber = R$ 150.
        message = self.close_over('80')
        self.assertIn('a diferença de R$ 70,00 entra a receber', message)
        self.assertEqual(self.rows(), [('pending', 7000, DUE, None, WORK), ('received', 8000, None, BOOK, WORK)])
        self.assertEqual(self.totals()['recebido'] + self.totals()['a receber'], 15000)

    def test_value_launched_before_and_bigger_than_the_shift(self):
        # Lançados antes R$ 200 a receber, turno de R$ 150: nada a receber é criado e o lançado mantém o próprio valor (R$ 200).
        message = self.close_over('200', kind='pending')
        self.assertTrue(message.startswith('Turno encerrado e ligado ao trabalho que já existia: R$ 200,00 da Bar Hora, a receber'), message)
        self.assertEqual(self.rows(), [('pending', 20000, DUE, None, WORK)])
        self.assertEqual(self.totals()['a receber'], 20000)

    def test_rt166_paid_more_than_the_shift_and_a_late_ticket(self):
        # RT166: R$ 200 recebidos antes; turno 10h às 15h = 5h × R$ 22 = R$ 110. Nada a receber é criado. Comanda tardia de R$ 330 (÷ 33 =
        # R$ 10): o turno vai a R$ 120, ainda abaixo dos R$ 200 recebidos; nada muda e nada conta duas vezes.
        self.store.apply(self.card('payment', '200', source='RT166', date=BOOK))
        self.clock.return_value = WORK
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': 'rt166'}))
        answer(self.store, self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE}), same_job=True)
        self.assertEqual(self.rows(), [('received', 20000, None, BOOK, WORK)])
        shift = self.store.snapshot()['ledger'][0]['shift_id']
        self.store.apply(self.store.proposal({'kind': 'tickets', 'shift_id': shift, 'amounts': ['330'], 'ticket_times': ['14:00']}))
        self.assertEqual(self.rows(), [('received', 20000, None, BOOK, WORK)])
        self.assertEqual((self.totals()['recebido'], self.totals()['a receber']), (20000, 0))


class ScheduledEntryDuringTheShiftTest(Base):
    def test_scheduled_entry_made_during_the_shift_becomes_pending_with_the_difference(self):
        # Turno por hora de 10h às 15h (5h × R$ 30 = R$ 150). Durante ele, R$ 50 programados para hoje. "Sim": os R$ 50 passam a a receber
        # (trabalho feito) e a diferença de R$ 100 entra a receber. Total R$ 150.
        self.clock.return_value = WORK
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.hourly}))
        self.store.apply(self.card('scheduled', '50', source='Bar Hora'))
        answer(self.store, self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE}), same_job=True)
        self.assertEqual(self.rows(), [('pending', 5000, DUE, None, WORK), ('pending', 10000, DUE, None, WORK)])
        self.assertEqual(self.totals()['a receber'], 15000)


class NotWorkedWithTheShiftOpenTest(Base):
    def test_not_worked_is_refused_while_the_linked_shift_is_open(self):
        job = self.book(self.hourly)
        self.clock.return_value = WORK
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.hourly, 'agenda_id': job}))
        before = self.financial()
        current = self.job(job)
        with self.assertRaisesRegex(ActionValidationError, r'^O turno deste trabalho está aberto\.'):
            self.store.command({'entity': 'agenda', 'action': 'cancel', 'id': job, 'revision': current['revision'], 'request_key': 'nao-trabalhei'})
        self.assertEqual(self.financial(), before)
        # Encerrado o turno (5h × R$ 30 = R$ 150), o trabalho está registrado uma vez e a agenda concluída.
        self.store.apply(self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE}))
        self.assertEqual((self.rows(), self.job(job)['state']), ([('pending', 15000, DUE, None, WORK)], 'worked'))


class ChatEarlyPaymentTest(Base):
    """Variante 1 da #58 pelo chat: o pagamento antecipado sem agenda leva o dia do trabalho, e o turno do dia pergunta."""

    def test_chat_card_keeps_the_work_day_and_the_shift_asks(self):
        self.clock.return_value = '2026-12-08'
        result = chat_rules.interpret('recebi 200 do bar hora hoje pelo freela do dia 10/12', self.store.snapshot())
        self.assertEqual((result['proposal']['kind'], result['proposal']['date'], result['proposal']['work_date']), ('payment', '2026-12-08', WORK))
        self.store.apply(self.store.proposal(result['proposal']))
        self.clock.return_value = WORK
        self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.hourly}))
        card = self.store.proposal({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE})
        asked = question(lambda: self.store.apply(card))
        self.assertEqual((asked['amount_cents'], asked['status']), (20000, 'received'))
        answer(self.store, card, same_job=True)  # "Sim": o recebido fica; nada novo (R$ 200 recebidos, nada a receber)
        self.assertEqual(self.rows(), [('received', 20000, None, '2026-12-08', WORK)])
        self.assertEqual((self.totals()['recebido'], self.totals()['a receber']), (20000, 0))


class FixedValueHasNoShiftTest(Base):
    def test_general_button_and_agenda_refuse_a_fixed_value_counter(self):
        job = self.book(self.fixed, '200')
        self.clock.return_value = WORK
        before = self.financial()
        for extra in ({}, {'agenda_id': job}, {'fixed_amount': '200'}):
            with self.subTest(**extra):
                with self.assertRaisesRegex(ValueError, 'valor fixo'):
                    self.store.apply(self.store.proposal({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.fixed, **extra}))
        self.assertEqual(self.financial(), before)
        self.assertIsNone(self.store.snapshot()['active_shift'])


if __name__ == '__main__':
    unittest.main()
