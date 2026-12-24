"""Uma chave de ação só repete a mesma solicitação; com outro conteúdo ela é recusada."""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

from domain import Store
from monthly_goals import MonthlyGoalError
from operations import ActionValidationError

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 50000})


class RequestKeyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        clock = patch('domain.today', return_value='2026-12-05')
        clock.start()
        self.addCleanup(clock.stop)

    def add(self, label, amount='100', kind='pending', day='2026-12-10'):
        self.store.apply(self.store.proposal({'kind': kind, 'source': 'Freela fictício', 'label': label, 'date': day,
                                              'amounts': [amount], 'income_category': 'freelance'}))
        return self.entry(label)

    def entry(self, label):
        return next(r for r in self.store.snapshot()['ledger'] if r['label'] == label)

    def tables(self):
        return self.store.export()['tables']

    def events(self):
        return self.tables()['action_events']

    def command(self, **fields):
        return self.store.command(fields)

    def cancel(self, row, key):
        return self.command(action='cancel', id=row['id'], revision=row['revision'], request_key=key)

    def agenda(self, key, **fields):
        return self.command(entity='agenda', action='create', request_key=key,
                            **{'state': 'possible', 'date': '2026-12-20', **fields})

    def test_same_key_cannot_cancel_a_second_entry(self):
        first, second = self.add('Primeiro'), self.add('Segundo')
        self.cancel(first, 'tecla-reutilizada')
        before = self.tables()
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.cancel(second, 'tecla-reutilizada')
        self.assertEqual(self.tables(), before)
        self.assertEqual(self.entry('Primeiro')['status'], 'cancelled')
        self.assertEqual(self.entry('Segundo')['status'], 'pending')

    def test_identical_request_is_still_a_harmless_repetition(self):
        row = self.add('Primeiro')
        done = self.cancel(row, 'mesma-solicitacao')
        before = self.tables()
        again = self.cancel(row, 'mesma-solicitacao')
        self.assertTrue(again['repeated'])
        self.assertEqual(again['event_id'], done['event_id'])
        refreshed = self.cancel(self.entry('Primeiro'), 'mesma-solicitacao')
        self.assertEqual((refreshed['repeated'], refreshed['event_id']), (True, done['event_id']))
        explicit = self.command(entity='ledger', action='cancel', id=row['id'], revision=0, request_key='mesma-solicitacao')
        self.assertTrue(explicit['repeated'])
        self.assertEqual(self.tables(), before)

    def test_same_key_and_entry_with_another_action_or_data_is_refused(self):
        row = self.add('Primeiro')
        self.command(action='edit', id=row['id'], revision=0, amount='150', request_key='editar')
        before = self.tables()
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.command(action='edit', id=row['id'], revision=0, amount='900', request_key='editar')
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.command(action='cancel', id=row['id'], revision=0, request_key='editar')
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.command(action='edit', id=row['id'], revision=0, amount='150', notes='outra nota', request_key='editar')
        self.assertEqual(self.tables(), before)
        self.assertEqual(self.entry('Primeiro')['amount_cents'], 15000)
        self.assertTrue(self.command(action='edit', id=row['id'], revision=0, amount='150', request_key='editar')['repeated'])

    def test_agenda_creation_repeats_only_with_the_same_data(self):
        created = self.agenda('criar-agenda')
        before = self.tables()
        again = self.agenda('criar-agenda')
        self.assertTrue(again['repeated'])
        self.assertEqual(again['event_id'], created['event_id'])
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.agenda('criar-agenda', date='2026-12-21')
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.agenda('criar-agenda', start_time='18:00')
        self.assertEqual(self.tables(), before)
        self.assertEqual([job['date'] for job in self.store.snapshot()['schedule']], ['2026-12-20'])

    def test_agenda_key_cannot_be_reused_for_a_ledger_entry_or_another_job(self):
        self.agenda('criar-agenda')
        self.agenda('outro-trabalho', date='2026-12-22')
        row = self.add('Primeiro')
        jobs = sorted(self.store.snapshot()['schedule'], key=lambda job: job['date'])
        self.command(entity='agenda', action='cancel', id=jobs[0]['id'], revision=0, request_key='cancelar-trabalho')
        before = self.tables()
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.command(entity='agenda', action='cancel', id=jobs[1]['id'], revision=0, request_key='cancelar-trabalho')
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.cancel(row, 'criar-agenda')
        self.assertEqual(self.tables(), before)
        states = {job['date']: job['state'] for job in self.store.snapshot()['schedule']}
        self.assertEqual(states, {'2026-12-20': 'cancelled', '2026-12-22': 'possible'})
        self.assertEqual(self.entry('Primeiro')['status'], 'pending')

    def test_undo_key_repeats_the_same_undo_and_refuses_another_event(self):
        first, second = self.add('Primeiro'), self.add('Segundo')
        one = self.cancel(first, 'cancelar-primeiro')
        two = self.cancel(second, 'cancelar-segundo')
        self.assertEqual(self.command(action='undo', event_id=one['event_id'], request_key='desfazer'), {'undone': True})
        before = self.tables()
        self.assertTrue(self.command(action='undo', event_id=one['event_id'], request_key='desfazer')['repeated'])
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.command(action='undo', event_id=two['event_id'], request_key='desfazer')
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.cancel(self.entry('Primeiro'), 'desfazer')
        self.assertEqual(self.tables(), before)
        self.assertEqual(self.entry('Primeiro')['status'], 'pending')
        self.assertEqual(self.entry('Segundo')['status'], 'cancelled')
        self.assertEqual(self.command(action='undo', event_id=two['event_id'], request_key='desfazer-segundo'), {'undone': True})
        self.assertEqual(self.entry('Segundo')['status'], 'pending')

    def test_undo_of_an_already_undone_event_keeps_its_own_key(self):
        row = self.add('Primeiro')
        other = self.add('Segundo')
        done = self.cancel(row, 'cancelar-primeiro')
        self.command(action='undo', event_id=done['event_id'], request_key='desfazer')
        self.assertEqual(self.command(action='undo', event_id=done['event_id'], request_key='segunda-aba'), {'repeated': True})
        self.assertEqual(self.command(action='undo', event_id=done['event_id'], request_key='segunda-aba'), {'repeated': True})
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.cancel(other, 'segunda-aba')
        self.assertEqual(self.entry('Segundo')['status'], 'pending')

    def test_keys_generated_by_the_system_are_never_a_repetition_of_a_request(self):
        """agenda-ledger:, linked:, undo-... e o identificador da proposta ficam em action_events."""
        with self.store.connection() as db:
            place = db.execute("SELECT id FROM workplaces WHERE mode='fixed'").fetchone()['id']
        self.agenda('criar-confirmado', state='confirmed', workplace_id=place, amount='200', payment_date='2026-12-22')
        job = self.store.snapshot()['schedule'][0]
        cancelled = self.command(entity='agenda', action='cancel', id=job['id'], revision=job['revision'], request_key='cancelar-agenda')
        self.command(action='undo', event_id=cancelled['event_id'], request_key='desfazer-agenda')
        proposal = self.store.proposal({'kind': 'payment', 'source': 'Freela fictício', 'label': 'Recebido', 'date': '2026-12-04',
                                        'amounts': ['80'], 'income_category': 'freelance', 'request_key': 'manual-recebido'})
        self.store.apply(proposal)
        derived = {event['request_key'] for event in self.events()}
        self.assertLessEqual({'agenda-ledger:cancelar-agenda', 'undo-agenda-ledger:desfazer-agenda', proposal}, derived)
        linked = self.store.snapshot()['schedule'][0]['entry_id']
        before = self.tables()
        for key in ('agenda-ledger:cancelar-agenda', 'undo-agenda-ledger:desfazer-agenda', proposal):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
                    self.command(action='notes', id=linked, revision=2, notes='não deve gravar', request_key=key)
                self.assertEqual(self.tables(), before)
        self.assertEqual(self.entry('Trabalho agendado de 2026-12-20')['notes'], '')

    def test_entry_linked_to_agenda_key_is_not_mistaken_for_a_request(self):
        with self.store.connection() as db:
            place = db.execute("SELECT * FROM workplaces WHERE mode='fixed'").fetchone()
        self.agenda('criar-confirmado', state='confirmed', workplace_id=place['id'])
        self.store.apply(self.store.proposal({'kind': 'pending', 'source': place['name'], 'label': 'Trabalho feito', 'date': '2026-12-22',
                                              'work_date': '2026-12-20', 'amounts': ['90'], 'income_category': 'freelance'}))
        row = self.entry('Trabalho feito')
        self.assertIn('linked:' + row['id'], {event['request_key'] for event in self.events()})
        before = self.tables()
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.cancel(row, 'linked:' + row['id'])
        self.assertEqual(self.tables(), before)
        self.assertEqual(self.entry('Trabalho feito')['status'], 'pending')

    def test_key_of_an_undone_action_does_not_answer_for_a_new_request(self):
        """Pedido feito agora, com a revisão atual, não pode receber o sucesso de uma ação já desfeita."""
        row = self.add('Primeiro')
        done = self.cancel(row, 'cancelar')
        self.command(action='undo', event_id=done['event_id'], request_key='desfazer')
        current = self.entry('Primeiro')
        self.assertEqual((current['status'], current['revision']), ('pending', 2))
        before = self.tables()
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.cancel(current, 'cancelar')
        self.assertEqual(self.tables(), before)
        self.assertEqual(self.entry('Primeiro')['status'], 'pending')
        # O reenvio do corpo original (mesma revisão) continua sendo só uma repetição.
        replay = self.cancel(row, 'cancelar')
        self.assertEqual((replay['repeated'], replay['event_id'], replay['undo_until']), (True, done['event_id'], None))
        self.assertEqual(self.tables(), before)
        self.cancel(current, 'cancelar-de-novo')
        self.assertEqual(self.entry('Primeiro')['status'], 'cancelled')

    def test_key_of_a_superseded_action_does_not_answer_for_a_new_request(self):
        row = self.add('Primeiro')
        self.command(action='edit', id=row['id'], revision=0, amount='150', request_key='editar')
        self.command(action='edit', id=row['id'], revision=1, amount='200', request_key='editar-outra')
        before = self.tables()
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.command(action='edit', id=row['id'], revision=2, amount='150', request_key='editar')
        self.assertEqual(self.tables(), before)
        self.assertEqual(self.entry('Primeiro')['amount_cents'], 20000)
        self.assertTrue(self.command(action='edit', id=row['id'], revision=0, amount='150', request_key='editar')['repeated'])

    def test_agenda_key_of_an_undone_action_does_not_answer_for_a_new_request(self):
        self.agenda('criar-agenda')
        job = self.store.snapshot()['schedule'][0]
        done = self.command(entity='agenda', action='cancel', id=job['id'], revision=0, request_key='cancelar-trabalho')
        self.command(action='undo', event_id=done['event_id'], request_key='desfazer-trabalho')
        current = self.store.snapshot()['schedule'][0]
        self.assertEqual((current['state'], current['revision']), ('possible', 2))
        before = self.tables()
        with self.assertRaisesRegex(ActionValidationError, 'Atualize a página'):
            self.command(entity='agenda', action='cancel', id=job['id'], revision=2, request_key='cancelar-trabalho')
        self.assertEqual(self.tables(), before)
        self.assertEqual(self.store.snapshot()['schedule'][0]['state'], 'possible')
        self.assertTrue(self.command(entity='agenda', action='cancel', id=job['id'], revision=0, request_key='cancelar-trabalho')['repeated'])

    def test_refused_request_leaves_the_key_free(self):
        row = self.add('Primeiro')
        with self.assertRaisesRegex(ActionValidationError, 'mudou em outra ação'):
            self.command(action='cancel', id=row['id'], revision=7, request_key='tentativa')
        self.cancel(row, 'tentativa')
        self.assertEqual(self.entry('Primeiro')['status'], 'cancelled')


class ProposalKeyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        clock = patch('domain.today', return_value='2026-12-05')
        clock.start()
        self.addCleanup(clock.stop)
        self.payload = {'kind': 'pending', 'source': 'Freela fictício', 'label': 'Exemplo', 'date': '2026-12-10', 'work_date': '2026-12-03',
                        'amounts': ['100'], 'income_category': 'freelance', 'notes': 'combinado por mensagem', 'request_key': 'proposta'}

    def test_same_key_with_changed_added_or_removed_fields_is_refused(self):
        ident = self.store.proposal(self.payload)
        before = self.store.export()['tables']
        self.assertEqual(self.store.proposal(dict(self.payload)), ident)
        changed = {**self.payload, 'amounts': ['900']}
        added = {**self.payload, 'fixed_amount': '50'}
        removed = {k: v for k, v in self.payload.items() if k != 'work_date'}
        without_notes = {k: v for k, v in self.payload.items() if k != 'notes'}
        for name, payload in (('alterado', changed), ('acrescentado', added), ('removido', removed), ('sem notas', without_notes)):
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, 'outros dados'):
                    self.store.proposal(payload)
        self.assertEqual(self.store.export()['tables'], before)
        self.store.apply(ident, expected_revision=0)
        row = self.store.snapshot()['ledger'][0]
        self.assertEqual((row['amount_cents'], row['work_on'], row['notes']), (10000, '2026-12-03', 'combinado por mensagem'))

    def test_ticket_proposal_pinned_to_the_open_shift_still_repeats(self):
        self.store.apply(self.store.proposal({'kind': 'start', 'date': '2026-12-04', 'start_time': '10:00', 'workplace_id': 'rt166'}))
        payload = {'kind': 'tickets', 'amounts': ['110', '220'], 'request_key': 'comandas'}
        ident = self.store.proposal(payload)
        self.assertEqual(self.store.proposal(dict(payload)), ident)
        with self.assertRaisesRegex(ValueError, 'outros dados'):
            self.store.proposal({**payload, 'amounts': ['110']})
        self.store.apply(ident)
        self.assertEqual(self.store.snapshot()['active_shift']['sales_cents'], 33000)

    def test_ticket_proposal_with_an_explicit_shift_repeats_only_for_that_shift(self):
        """A dispensa de shift_id vale só para o turno que o servidor preencheu, nunca para um turno informado."""
        shifts = []
        for day in ('2026-12-03', '2026-12-04'):
            self.store.apply(self.store.proposal({'kind': 'start', 'date': day, 'start_time': '10:00', 'workplace_id': 'rt166'}))
            shifts.append(self.store.snapshot()['active_shift']['id'])
            self.store.apply(self.store.proposal({'kind': 'close', 'date': day, 'end_time': '14:00'}))
        payload = {'kind': 'tickets', 'shift_id': shifts[0], 'amounts': ['110'], 'ticket_times': ['12:30'], 'request_key': 'comandas-do-turno'}
        ident = self.store.proposal(payload)
        before = self.store.export()['tables']
        self.assertEqual(self.store.proposal(dict(payload)), ident)
        with self.assertRaisesRegex(ValueError, 'outros dados'):
            self.store.proposal({**payload, 'shift_id': shifts[1]})
        self.assertEqual(self.store.export()['tables'], before)
        self.store.apply(ident)
        sales = {row['shift_id']: row['shift_detail']['sales_cents'] for row in self.store.snapshot()['ledger']}
        self.assertEqual(sales, {shifts[0]: 11000, shifts[1]: 0})

    def test_applied_proposal_is_not_applied_again_with_other_amounts(self):
        ident = self.store.proposal(self.payload)
        self.store.apply(ident)
        before = self.store.export()['tables']
        message = self.store.apply(ident, ['900'])
        self.assertIn('já foi registrado', message)
        after = self.store.export()['tables']
        self.assertEqual(after['ledger'], before['ledger'])
        self.assertEqual(after['action_events'], before['action_events'])
        self.assertEqual(self.store.snapshot()['ledger'][0]['amount_cents'], 10000)

    def test_monthly_goal_key_with_other_content_is_refused(self):
        self.store.manage_monthly_goal('update', '2026-12', '600', request_key='meta-mensal', expected=50000)
        self.assertTrue(self.store.manage_monthly_goal('update', '2026-12', '600', request_key='meta-mensal', expected=50000)['repeated'])
        before = self.store.export()['tables']
        with self.assertRaisesRegex(MonthlyGoalError, 'já foi utilizada'):
            self.store.manage_monthly_goal('update', '2026-12', '900', request_key='meta-mensal', expected=60000)
        self.assertEqual(self.store.export()['tables'], before)
        self.assertEqual(self.store.snapshot()['monthly_goals']['2026-12'], 60000)


