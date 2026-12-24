"""Entrada com senha na hospedagem: cálculo da senha fora da transação de escrita, corrida entre tentativas e bloqueio de duração fixa."""
import copy
import hashlib
import io
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

import cloud_app
from cloud_app import CloudApplication, CloudAuth, SESSION_COOKIE
from domain import Store

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 50000})
PASSWORD = 'senha-ficticia-apenas-teste'
WRONG = 'senha-errada-ficticia'
SALT = bytes(range(16))
ADDRESS = '198.51.100.7'
OTHER_ADDRESS = '203.0.113.20'
WRONG_MESSAGE = 'Não foi possível entrar. Confira sua senha.'
BLOCKED_MESSAGE = 'Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.'
BUSY_MESSAGE = 'Há muitas tentativas de entrada ao mesmo tempo. Aguarde alguns segundos e tente novamente.'
REAL_PBKDF2 = hashlib.pbkdf2_hmac


def quick_hash(name, password, salt, iterations, dklen=None):
    """Substituto barato do PBKDF2 para os testes que fazem dezenas de tentativas."""
    return hashlib.sha256(salt + password).digest()


def credentials(compute=quick_hash):
    return {'salt': SALT.hex(), 'iterations': 600000, 'password_hash': compute('sha256', PASSWORD.encode(), SALT, 600000).hex()}


