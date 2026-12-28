import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from domain import Store, TZ
from acesso_ficticio import criar_acesso, corpo

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={})


class ClosedShiftTicketsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.day = (datetime.now(TZ).date() - timedelta(days=2)).isoformat()
        self.store.apply(self.store.proposal({'kind': 'start', 'date': self.day, 'start_time': '10:00', 'workplace_id': 'rt166'}))
        self.store.apply(self.store.proposal({'kind': 'close', 'date': self.day, 'end_time': '15:00'}))
        with self.store.connection() as db:
            self.shift = dict(db.execute('SELECT * FROM shifts').fetchone())

    def entry(self):
        return next(r for r in self.store.snapshot()['ledger'] if r['shift_id'] == self.shift['id'])

    def add(self, ref, amount='330,00'):
        proposal = self.store.proposal({'kind': 'tickets', 'shift_id': self.shift['id'], 'amounts': [amount],
                                        'ticket_refs': [ref], 'ticket_times': ['12:30']})
        return self.store.apply(proposal)

    def test_numbered_ticket_can_be_added_to_closed_shift_without_open_shift(self):
        self.assertEqual(self.shift['status'], 'closed')
        self.assertIsNone(self.store.snapshot()['active_shift'])
        hourly = self.entry()['amount_cents']
        self.assertEqual(hourly, 5 * 2200)
        self.add('A1')
        commission = round(33000 / self.shift['commission_divisor'])
        self.assertEqual(self.entry()['amount_cents'], hourly + commission)
        self.assertEqual(self.entry()['status'], 'pending')

    def test_shift_detail_carries_the_client_of_the_shift(self):
        # Limpeza da #16: a tela mostra "Comandas" pelo cliente do turno (rt166), não pelo nome da origem do lançamento.
        self.assertEqual(self.entry()['shift_detail']['workplace_id'], 'rt166')

    def test_duplicate_reference_is_checked_against_the_target_shift(self):
        self.add('A1')
        amount = self.entry()['amount_cents']
        with self.assertRaisesRegex(ValueError, 'já está nesse turno'):
            self.add('A1')
        self.assertEqual(self.entry()['amount_cents'], amount)

    def test_invalid_ticket_time_has_a_clear_message(self):
        proposal = self.store.proposal({'kind': 'tickets', 'shift_id': self.shift['id'], 'amounts': ['50,00'], 'ticket_times': ['20h3']})
        with self.assertRaisesRegex(ValueError, 'como 20:30'):
            self.store.apply(proposal)
        self.assertEqual(self.entry()['amount_cents'], 5 * 2200)

    def test_ticket_proposal_ignores_a_date_it_does_not_use(self):
        proposal = self.store.proposal({'kind': 'tickets', 'shift_id': self.shift['id'], 'amounts': ['330,00'], 'date': '20/12/2026'})
        self.store.apply(proposal)
        self.assertGreater(self.entry()['amount_cents'], 5 * 2200)


class ConsolidatedShiftTest(unittest.TestCase):
    def test_loose_ticket_cannot_erase_consolidated_total(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder, copy.deepcopy(CONFIG))
            day = (datetime.now(TZ).date() - timedelta(days=2)).isoformat()
            store.apply(store.proposal({'kind': 'start', 'date': day, 'start_time': '10:00', 'workplace_id': 'rt166'}))
            store.apply(store.proposal({'kind': 'close', 'date': day, 'end_time': '15:00', 'closed_total': '3300,00'}))
            entry = store.snapshot()['ledger'][0]
            proposal = store.proposal({'kind': 'tickets', 'shift_id': entry['shift_id'], 'amounts': ['330,00']})
            with self.assertRaisesRegex(ValueError, 'total consolidado'):
                store.apply(proposal)
            after = store.snapshot()['ledger'][0]
            self.assertEqual(after['amount_cents'], entry['amount_cents'])
            with store.connection() as db:
                self.assertEqual(db.execute('SELECT total_cents FROM shift_settlements').fetchone()[0], 330000)


class CloudMessagesTest(unittest.TestCase):
    def test_validation_reasons_reach_the_owner_and_login_feedback_is_clear(self):
        import hashlib
        import io
        from http.cookies import SimpleCookie
        from cloud_app import CloudApplication, SESSION_COOKIE
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            Store(folder, copy.deepcopy(CONFIG))
            (root / 'config.json').write_text(json.dumps(CONFIG))
            password = 'synthetic-messages-test-only'
            salt = bytes(range(16))
            criar_acesso(root, senha=password)
            app = CloudApplication(folder, 'https://example.test')

            def request(path, payload=None, cookie='', remote='203.0.113.5', raw=None, length=None):
                body = raw if raw is not None else json.dumps(payload).encode() if payload is not None else b''
                result = {}
                env = {'PATH_INFO': path, 'REQUEST_METHOD': 'POST' if body else 'GET', 'HTTP_HOST': 'example.test',
                       'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie, 'wsgi.input': io.BytesIO(body),
                       'CONTENT_LENGTH': length or str(len(body)), 'HTTP_ORIGIN': 'https://example.test',
                       'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': remote}

                def start(status, headers):
                    result.update(status=int(status.split()[0]), headers=dict(headers))
                result['body'] = b''.join(app(env, start))
                return result

            def error(response):
                return json.loads(response['body'])['error']

            wrong = request('/entrar', corpo('senha-errada-ficticia'), remote='198.51.100.9')
            self.assertEqual(wrong['status'], 400)
            self.assertIn('E-mail ou senha não conferem', error(wrong))
            self.assertNotIn('Set-Cookie', wrong['headers'])
            # As outras quatro falhas vêm com outro e-mail fictício: o bloqueio conferido aqui é o do endereço. Com o
            # mesmo e-mail, o limite por e-mail (#80) também bloquearia a entrada certa de outro endereço logo abaixo.
            for _ in range(4):
                request('/entrar', corpo('senha-errada-ficticia', 'outra@exemplo.invalid'), remote='198.51.100.9')
            self.assertIn('Aguarde 15 minutos', error(request('/entrar', corpo(password), remote='198.51.100.9')))
            self.assertEqual(request('/entrar', raw=b'{not json')['status'], 400)
            self.assertIn('Confira os dados', error(request('/entrar', raw=b'{not json')))
            self.assertEqual(request('/entrar', corpo(password), length='abc')['status'], 400)
            login = request('/entrar', corpo(password))
            self.assertEqual(login['status'], 200)
            cookie = SimpleCookie()
            cookie.load(login['headers']['Set-Cookie'])
            header = SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value
            close = request('/api/propose', {'kind': 'close', 'date': '2026-12-01', 'end_time': '10:00'}, header)
            failed = request('/api/apply', {'id': json.loads(close['body'])['id']}, header)
            self.assertEqual(failed['status'], 400)
            self.assertIn('Não existe um turno aberto', error(failed))
            broken = request('/api/photos', {'data': 'data:image/png;base64,abcde'}, header)
            self.assertEqual(broken['status'], 400)
            self.assertIn('Confira os dados', error(broken))
            self.assertNotIn('base64', error(broken))
            self.assertEqual(request('/api/state', cookie='')['status'], 401)


if __name__ == '__main__':
    unittest.main()
