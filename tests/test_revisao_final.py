"""Achados da revisão final da main: dupla contagem, edição da agenda, chat em vários processos, redirecionamento e escala.

Banco temporário, dados fictícios e nenhuma chamada de rede.
"""
import copy
import io
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import server
from cloud_app import CloudApplication
from domain import Store, money
from same_job_answer import command, legacy_fixed_shift
from test_chat_flow import CONFIG, TODAY, RouteCase

PLACE = 'Bar Exemplo'
WORK, DUE = TODAY, '2026-12-28'


class Case(RouteCase):
    """Hospedagem de mentira (rota /api/chat, /api/propose, /api/apply e /api/action) com o local fictício de valor fixo."""

    def place_id(self):
        return next(p['id'] for p in self.state()['workplaces'] if p['name'] == PLACE)

    def apply(self, payload, **answer):
        card = self.request('/api/propose', payload)
        self.assertEqual(card['status'], 200, card['body'])
        return self.answer(card['body']['id'], **answer)

    def answer(self, card, same_job=None, same_job_entry=None):
        """Confirma como a tela: sem resposta; se o painel pergunta "É o mesmo trabalho?" (issue #58), responde com a prova da pergunta."""
        done = self.request('/api/apply', {'id': card})
        if same_job is None or done['status'] == 200 or 'question' not in done['body']:
            return done
        asked = done['body']['question']
        entry = (same_job_entry or asked['entry_id']) if same_job else None
        return self.request('/api/apply', {'id': card, 'same_job': same_job, 'same_job_entry': entry, 'same_job_token': asked['token']})

    def ok(self, payload):
        done = self.apply(payload)
        self.assertEqual(done['status'], 200, done['body'])
        return done['body']['message']

    def action(self, payload):
        self.keys += 1
        done = self.request('/api/action', {'request_key': f'acao-{self.keys}', **payload})
        self.assertEqual(done['status'], 200, done['body'])
        return done['body']

    def entry(self, kind, amount='200', work=WORK, due=DUE, received=None):
        payload = {'kind': kind, 'source': 'bar exemplo', 'amounts': [amount], 'date': received or due, 'work_date': work,
                   'label': 'Registro fictício', 'income_category': 'freelance'}
        return self.ok(payload)

    def book(self, amount=None, day=WORK, due=DUE):
        self.action({'entity': 'agenda', 'action': 'create', 'state': 'confirmed', 'workplace_id': self.place_id(), 'date': day,
                     **({'amount': amount, 'payment_date': due} if amount else {})})
        return self.state()['schedule'][-1]

    def shift(self, amount='200', agenda=None, day=WORK, **answer):
        # answer: a resposta de "É o mesmo trabalho?" (issue #58), same_job e same_job_entry, enviada na confirmação com a prova.
        # O local é de valor fixo: turno só por hora (regra do dono), o início é recusado; o turno aberto numa versão anterior encerra.
        start = {'kind': 'start', 'date': day, 'start_time': '10:00', 'workplace_id': self.place_id(), 'fixed_amount': amount}
        if agenda:
            start['agenda_id'] = agenda
        self.assertEqual(self.apply(start)['status'], 400)
        legacy_fixed_shift(self.store, self.place_id(), day, '10:00', money(amount))
        return self.apply({'kind': 'close', 'date': day, 'end_time': '15:00'}, **answer)

    def active(self, state=None):
        state = state or self.state()
        return [r for r in state['ledger'] if r['source'] == PLACE and r['status'] != 'cancelled']

    def tables(self):
        exported = self.store.export()['tables']
        return {name: exported[name] for name in ('ledger', 'entry_versions', 'agenda', 'job_dates', 'shifts')}