class LoginCase(unittest.TestCase):
    compute = staticmethod(quick_hash)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.during_hash = None  # chamada no meio do cálculo da senha, com a senha testada
        self.hashed = []
        hashing = patch.object(cloud_app.hashlib, 'pbkdf2_hmac', self.observed_hash)
        hashing.start()
        self.addCleanup(hashing.stop)
        self.auth = CloudAuth(self.folder, credentials(self.compute))

    def observed_hash(self, name, password, salt, iterations, dklen=None):
        self.hashed.append(password.decode())
        if self.during_hash:
            self.during_hash(password.decode())
        return self.compute(name, password, salt, iterations, dklen)

    def attempt(self, password, now, remote=ADDRESS):
        try:
            return 'ok', self.auth.login(password, remote, now)
        except ValueError as error:
            return 'recusado', str(error)

    def wrong_attempts(self, times, start=0.0, step=10.0, remote=ADDRESS):
        for index in range(times):
            self.assertEqual(self.attempt(WRONG, start + index * step, remote), ('recusado', WRONG_MESSAGE))

    def meanwhile(self, password, now, remote=ADDRESS, when=None):
        """Faz outra tentativa chegar ao fim enquanto a primeira ainda está no cálculo da senha. Devolve a lista com o resultado."""
        inner, started = [], []

        def hook(checking):
            if not started and (when is None or checking == when):
                started.append(True)
                inner.append(self.attempt(password, now, remote))
        self.during_hash = hook
        return inner

    def attempts(self):
        with closing(sqlite3.connect(self.auth.path)) as db:
            return db.execute('SELECT count,expires FROM attempts ORDER BY expires').fetchall()

    def sessions(self):
        with closing(sqlite3.connect(self.auth.path)) as db:
            return db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]

    def checking(self):
        """Tentativas com o cálculo da senha em andamento, por endereço."""
        with closing(sqlite3.connect(self.auth.path)) as db:
            return db.execute('SELECT COUNT(*) FROM checking').fetchone()[0]

    def burst(self, total, password=WRONG, remote=ADDRESS, attempt=None):
        """``total`` tentativas ao mesmo tempo. As que chegam ao cálculo da senha ficam nele até as demais terem
        sido respondidas: é o pior caso para o custo, com todas as vagas ocupadas."""
        attempt = attempt or (lambda: self.attempt(password, 0, remote))
        slots = cloud_app.LOGIN_ATTEMPTS
        together, others_answered, results, lock = threading.Barrier(slots, timeout=5), threading.Event(), [], threading.Lock()

        def hold(checking):
            together.wait()
            others_answered.wait(5)
        self.during_hash = hold

        def run():
            try:
                result = attempt()
            except Exception as error:  # barreira quebrada ou banco ocupado: a tentativa ficou presa
                result = ('preso', type(error).__name__)
            with lock:
                results.append(result)
                if len(results) >= total - slots:
                    others_answered.set()
        threads = [threading.Thread(target=run) for _ in range(total)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.during_hash = None
        return results

    def write_lock_is_free(self):
        """Outra conexão consegue iniciar uma gravação agora, sem esperar?"""
        db = sqlite3.connect(self.auth.path, timeout=0)
        try:
            db.execute('BEGIN IMMEDIATE')
            db.rollback()
            return True
        except sqlite3.OperationalError:
            return False
        finally:
            db.close()


class HashOutsideWriteTransactionTest(LoginCase):
    def test_password_is_checked_with_no_write_transaction_open(self):
        free = []
        self.during_hash = lambda password: free.append((password, self.write_lock_is_free()))
        self.assertEqual(self.attempt(WRONG, 0), ('recusado', WRONG_MESSAGE))
        status, token = self.attempt(PASSWORD, 1)
        self.assertEqual(status, 'ok')
        self.assertEqual(free, [(WRONG, True), (PASSWORD, True)])
        self.assertTrue(self.auth.valid(token, 2))

    def test_another_login_completes_while_one_is_still_being_checked(self):
        inner = self.meanwhile(PASSWORD, 1, OTHER_ADDRESS)
        self.assertEqual(self.attempt(WRONG, 0), ('recusado', WRONG_MESSAGE))
        self.assertEqual(inner[0][0], 'ok')
        self.assertTrue(self.auth.valid(inner[0][1], 2))
        self.assertEqual(self.attempts(), [(1, 900.0)])


class RealCostHashTest(LoginCase):
    compute = staticmethod(REAL_PBKDF2)

    def test_real_600k_hash_runs_outside_the_write_transaction(self):
        free = []
        self.during_hash = lambda password: free.append(self.write_lock_is_free())
        self.assertEqual(self.attempt(WRONG, 0), ('recusado', WRONG_MESSAGE))
        status, token = self.attempt(PASSWORD, 1)
        self.assertEqual((status, free), ('ok', [True, True]))
        self.assertTrue(self.auth.valid(token, 2))
        self.assertEqual(self.attempts(), [])


class SimultaneousAttemptsTest(LoginCase):
    def test_burst_of_simultaneous_wrong_passwords_stops_at_the_fifth(self):
        results = self.burst(8)
        self.assertEqual(sorted(results), [('recusado', BUSY_MESSAGE)] * 3 + [('recusado', WRONG_MESSAGE)] * 5)
        self.assertEqual(self.attempts(), [(5, 900.0)])
        self.assertEqual(self.attempt(PASSWORD, 1), ('recusado', BLOCKED_MESSAGE))
        self.assertEqual(self.sessions(), 0)

    def test_burst_computes_the_password_only_for_the_attempts_that_fit_the_limit(self):
        """Antes, as 16 calculavam o PBKDF2 para só 5 serem avaliadas: custo de CPU sem limite por endereço."""
        results = self.burst(16)
        self.assertEqual(len(self.hashed), 5)
        self.assertEqual(sorted(results), [('recusado', BUSY_MESSAGE)] * 11 + [('recusado', WRONG_MESSAGE)] * 5)
        self.assertEqual((self.attempts(), self.sessions(), self.checking()), ([(5, 900.0)], 0, 0))
        self.assertEqual(self.attempt(PASSWORD, 1), ('recusado', BLOCKED_MESSAGE))
        self.assertEqual(len(self.hashed), 5)

    def occupy(self, started, remote=ADDRESS):
        """Cinco cálculos em andamento para o endereço, como os deixados por pedidos ainda sendo atendidos."""
        with closing(sqlite3.connect(self.auth.path)) as db, db:
            bucket = hashlib.sha256((SALT.hex() + remote).encode()).hexdigest()
            for index in range(5):
                db.execute('INSERT INTO checking VALUES(?,?,?)', ('vaga-%d' % index, bucket, started))

    def test_slots_taken_by_one_address_do_not_affect_another(self):
        self.occupy(0.0)
        self.assertEqual(self.attempt(PASSWORD, 1), ('recusado', BUSY_MESSAGE))
        status, token = self.attempt(PASSWORD, 1, OTHER_ADDRESS)
        self.assertEqual(status, 'ok')
        self.assertTrue(self.auth.valid(token, 2))
        self.assertEqual((self.hashed, self.attempts(), self.checking()), ([PASSWORD], [], 5))

    def test_slot_is_released_whatever_the_outcome(self):
        self.assertEqual(self.attempt(WRONG, 0), ('recusado', WRONG_MESSAGE))
        self.assertEqual(self.checking(), 0)
        self.assertEqual(self.attempt(PASSWORD, 1)[0], 'ok')
        self.assertEqual(self.checking(), 0)
        self.wrong_attempts(4, start=2, step=1)
        inner = self.meanwhile(WRONG, 6)
        self.assertEqual(self.attempt(PASSWORD, 7), ('recusado', BLOCKED_MESSAGE))  # terminou depois da quinta falha
        self.assertEqual((inner, self.checking()), ([('recusado', WRONG_MESSAGE)], 0))

        def broken(checking):
            raise RuntimeError('falha simulada no cálculo')
        self.during_hash = broken
        with self.assertRaisesRegex(RuntimeError, 'falha simulada'):
            self.auth.login(WRONG, OTHER_ADDRESS, 8)
        self.assertEqual(self.checking(), 0)

    def test_slots_left_by_a_worker_that_died_expire(self):
        self.occupy(1000.0)
        self.assertEqual(self.attempt(PASSWORD, 1010), ('recusado', BUSY_MESSAGE))
        self.assertEqual(self.hashed, [])
        status, token = self.attempt(PASSWORD, 1000 + cloud_app.LOGIN_CHECK_SECONDS)
        self.assertEqual(status, 'ok')
        self.assertEqual(self.checking(), 0)

    def test_correct_password_that_finishes_after_the_fifth_failure_is_refused(self):
        self.wrong_attempts(4, step=1)
        inner = self.meanwhile(WRONG, 5, when=PASSWORD)
        self.assertEqual(self.attempt(PASSWORD, 10), ('recusado', BLOCKED_MESSAGE))
        self.assertEqual(inner, [('recusado', WRONG_MESSAGE)])
        self.assertEqual(self.sessions(), 0)
        self.assertEqual(self.attempts(), [(5, 905.0)])

    def test_two_wrong_attempts_checked_at_the_same_time_are_both_counted(self):
        self.wrong_attempts(3, step=1)
        inner = self.meanwhile(WRONG, 5)
        self.assertEqual(self.attempt(WRONG, 5), ('recusado', WRONG_MESSAGE))
        self.assertEqual(inner, [('recusado', WRONG_MESSAGE)])
        self.assertEqual(self.attempts(), [(5, 905.0)])
        self.assertEqual(self.attempt(PASSWORD, 6), ('recusado', BLOCKED_MESSAGE))

    def test_correct_password_that_finishes_first_enters_and_the_late_failure_starts_a_new_count(self):
        self.wrong_attempts(4, step=1)
        inner = self.meanwhile(PASSWORD, 5)
        self.assertEqual(self.attempt(WRONG, 6), ('recusado', WRONG_MESSAGE))
        self.assertEqual(inner[0][0], 'ok')
        self.assertTrue(self.auth.valid(inner[0][1], 7))
        self.assertEqual(self.attempts(), [(1, 906.0)])


class FixedBlockDurationTest(LoginCase):
    def block(self):
        """Cinco falhas em 0, 10, 20, 30 e 40 s: bloqueio até 940 s."""
        self.wrong_attempts(5)
        self.assertEqual(self.attempts(), [(5, 940.0)])

    def test_attempts_during_the_block_are_refused_and_do_not_extend_it(self):
        self.block()
        checked = len(self.hashed)
        for now in (41, 100, 500, 939, 939.9):
            self.assertEqual(self.attempt(WRONG, now), ('recusado', BLOCKED_MESSAGE))
            self.assertEqual(self.attempt(PASSWORD, now), ('recusado', BLOCKED_MESSAGE))
            self.assertEqual(self.attempts(), [(5, 940.0)])
        self.assertEqual(len(self.hashed), checked, 'tentativa bloqueada não deve gastar o cálculo da senha')
        self.assertEqual(self.sessions(), 0)

    def test_correct_password_works_again_when_the_fifteen_minutes_end(self):
        self.block()
        for now in (300, 600, 900):
            self.attempt(WRONG, now)
        status, token = self.attempt(PASSWORD, 940)
        self.assertEqual(status, 'ok')
        self.assertTrue(self.auth.valid(token, 941))
        self.assertEqual(self.attempts(), [])

    def test_attempt_being_checked_when_the_block_starts_does_not_extend_it(self):
        self.wrong_attempts(4)
        inner = self.meanwhile(WRONG, 40)
        self.assertEqual(self.attempt(WRONG, 700), ('recusado', BLOCKED_MESSAGE))
        self.assertEqual(inner, [('recusado', WRONG_MESSAGE)])
        self.assertEqual(self.attempts(), [(5, 940.0)])
        self.during_hash = None
        self.assertEqual(self.attempt(PASSWORD, 940)[0], 'ok')

    def test_wrong_password_after_the_block_starts_a_new_count_of_five(self):
        self.block()
        self.assertEqual(self.attempt(WRONG, 941), ('recusado', WRONG_MESSAGE))
        self.assertEqual(self.attempts(), [(1, 1841.0)])
        self.wrong_attempts(3, start=942, step=1)
        self.assertEqual(self.attempt(PASSWORD, 950)[0], 'ok')
        self.wrong_attempts(5, start=1000, step=1)
        self.assertEqual(self.attempt(PASSWORD, 1005), ('recusado', BLOCKED_MESSAGE))
        self.assertEqual(self.attempts(), [(5, 1904.0)])

    def test_block_applies_only_to_the_address_that_failed(self):
        self.block()
        status, token = self.attempt(PASSWORD, 50, OTHER_ADDRESS)
        self.assertEqual(status, 'ok')
        self.assertTrue(self.auth.valid(token, 51))
        self.assertEqual(self.attempt(PASSWORD, 50), ('recusado', BLOCKED_MESSAGE))
        self.assertEqual(self.attempts(), [(5, 940.0)])


class MessagesTest(LoginCase):
    def test_malformed_passwords_get_the_usual_message_without_counting_or_hashing(self):
        for password in (None, 12345678901234, '', 'curta', 'x' * 513, ['senha-ficticia-apenas-teste']):
            self.assertEqual(self.attempt(password, 0), ('recusado', WRONG_MESSAGE))
        self.assertEqual((self.hashed, self.attempts(), self.sessions()), ([], [], 0))

    def test_wrong_blocked_and_correct_answers_keep_their_messages(self):
        for index in range(5):
            self.assertEqual(self.attempt(WRONG, index), ('recusado', 'Não foi possível entrar. Confira sua senha.'))
        self.assertEqual(self.attempt(WRONG, 6), ('recusado', 'Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.'))
        self.assertEqual(self.attempt(PASSWORD, 7), ('recusado', 'Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.'))
        status, token = self.attempt(PASSWORD, 904)
        self.assertEqual(status, 'ok')
        self.assertGreaterEqual(len(token), 32)


class HttpLoginCase(LoginCase):
    def setUp(self):
        super().setUp()
        Store(self.folder, copy.deepcopy(CONFIG))
        (self.folder / 'config.json').write_text(json.dumps(CONFIG))
        (self.folder / 'owner-auth.json').write_text(json.dumps(credentials()))
        self.app = CloudApplication(self.folder, 'https://example.test')
        self.auth = self.app.auth

    def enter(self, password, remote=ADDRESS, **headers):
        body = json.dumps({'password': password}).encode()
        result = {}
        env = {'PATH_INFO': '/entrar', 'REQUEST_METHOD': 'POST', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https',
               'HTTP_COOKIE': '', 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
               'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', **headers}
        if remote is not None:
            env['REMOTE_ADDR'] = remote

        def start(status, response_headers):
            result.update(status=int(status.split()[0]), headers=dict(response_headers))
        result['body'] = json.loads(b''.join(self.app(env, start)))
        return result


class HttpBurstTest(HttpLoginCase):
    def test_http_burst_gets_a_clear_answer_and_no_session(self):
        answers = self.burst(12, attempt=lambda: (lambda r: (r['status'], r['body'].get('error'), 'Set-Cookie' in r['headers']))(self.enter(WRONG)))
        self.assertEqual(sorted(answers), [(400, BUSY_MESSAGE, False)] * 7 + [(400, WRONG_MESSAGE, False)] * 5)
        self.assertEqual((len(self.hashed), self.sessions(), self.checking()), (5, 0, 0))
        blocked = self.enter(PASSWORD)
        self.assertEqual((blocked['status'], blocked['body']), (400, {'error': BLOCKED_MESSAGE}))


class HttpMessagesTest(HttpLoginCase):
    def test_http_answers_keep_status_message_and_cookie_behaviour(self):
        for _ in range(5):
            wrong = self.enter(WRONG)
            self.assertEqual((wrong['status'], wrong['body']), (400, {'error': WRONG_MESSAGE}))
            self.assertNotIn('Set-Cookie', wrong['headers'])
        blocked = self.enter(PASSWORD)
        self.assertEqual((blocked['status'], blocked['body']), (400, {'error': BLOCKED_MESSAGE}))
        self.assertNotIn('Set-Cookie', blocked['headers'])
        entered = self.enter(PASSWORD, OTHER_ADDRESS)
        self.assertEqual((entered['status'], entered['body']), (200, {'ok': True}))
        cookie = SimpleCookie()
        cookie.load(entered['headers']['Set-Cookie'])
        self.assertTrue(self.auth.valid(cookie[SESSION_COOKIE].value))


class ClientAddressTest(HttpLoginCase):
    def test_address_comes_from_the_connection_and_never_from_visitor_headers(self):
        env = {'REMOTE_ADDR': ADDRESS, 'HTTP_X_FORWARDED_FOR': '192.0.2.1, 192.0.2.2', 'HTTP_X_REAL_IP': '192.0.2.3',
               'HTTP_FORWARDED': 'for=192.0.2.4', 'HTTP_CLIENT_IP': '192.0.2.5'}
        self.assertEqual(cloud_app.client_address(env), ADDRESS)
        self.assertEqual(cloud_app.client_address({'HTTP_X_FORWARDED_FOR': '192.0.2.1'}), 'unknown')
        self.assertTrue(cloud_app.client_address.__doc__ and 'REMOTE_ADDR' in cloud_app.client_address.__doc__)

    def test_changing_a_forwarded_header_does_not_escape_the_limit(self):
        for index in range(5):
            self.assertEqual(self.enter(WRONG, HTTP_X_FORWARDED_FOR='192.0.2.%d' % index)['body'], {'error': WRONG_MESSAGE})
        self.assertEqual(self.enter(PASSWORD, HTTP_X_FORWARDED_FOR='192.0.2.99')['body'], {'error': BLOCKED_MESSAGE})

    def test_forging_the_owner_address_in_a_header_does_not_block_the_owner(self):
        for _ in range(6):
            self.enter(WRONG, HTTP_X_FORWARDED_FOR=OTHER_ADDRESS, HTTP_X_REAL_IP=OTHER_ADDRESS)
        self.assertEqual(self.enter(PASSWORD, OTHER_ADDRESS)['status'], 200)

    def test_login_route_takes_the_address_only_from_client_address(self):
        seen = []

        def fixed(environ):
            seen.append(environ.get('REMOTE_ADDR'))
            return 'endereco-ficticio'
        with patch.object(cloud_app, 'client_address', fixed):
            for index in range(5):
                self.enter(WRONG, '198.51.100.%d' % index)
            blocked = self.enter(PASSWORD, '198.51.100.200')
        self.assertEqual(blocked['body'], {'error': BLOCKED_MESSAGE})
        self.assertEqual(len(seen), 6)
        self.assertEqual(self.enter(PASSWORD, '198.51.100.200')['status'], 200)

    def test_request_without_address_still_counts_in_a_shared_bucket(self):
        for _ in range(5):
            self.enter(WRONG, None)
        self.assertEqual(self.enter(PASSWORD, None)['body'], {'error': BLOCKED_MESSAGE})


if __name__ == '__main__':
    unittest.main()