class RequestKeyHttpTest(unittest.TestCase):
    def test_reused_key_is_reported_to_the_owner_and_changes_nothing(self):
        from cloud_app import CloudApplication, SESSION_COOKIE
        with tempfile.TemporaryDirectory() as folder, patch('domain.today', return_value='2026-12-05'):
            root = Path(folder)
            Store(folder, copy.deepcopy(CONFIG))
            (root / 'config.json').write_text(json.dumps(CONFIG))
            password = 'senha-ficticia-apenas-teste'
            salt = bytes(range(16))
            (root / 'owner-auth.json').write_text(json.dumps({'salt': salt.hex(), 'iterations': 600000,
                'password_hash': hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600000).hex()}))
            app = CloudApplication(folder, 'https://example.test')

            def request(path, payload=None, cookie=''):
                body = json.dumps(payload).encode() if payload is not None else b''
                result = {}
                env = {'PATH_INFO': path, 'REQUEST_METHOD': 'POST' if payload is not None else 'GET', 'HTTP_HOST': 'example.test',
                       'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie, 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
                       'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': '127.0.0.1'}

                def start(status, headers):
                    result.update(status=int(status.split()[0]), headers=dict(headers))
                result['body'] = json.loads(b''.join(app(env, start)))
                return result

            login = request('/entrar', {'password': password})
            cookie = SimpleCookie()
            cookie.load(login['headers']['Set-Cookie'])
            header = SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value
            for label in ('Primeiro', 'Segundo'):
                proposal = request('/api/propose', {'kind': 'pending', 'source': 'Freela fictício', 'label': label, 'date': '2026-12-10',
                                                    'amounts': ['100'], 'income_category': 'freelance', 'request_key': 'http-' + label}, header)
                self.assertEqual(request('/api/apply', {'id': proposal['body']['id'], 'revision': 0}, header)['status'], 200)
            rows = {r['label']: r for r in request('/api/state', cookie=header)['body']['ledger']}
            first = {'action': 'cancel', 'id': rows['Primeiro']['id'], 'revision': 0, 'request_key': 'http-tecla'}
            self.assertEqual(request('/api/action', first, header)['status'], 200)
            again = request('/api/action', first, header)
            self.assertEqual(again['status'], 200)
            self.assertTrue(again['body']['repeated'])
            refused = request('/api/action', {**first, 'id': rows['Segundo']['id']}, header)
            self.assertEqual(refused['status'], 400)
            self.assertIn('Atualize a página', refused['body']['error'])
            rows = {r['label']: r['status'] for r in request('/api/state', cookie=header)['body']['ledger']}
            self.assertEqual(rows, {'Primeiro': 'cancelled', 'Segundo': 'pending'})
            changed = request('/api/propose', {'kind': 'pending', 'source': 'Freela fictício', 'label': 'Primeiro', 'date': '2026-12-10',
                                               'amounts': ['999'], 'income_category': 'freelance', 'request_key': 'http-Primeiro'}, header)
            self.assertEqual(changed['status'], 400)
            self.assertIn('outros dados', changed['body']['error'])


if __name__ == '__main__':
    unittest.main()