class CloseReusesTheSameJobTest(Case):
    """Achado 1: o fechamento do turno reaproveita o lançamento do mesmo trabalho feito antes, sem agenda."""

    def assert_single_pending(self, total=20000, due=DUE):
        state = self.state()
        rows = self.active(state)
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual((rows[0]['status'], rows[0]['amount_cents'], rows[0]['due_on'], rows[0]['work_on']), ('pending', total, due, WORK))
        self.assertTrue(rows[0]['shift_id'])
        self.assertEqual((state['pending_cents'], state['monthly_pending_cents']), (total, total))
        return rows[0]

    def test_job_registered_in_chat_then_shift_counts_once(self):
        for text in ('vou trabalhar no Bar Exemplo hoje por 200, pagam dia 28/12', 'agendar freela de 200 no bar exemplo dia 23/12, pagam dia 28/12'):
            with self.subTest(text=text):
                self.say(text)
                self.assertEqual(self.confirm()['status'], 200)
                self.assertEqual(self.state()['pending_cents'], 20000)
                closed = self.shift(same_job=True)
                self.assertEqual(closed['status'], 200, closed['body'])
                self.assertIn('ligado ao trabalho que já existia', closed['body']['message'])
                self.assert_single_pending()
                self.tearDown_case()

    def tearDown_case(self):
        """Volta a uma base vazia para a próxima variação."""
        self.doCleanups()
        self.setUp()

    def test_scheduled_from_the_form_then_shift_counts_once(self):
        self.entry('scheduled')
        self.assertEqual(self.shift(same_job=True)['status'], 200)
        self.assert_single_pending()

    def test_agenda_without_value_and_scheduled_entry_then_shift_from_the_agenda(self):
        job = self.book()
        self.entry('scheduled')
        self.assertEqual(self.state()['schedule'][0]['state'], 'confirmed')  # agendado não conclui a agenda
        # Local de valor fixo: o turno pela agenda é recusado (issue #45) e o botão geral acha o trabalho pelo local e dia.
        self.assertEqual(self.apply({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': self.place_id(), 'fixed_amount': '200', 'agenda_id': job['id']})['status'], 400)
        self.assertEqual(self.shift(same_job=True)['status'], 200)
        entry = self.assert_single_pending()
        linked = self.state()['schedule'][0]
        self.assertEqual((linked['state'], linked['entry_id']), ('worked', entry['id']))

    def test_received_without_agenda_is_not_touched_by_the_shift(self):
        # Sem agenda, não dá para saber se foi pagamento antecipado deste trabalho ou outro trabalho do dia já pago: o painel pergunta
        # (issue #58). "Não": o recebido fica como está e o turno é outro trabalho.
        self.entry('payment', received='2026-12-22')
        paid = self.active()[0]
        asked = self.shift()
        self.assertEqual((asked['status'], asked['body']['question']['entry_id']), (400, paid['id']))
        card = next(p['id'] for p in self.state()['pending_proposals'] if p['kind'] == 'close')
        self.assertEqual(self.request('/api/apply', {'id': card, 'same_job': False, 'same_job_token': asked['body']['question']['token']})['status'], 200)
        rows = self.active()
        self.assertEqual(next(r for r in rows if r['id'] == paid['id'])['status'], 'received')
        self.assertIsNone(next(r for r in rows if r['id'] == paid['id'])['shift_id'])
        self.assertEqual(len(rows), 2)

    def test_entry_tied_to_an_agenda_follows_the_agenda_rule(self):
        # Issue #45: trabalho registrado pela agenda (concluída) e turno do mesmo local e dia: é o mesmo trabalho. O turno reaproveita o
        # lançamento; nada conta duas vezes.
        self.book()
        self.entry('pending')
        self.assertEqual(self.state()['schedule'][0]['state'], 'worked')
        self.assertEqual(self.shift(same_job=True)['status'], 200)
        self.assertEqual([(r['amount_cents'], bool(r['shift_id'])) for r in self.active()], [(20000, True)])

    def test_two_entries_of_the_day_ask_which_one_is_the_same_job(self):
        self.entry('pending', amount='200')
        second = self.apply({'kind': 'pending', 'source': 'bar exemplo', 'amounts': ['150'], 'date': DUE, 'work_date': WORK, 'label': 'Registro fictício',
                             'income_category': 'freelance'}, same_job=False)
        self.assertEqual(second['status'], 200)
        chosen = next(r for r in self.active() if r['amount_cents'] == 15000)
        legacy_fixed_shift(self.store, self.place_id(), WORK, '10:00', 15000)
        # A pergunta mostra os dois; "Sim" sem dizer qual: a pergunta volta e nada é gravado.
        asked = self.apply({'kind': 'close', 'date': WORK, 'end_time': '15:00'})
        self.assertEqual((asked['status'], len(asked['body']['question']['candidates'])), (400, 2))
        self.assertEqual(asked['body']['error'], 'Já existem 2 lançamentos da Bar Exemplo para 23/12. Algum deles é o mesmo trabalho?')
        card = next(p['id'] for p in self.state()['pending_proposals'] if p['kind'] == 'close')
        token = asked['body']['question']['token']
        vague = self.request('/api/apply', {'id': card, 'same_job': True, 'same_job_token': token})
        self.assertEqual(vague['status'], 400)
        self.assertEqual(self.request('/api/apply', {'id': card, 'same_job': True, 'same_job_entry': chosen['id'], 'same_job_token': token})['status'], 200)
        rows = sorted((r['amount_cents'], bool(r['shift_id'])) for r in self.active())
        self.assertEqual(rows, [(15000, True), (20000, False)])

    def test_other_day_other_place_cancelled_and_salary_are_not_reused(self):
        self.entry('pending', work='2026-12-22')
        self.ok({'kind': 'pending', 'source': 'Outro Bar', 'amounts': ['90'], 'date': DUE, 'work_date': WORK, 'label': 'Fictício', 'income_category': 'freelance'})
        self.ok({'kind': 'pending', 'source': PLACE, 'amounts': ['80'], 'date': DUE, 'work_date': WORK, 'label': 'Fictício', 'income_category': 'project'})
        self.entry('pending', amount='70')
        row = next(r for r in self.active() if r['amount_cents'] == 7000)
        self.action({'action': 'cancel', 'id': row['id'], 'revision': row['revision']})
        self.assertEqual(self.shift()['status'], 200)
        mine = [r for r in self.active() if r['shift_id']]
        self.assertEqual([(r['amount_cents'], r['label'][:8]) for r in mine], [(20000, 'Turno de')])
        self.assertEqual(len(self.active()), 3)  # o de outro dia, o de projeto e o do turno


class ScheduledRespectsTheAgendaTest(Case):
    """Achado 2: o formulário (agendado) também é recusado quando a agenda do local e dia já tem lançamento."""

    def test_scheduled_for_a_job_already_on_the_agenda_is_refused(self):
        self.book(amount='200', day='2026-12-27')
        before = self.tables()
        refused = self.apply({'kind': 'scheduled', 'source': PLACE, 'amounts': ['200'], 'date': DUE, 'work_date': '2026-12-27',
                              'label': 'Registro fictício', 'income_category': 'freelance'})
        self.assertEqual(refused['status'], 400)
        self.assertEqual(refused['body']['error'], 'Já existe R$ 200,00 da Bar Exemplo para 27/12. É o mesmo trabalho?')
        self.assertEqual(self.tables(), before)
        state = self.state()
        self.assertEqual((state['pending_cents'], state['monthly_pending_cents']), (20000, 20000))

    def test_scheduled_for_a_job_paid_before_is_refused(self):
        job = self.book(amount='200', day='2026-12-27')
        row = next(r for r in self.active() if r['id'] == job['entry_id'])
        self.action({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'date': '2026-12-22'})
        before = self.tables()
        refused = self.apply({'kind': 'scheduled', 'source': PLACE, 'amounts': ['200'], 'date': DUE, 'work_date': '2026-12-27',
                              'label': 'Registro fictício', 'income_category': 'freelance'})
        self.assertEqual(refused['status'], 400)
        self.assertEqual((refused['body']['error'], refused['body']['question']['status']), ('Já existe R$ 200,00 da Bar Exemplo para 27/12. É o mesmo trabalho?', 'received'))
        self.assertEqual(self.tables(), before)

    def test_scheduled_with_an_agenda_without_value_is_accepted_and_does_not_conclude_it(self):
        self.book(day='2026-12-27')
        self.entry('scheduled', work='2026-12-27')
        state = self.state()
        self.assertEqual(state['schedule'][0]['state'], 'confirmed')
        self.assertNotIn('entry_id', state['schedule'][0])
        self.assertEqual(state['pending_cents'], 20000)


class AgendaEditKeepsTheEntryTest(Case):
    """Achado 3: editar a agenda não devolve o lançamento ao valor e à previsão antigos."""

    def setUp(self):
        super().setUp()
        self.job = self.book(amount='300', day='2026-12-27', due='2026-12-30')
        row = next(r for r in self.active() if r['id'] == self.job['entry_id'])
        self.action({'action': 'reschedule', 'id': row['id'], 'revision': row['revision'], 'date': '2027-01-05'})
        row = next(r for r in self.active() if r['id'] == self.job['entry_id'])
        self.action({'action': 'edit', 'id': row['id'], 'revision': row['revision'], 'amount': '350'})

    def edited(self):
        state = self.state()
        row = next(r for r in self.active(state) if r['id'] == self.job['entry_id'])
        return state, row, state['schedule'][0]

    def test_agenda_shows_the_value_and_forecast_of_its_entry(self):
        state, row, job = self.edited()
        self.assertEqual((job['agreed_cents'], job['due_on']), (35000, '2027-01-05'))
        self.assertEqual(state['pending_cents'], 0)  # vence em 2027, fora da meta de 2026

    def test_changing_only_the_day_keeps_value_and_forecast(self):
        for dialog in (True, False):
            with self.subTest(dialog=dialog):
                state, row, job = self.edited()
                # O diálogo da central reenvia o que mostra; um pedido mínimo traz só a data.
                shown = {'amount': f"{job['agreed_cents'] / 100:.2f}".replace('.', ','), 'payment_date': job['due_on'], 'start_time': ''} if dialog else {}
                day = '2026-12-28' if dialog else '2026-12-29'
                self.action({'entity': 'agenda', 'action': 'edit', 'id': job['id'], 'revision': job['revision'], 'workplace_id': self.place_id(), 'date': day, **shown})
                state, row, job = self.edited()
                self.assertEqual((row['amount_cents'], row['due_on'], row['work_on'], row['status']), (35000, '2027-01-05', day, 'scheduled'))
                self.assertEqual((job['date'], job['agreed_cents'], job['due_on']), (day, 35000, '2027-01-05'))
                self.assertEqual((state['pending_cents'], state['monthly_pending_cents']), (0, 0))

    def test_changing_value_or_forecast_in_the_agenda_still_reaches_the_entry(self):
        state, row, job = self.edited()
        self.action({'entity': 'agenda', 'action': 'edit', 'id': job['id'], 'revision': job['revision'], 'workplace_id': self.place_id(),
                     'date': job['date'], 'amount': '400', 'payment_date': '2026-12-31'})
        state, row, job = self.edited()
        self.assertEqual((row['amount_cents'], row['due_on']), (40000, '2026-12-31'))
        self.assertEqual((job['agreed_cents'], job['due_on']), (40000, '2026-12-31'))
        self.assertEqual(state['pending_cents'], 40000)


class ChatAcrossProcessesTest(Case):
    """Achado 6: o reenvio da mesma mensagem em outro processo não gera um segundo cartão."""

    def test_same_key_in_two_processes_makes_one_card(self):
        other = CloudApplication(Path(self.tmp.name), 'https://example.test')  # outra trava em memória, como outro processo
        self.assertIsNot(other.server.chat_lock, self.app.server.chat_lock)
        original, entered = server.ask_model, threading.Event()

        def slow(*args, **kwargs):
            entered.set()
            time.sleep(0.6)  # a primeira ainda responde quando o reenvio chega
            return original(*args, **kwargs)

        results = []
        payload = {'text': 'recebi 150 do Bar Exemplo hoje', 'photo_ids': [], 'request_key': 'chat-retry-1'}

        def send(app):
            saved, self.app = self.app, app
            try:
                results.append(self.request('/api/chat', payload))
            finally:
                self.app = saved

        with patch('server.ask_model', side_effect=slow):
            first = threading.Thread(target=send, args=(self.app,))
            first.start()
            self.assertTrue(entered.wait(5))
            second = threading.Thread(target=send, args=(other,))
            second.start()
            first.join(10)
            second.join(10)
        # O reenvio que chega enquanto a primeira ainda responde não espera: recebe 409 na hora, para tentar de novo.
        self.assertEqual(sorted(r['status'] for r in results), [200, 409])
        self.assertEqual(next(r['body'] for r in results if r['status'] == 409), {'error': server.CHAT_BUSY})
        # Tentando de novo depois da resposta, em qualquer processo, é repetição: nada é gravado de novo.
        send(other)
        self.assertEqual(results[-1]['body'], {'ok': True, 'repeated': True})
        state = self.state()
        self.assertEqual(len(state['pending_proposals']), 1)
        self.assertEqual([m['role'] for m in state['messages']], ['user', 'assistant'])
        with self.store.connection() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM meta WHERE key LIKE 'chat_request:%'").fetchone())

    def test_failed_message_releases_the_key_and_can_be_sent_again(self):
        with patch('server.ask_model', side_effect=RuntimeError('falha simulada')):
            self.assertEqual(self.say('recebi 150 do Bar Exemplo hoje', key='mesma-chave')['status'], 500)
        sent = self.say('recebi 150 do Bar Exemplo hoje', key='mesma-chave')
        self.assertEqual((sent['status'], sent['body'].get('repeated')), (200, None))
        self.assertEqual(self.say('recebi 150 do Bar Exemplo hoje', key='mesma-chave')['body'].get('repeated'), True)
        self.assertEqual(len(self.state()['pending_proposals']), 1)

    def test_reservation_left_by_a_dead_process_expires(self):
        with self.store.connection() as db:
            db.execute("INSERT INTO meta VALUES('chat_request:velha','2026-01-01T00:00:00-03:00')")
        sent = self.say('recebi 150 do Bar Exemplo hoje', key='velha')
        self.assertEqual((sent['status'], sent['body'].get('repeated')), (200, None))
        self.assertEqual(len(self.state()['pending_proposals']), 1)


class RedirectHeaderTest(Case):
    """Achado 5: o caminho do pedido em HTTP não abre cabeçalhos novos no redirecionamento."""

    def test_line_breaks_in_the_path_are_encoded(self):
        result = {}
        env = {'PATH_INFO': '/x\r\nSet-Cookie: a=b', 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'http',
               'wsgi.input': io.BytesIO(b''), 'REMOTE_ADDR': '127.0.0.1'}
        self.app(env, lambda status, headers: result.update(status=status, headers=headers))
        self.assertTrue(result['status'].startswith('308'))
        location = dict(result['headers'])['Location']
        self.assertEqual(location, 'https://example.test/x%0D%0ASet-Cookie:%20a=b')
        self.assertFalse(any('\r' in v or '\n' in v for k, v in result['headers']))
        self.assertNotIn('Set-Cookie', dict(result['headers']))

    def test_ordinary_paths_keep_the_same_address(self):
        for path in ('/', '/entrar', '/api/state', '/a%20b'):
            result = {}
            env = {'PATH_INFO': path, 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'http', 'wsgi.input': io.BytesIO(b'')}
            self.app(env, lambda status, headers: result.update(headers=dict(headers)))
            self.assertEqual(result['headers']['Location'], 'https://example.test' + path)


class ReviewSkillFindingsTest(Case):
    """Achados da revisão do diff: comanda esquecida na RT166, pagamento com o dia do trabalho e mensagens de validação."""

    def test_rt166_closed_from_the_dialog_still_accepts_a_forgotten_ticket(self):
        self.ok({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': 'rt166'})
        self.ok({'kind': 'tickets', 'amounts': ['330']})
        # O diálogo manda o total só de leitura, igual à soma das comandas.
        self.ok({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE, 'closed_total': '330,00'})
        row = next(r for r in self.state()['ledger'] if r['source'] == 'RT166')
        self.assertEqual(row['shift_detail']['sales_cents'], 33000)
        self.ok({'kind': 'tickets', 'shift_id': row['shift_id'], 'amounts': ['660'], 'ticket_times': ['14:00']})
        after = next(r for r in self.state()['ledger'] if r['id'] == row['id'])
        self.assertEqual(after['shift_detail']['sales_cents'], 99000)
        self.assertEqual(after['amount_cents'], row['amount_cents'] + 2000)  # 660 / 11 / 3 = 20
        with self.store.connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM shift_settlements').fetchone()[0], 0)

    def test_rt166_closed_with_another_total_stays_consolidated(self):
        self.ok({'kind': 'start', 'date': WORK, 'start_time': '10:00', 'workplace_id': 'rt166'})
        self.ok({'kind': 'close', 'date': WORK, 'end_time': '15:00', 'payment_date': DUE, 'closed_total': '330,00'})
        row = next(r for r in self.state()['ledger'] if r['source'] == 'RT166')
        refused = self.apply({'kind': 'tickets', 'shift_id': row['shift_id'], 'amounts': ['660'], 'ticket_times': ['14:00']})
        self.assertEqual(refused['status'], 400)
        self.assertIn('total consolidado', refused['body']['error'])

    def test_payment_with_the_work_day_waits_for_the_shift_and_counts_once(self):
        self.book()
        self.entry('payment', received=WORK)
        job = self.state()['schedule'][0]
        self.assertEqual((job['state'], job['awaiting_shift']), ('worked', True))
        closed = self.shift(same_job=True)
        self.assertEqual(closed['status'], 200, closed['body'])
        self.assertIn('recebido em 23/12', closed['body']['message'])
        rows = self.active()
        self.assertEqual([(r['status'], r['amount_cents'], bool(r['shift_id'])) for r in rows], [('received', 20000, True)])
        self.assertFalse(self.state()['schedule'][0]['awaiting_shift'])

    def test_payment_after_the_work_day_is_not_an_early_payment(self):
        self.book(day='2026-12-22')
        self.entry('payment', work='2026-12-22', received=WORK)
        self.assertEqual((self.state()['schedule'][0]['state'], self.state()['schedule'][0]['awaiting_shift']), ('worked', False))

    def test_rule_messages_reach_the_screen_in_the_hosting(self):
        self.entry('pending')
        row = self.active()[0]
        refused = self.apply({'kind': 'receive', 'entry_id': row['id'], 'date': WORK, 'notes': 'x' * 3001})
        self.assertEqual(refused['status'], 400)
        self.assertEqual(refused['body']['error'], 'As notas devem ser um texto de até 3.000 caracteres.')


class LargeBaseTest(unittest.TestCase):
    """Achados 7 e 8: índice do histórico e reconciliação da agenda sem reler a tabela inteira a cada agenda."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_history_lookup_by_record_uses_an_index(self):
        store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        with store.connection() as db:
            plan = ' '.join(r['detail'] for r in db.execute("EXPLAIN QUERY PLAN SELECT request_key,after_json FROM action_events WHERE entity='agenda' AND entity_id=? AND undone=0", ('x',)))
        self.assertIn('action_events_entity', plan)

    def test_reconciliation_reads_the_agenda_once(self):
        store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        place = store.add_workplace({'name': PLACE, 'mode': 'fixed', 'amount': '100'})
        total = 60
        for i in range(total):
            # Mais de um trabalho no mesmo dia: o agendamento pergunta "É o mesmo trabalho?" (issue #58); aqui é outro ("Não").
            command(store, {'entity': 'agenda', 'action': 'create', 'request_key': f'agenda-{i}', 'state': 'confirmed', 'workplace_id': place,
                            'date': f'2026-12-{1 + i % 28:02}', 'amount': '100', 'payment_date': DUE, 'same_job': False})
        # Base antiga: lançamentos recebidos por fora, com a agenda ainda confirmada (a reconciliação conclui na abertura).
        with store.connection() as db:
            db.execute("UPDATE ledger SET status='received',received_on='2026-12-20'")
        statements = []
        connect = sqlite3.connect

        def traced(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(statements.append)
            return db

        with patch('sqlite3.connect', side_effect=traced):
            store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        full = [s for s in statements if s.strip() == 'SELECT * FROM agenda']
        self.assertLessEqual(len(full), 2, len(full))
        self.assertEqual({job['state'] for job in store.snapshot('2026-12-23')['schedule']}, {'worked'})
        self.assertEqual(len(store.snapshot('2026-12-23')['schedule']), total)


if __name__ == '__main__':
    unittest.main()
