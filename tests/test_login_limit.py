"""Entrada com e-mail e senha na hospedagem: cálculo da senha fora da transação de escrita, corrida entre tentativas e bloqueio de duração fixa."""
import copy
import hashlib
import io
import itertools
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

import cloud_app
from cloud_app import CloudApplication, CloudAuth, SESSION_COOKIE
from domain import Store
from acesso_ficticio import EMAIL, criar_usuario

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 50000})
PASSWORD = 'senha-ficticia-apenas-teste'
WRONG = 'senha-errada-ficticia'
SALT = bytes(range(16))
ADDRESS = '198.51.100.7'
OTHER_ADDRESS = '203.0.113.20'
WRONG_MESSAGE = 'E-mail ou senha não conferem.'
BLOCKED_MESSAGE = 'Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.'
BUSY_MESSAGE = 'Há muitas tentativas de entrada ao mesmo tempo. Aguarde alguns segundos e tente novamente.'
REAL_PBKDF2 = hashlib.pbkdf2_hmac


def quick_hash(name, password, salt, iterations, dklen=None):
    """Substituto barato do PBKDF2 para os testes que fazem dezenas de tentativas."""
    return hashlib.sha256(salt + password).digest()


# As falhas destes testes vêm de visitantes, cada uma com um e-mail fictício diferente: assim os limites por endereço,
# por aparelho e global continuam conferidos como antes da #80. O limite por e-mail tem testes próprios em
# tests/test_usuarios_acesso.py. A senha certa vai sempre com o e-mail do usuário 1.
_VISITORS = itertools.count()
_USED_EMAILS = {EMAIL}


def visitor_email():
    email = 'visitante-%d@exemplo.invalid' % next(_VISITORS)
    _USED_EMAILS.add(email)
    return email


def email_for(password, email=None):
    return email if email is not None else EMAIL if password == PASSWORD else visitor_email()


def email_buckets():
    return [hashlib.sha256((SALT.hex() + 'email:' + email).encode()).hexdigest() for email in sorted(_USED_EMAILS)]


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
        criar_usuario(self.folder, credentials(self.compute), senha=PASSWORD)
        del self.hashed[:]  # o script do dono confere a senha atual e faz a conferência de ponta a ponta

    def observed_hash(self, name, password, salt, iterations, dklen=None):
        self.hashed.append(password.decode())
        if self.during_hash:
            self.during_hash(password.decode())
        return self.compute(name, password, salt, iterations, dklen)

    def attempt(self, password, now, remote=ADDRESS, email=None):
        try:
            return 'ok', self.auth.login(email_for(password, email), password, remote, now)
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
        """Contagens por endereço ou aparelho; a soma de todos os endereços fica em global_attempts()."""
        with closing(sqlite3.connect(self.auth.path)) as db:
            emails = email_buckets()
            return db.execute('SELECT count,expires FROM attempts WHERE bucket<>? AND bucket NOT IN (%s) ORDER BY expires' % ','.join('?' * len(emails)),
                              (cloud_app.GLOBAL_BUCKET, *emails)).fetchall()

    def global_attempts(self):
        with closing(sqlite3.connect(self.auth.path)) as db:
            return db.execute('SELECT count,expires FROM attempts WHERE bucket=?', (cloud_app.GLOBAL_BUCKET,)).fetchall()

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
        self.assertEqual(sorted(results), sorted([('recusado', BUSY_MESSAGE)] * 3 + [('recusado', WRONG_MESSAGE)] * 5))
        self.assertEqual(self.attempts(), [(5, 900.0)])
        self.assertEqual(self.attempt(PASSWORD, 1), ('recusado', BLOCKED_MESSAGE))
        self.assertEqual(self.sessions(), 0)

    def test_burst_computes_the_password_only_for_the_attempts_that_fit_the_limit(self):
        """Antes, as 16 calculavam o PBKDF2 para só 5 serem avaliadas: custo de CPU sem limite por endereço."""
        results = self.burst(16)
        self.assertEqual(len(self.hashed), 5)
        self.assertEqual(sorted(results), sorted([('recusado', BUSY_MESSAGE)] * 11 + [('recusado', WRONG_MESSAGE)] * 5))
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
            self.auth.login(visitor_email(), WRONG, OTHER_ADDRESS, 8)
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


class GlobalWindowTest(LoginCase):
    """A soma de todos os endereços conta numa janela fixa de 15 minutos, aberta na primeira falha."""

    def test_two_networks_failing_out_of_step_never_reach_the_global_limit(self):
        """Antes, cada falha renovava o prazo da soma: duas redes alternando chegavam a 50 em cerca de 76 minutos."""
        home, phone = '2001:db8:aa::/56', '198.51.100.40'
        moment, evaluated = 0.0, 0
        for turn in range(10):
            who = (home, phone)[turn % 2]
            for index in range(5):
                if self.attempt(WRONG, moment + index, who) == ('recusado', WRONG_MESSAGE):
                    evaluated += 1
            moment += 14 * 60 if turn % 2 == 0 else 1.5 * 60 + 5
        self.assertEqual(evaluated, 50, 'cada rede volta a errar quando o bloqueio dela acaba')
        self.assertLess(self.global_attempts()[0][0], cloud_app.LOGIN_GLOBAL_ATTEMPTS)
        status, token = self.attempt(PASSWORD, moment, '203.0.113.99')
        self.assertEqual(status, 'ok', 'o dono entra num aparelho novo')

    def test_window_is_fixed_from_the_first_failure_and_the_fiftieth_starts_the_block(self):
        for index in range(cloud_app.LOGIN_GLOBAL_ATTEMPTS - 1):
            self.assertEqual(self.attempt(WRONG, 10.0 + index * 10, '203.0.113.%d' % (index + 1)), ('recusado', WRONG_MESSAGE))
        self.assertEqual(self.global_attempts(), [(49, 10.0 + cloud_app.LOGIN_BLOCK_SECONDS)], 'o prazo é o da primeira falha')
        last = 10.0 + 49 * 10
        self.assertEqual(self.attempt(WRONG, last, '203.0.113.200'), ('recusado', WRONG_MESSAGE))
        self.assertEqual(self.global_attempts(), [(50, last + cloud_app.LOGIN_BLOCK_SECONDS)], 'a 50ª inicia 15 minutos de bloqueio')
        self.assertEqual(self.attempt(PASSWORD, last + 1, '203.0.113.201'), ('recusado', BLOCKED_MESSAGE))
        self.assertEqual(self.attempt(PASSWORD, last + cloud_app.LOGIN_BLOCK_SECONDS, '203.0.113.201')[0], 'ok')

    def test_window_that_ends_before_fifty_starts_a_new_count(self):
        for index in range(30):
            self.attempt(WRONG, float(index), '203.0.113.%d' % (index + 1))
        self.attempt(WRONG, cloud_app.LOGIN_BLOCK_SECONDS + 1.0, '198.51.100.9')
        self.assertEqual(self.global_attempts(), [(1, 2 * cloud_app.LOGIN_BLOCK_SECONDS + 1.0)])


class MessagesTest(LoginCase):
    def test_malformed_passwords_get_the_usual_message_without_counting_or_hashing(self):
        for password in (None, 12345678901234, '', 'curta', 'x' * 513, ['senha-ficticia-apenas-teste']):
            self.assertEqual(self.attempt(password, 0), ('recusado', WRONG_MESSAGE))
        self.assertEqual((self.hashed, self.attempts(), self.sessions()), ([], [], 0))

    def test_wrong_blocked_and_correct_answers_keep_their_messages(self):
        for index in range(5):
            self.assertEqual(self.attempt(WRONG, index), ('recusado', 'E-mail ou senha não conferem.'))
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

    def enter(self, password, remote=ADDRESS, email=None, **headers):
        body = json.dumps({'email': email_for(password, email), 'password': password}).encode()
        result = {}
        env = {'PATH_INFO': '/entrar', 'REQUEST_METHOD': 'POST', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https',
               'HTTP_COOKIE': '', 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
               'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', **headers}
        if remote is not None:
            env['REMOTE_ADDR'] = remote

        def start(status, response_headers):
            result.update(status=int(status.split()[0]), headers=dict(response_headers),
                          cookies=[value for key, value in response_headers if key == 'Set-Cookie'])
        result['body'] = json.loads(b''.join(self.app(env, start)))
        return result


class HttpBurstTest(HttpLoginCase):
    def test_http_burst_gets_a_clear_answer_and_no_session(self):
        answers = self.burst(12, attempt=lambda: (lambda r: (r['status'], r['body'].get('error'), 'Set-Cookie' in r['headers']))(self.enter(WRONG)))
        self.assertEqual(sorted(answers), sorted([(400, BUSY_MESSAGE, False)] * 7 + [(400, WRONG_MESSAGE, False)] * 5))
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


BALANCER = '10.0.0.5'  # endereço interno do balanceador, como o REMOTE_ADDR que a hospedagem entrega
OWNER_REAL = '198.51.100.50'
DEVICE_COOKIE = cloud_app.DEVICE_COOKIE


def behind(real, forwarded=None):
    """Cabeçalhos de uma requisição que passou pelo balanceador: ele põe o endereço real em X-Real-IP e o acrescenta
    ao fim de X-Forwarded-For (depois do que o visitante tiver escrito ali)."""
    chain = real if forwarded is None else forwarded + ', ' + real
    return {'HTTP_X_REAL_IP': real, 'HTTP_X_FORWARDED_FOR': chain}


def cookie_value(response, name):
    for header in response['cookies']:
        jar = SimpleCookie()
        jar.load(header)
        if name in jar:
            return jar[name].value, header
    return None, None


class ClientAddressTest(unittest.TestCase):
    """client_address: de onde sai o endereço que conta as tentativas."""

    def address(self, trust=True, remote=BALANCER, **headers):
        return cloud_app.client_address({'REMOTE_ADDR': remote, **headers}, trust)

    def test_without_trusted_proxy_the_address_is_the_connection_and_headers_are_ignored(self):
        forged = {'HTTP_X_FORWARDED_FOR': '192.0.2.1, 192.0.2.2', 'HTTP_X_REAL_IP': '192.0.2.3', 'HTTP_FORWARDED': 'for=192.0.2.4', 'HTTP_CLIENT_IP': '192.0.2.5'}
        self.assertEqual(self.address(False, ADDRESS, **forged), ADDRESS)
        self.assertEqual(self.address(False, BALANCER, **forged), BALANCER)  # modo local: nem o endereço interno liga o cabeçalho
        self.assertEqual(self.address(False, '127.0.0.1', **forged), '127.0.0.1')
        self.assertEqual(cloud_app.client_address({'HTTP_X_FORWARDED_FOR': '192.0.2.1'}, True), 'unknown')

    def test_public_connection_never_trusts_headers(self):
        """Quem chega direto, sem passar pelo balanceador, não escolhe o próprio endereço."""
        self.assertEqual(self.address(remote=ADDRESS, **behind('192.0.2.3')), ADDRESS)

    def test_behind_the_balancer_the_real_ip_is_used(self):
        self.assertEqual(self.address(**behind(ADDRESS)), ADDRESS)
        self.assertEqual(self.address(HTTP_X_REAL_IP=ADDRESS), ADDRESS)  # sem X-Forwarded-For
        self.assertEqual(self.address(HTTP_X_FORWARDED_FOR=ADDRESS), ADDRESS)  # sem X-Real-IP
        self.assertEqual(self.address(HTTP_X_REAL_IP=' %s ' % ADDRESS, HTTP_X_FORWARDED_FOR='%s ,  %s' % (OTHER_ADDRESS, ADDRESS)), ADDRESS)
        for internal in ('127.0.0.1', '172.20.1.2', '192.168.0.9', '::1', 'fd00::5'):
            self.assertEqual(self.address(remote=internal, **behind(ADDRESS)), ADDRESS, internal)
        # Rede de operadora (CGNAT, Tailscale) não é o balanceador da hospedagem: quem vem dela escolheria o próprio endereço.
        self.assertEqual(self.address(remote='100.64.3.4', **behind(ADDRESS)), '100.64.3.4')

    def test_visitor_text_before_the_balancer_entry_is_ignored(self):
        self.assertEqual(self.address(**behind(ADDRESS, forwarded='192.0.2.1, lixo, 192.0.2.2')), ADDRESS)
        # Saltos internos depois do balanceador são pulados; o primeiro de fora da hospedagem, da direita para a esquerda, vale.
        self.assertEqual(self.address(HTTP_X_REAL_IP=ADDRESS, HTTP_X_FORWARDED_FOR='192.0.2.9, %s, 10.1.2.3, 172.16.0.1' % ADDRESS), ADDRESS)

    def test_missing_malformed_or_contradictory_headers_share_one_count(self):
        untrusted = cloud_app.UNTRUSTED_FORWARD
        cases = [
            {},  # o balanceador não mandou nada
            {'HTTP_X_REAL_IP': ''},
            {'HTTP_X_REAL_IP': 'lixo'},
            {'HTTP_X_REAL_IP': '%s, %s' % (ADDRESS, OTHER_ADDRESS)},  # dois cabeçalhos juntados
            {'HTTP_X_REAL_IP': '198.51.100.7 203.0.113.20'},
            {'HTTP_X_REAL_IP': '198.51.100.7:4433'},
            {'HTTP_X_REAL_IP': 'fe80::1%eth0'},
            {'HTTP_X_REAL_IP': '1' * 400},
            {'HTTP_X_REAL_IP': '198.051.100.7'},
            {'HTTP_X_REAL_IP': ADDRESS, 'HTTP_X_FORWARDED_FOR': OTHER_ADDRESS},  # os dois discordam
            {'HTTP_X_REAL_IP': ADDRESS, 'HTTP_X_FORWARDED_FOR': ADDRESS + ', lixo'},  # salto confiável malformado
            {'HTTP_X_REAL_IP': ADDRESS, 'HTTP_X_FORWARDED_FOR': ''},
            {'HTTP_X_FORWARDED_FOR': 'lixo'},
            {'HTTP_X_REAL_IP': 'lixo', 'HTTP_X_FORWARDED_FOR': ADDRESS},  # X-Real-IP estragado não é trocado pelo outro
        ]
        for headers in cases:
            self.assertEqual(self.address(**headers), untrusted, headers)

    def test_ipv6_counts_by_its_56_network_and_mapped_ipv4_as_ipv4(self):
        """Uma conexão doméstica recebe uma /56 (256 redes /64): todas contam como um endereço só."""
        first, second, other_64 = '2001:db8:1:2::10', '2001:db8:1:2:ffff::99', '2001:db8:1:ff::1'
        for address in (first, second, other_64):
            self.assertEqual(self.address(**behind(address)), '2001:db8:1::/56', address)
        self.assertEqual(self.address(**behind('[2001:db8:1:300::1]')), '2001:db8:1:300::/56')
        self.assertEqual(self.address(HTTP_X_REAL_IP=first, HTTP_X_FORWARDED_FOR=second), '2001:db8:1::/56')
        self.assertEqual(self.address(**behind('::ffff:198.51.100.7')), ADDRESS)
        self.assertEqual(self.address(False, remote=first), '2001:db8:1::/56')

    def test_only_the_end_of_a_long_forwarded_list_is_examined(self):
        """Antes, X-Forwarded-For com mais de 2048 caracteres levava à contagem única, uma segunda vaga de cinco por endereço."""
        long_list = '9.9.9.9,' * 300 + ADDRESS
        self.assertGreater(len(long_list), 2048)
        self.assertEqual(self.address(HTTP_X_REAL_IP=ADDRESS, HTTP_X_FORWARDED_FOR=long_list), ADDRESS)
        self.assertEqual(self.address(HTTP_X_FORWARDED_FOR=long_list), ADDRESS)
        self.assertEqual(self.address(HTTP_X_REAL_IP=ADDRESS, HTTP_X_FORWARDED_FOR='x' * 5000 + ',' + ADDRESS), ADDRESS)
        self.assertEqual(self.address(HTTP_X_REAL_IP=ADDRESS, HTTP_X_FORWARDED_FOR=ADDRESS + ',' + '10.0.0.1,' * 40 + '10.0.0.2'),
                         cloud_app.UNTRUSTED_FORWARD)  # mais de 32 saltos internos: não dá para achar o visitante

    def test_diagnosis_reports_states_without_other_peoples_addresses(self):
        report = cloud_app.address_report({'REMOTE_ADDR': BALANCER, **behind(OWNER_REAL, forwarded='192.0.2.1')}, True)
        self.assertEqual(report, {'conexao': 'interna (balanceador)', 'confia_no_proxy': True, 'x_real_ip': 'valido', 'x_forwarded_for': 'valido',
                                  'saltos_x_forwarded_for': 2, 'endereco_da_contagem': OWNER_REAL})
        local = cloud_app.address_report({'REMOTE_ADDR': '127.0.0.1', 'HTTP_X_REAL_IP': 'lixo'}, False)
        self.assertEqual((local['confia_no_proxy'], local['x_real_ip'], local['x_forwarded_for'], local['endereco_da_contagem']),
                         (False, 'malformado', 'ausente', '127.0.0.1'))
        empty = cloud_app.address_report({'REMOTE_ADDR': BALANCER, 'HTTP_X_REAL_IP': OWNER_REAL, 'HTTP_X_FORWARDED_FOR': ' , '}, True)
        self.assertEqual((empty['x_forwarded_for'], empty['saltos_x_forwarded_for'], empty['endereco_da_contagem']),
                         ('malformado', 0, cloud_app.UNTRUSTED_FORWARD))


class BehindBalancerTest(HttpLoginCase):
    """Na hospedagem: REMOTE_ADDR é o balanceador, igual para todos os visitantes."""

    def enter_from(self, password, real, forwarded=None, **extra):
        return self.enter(password, BALANCER, **behind(real, forwarded), **extra)

    def test_wrong_passwords_from_other_visitors_do_not_block_the_owner(self):
        for visitor in ('203.0.113.1', '203.0.113.2', '2001:db8:9::1'):
            for _ in range(6):
                self.assertIn(self.enter_from(WRONG, visitor)['body']['error'], (WRONG_MESSAGE, BLOCKED_MESSAGE))
        entered = self.enter_from(PASSWORD, OWNER_REAL)
        self.assertEqual((entered['status'], entered['body']), (200, {'ok': True}))

    def test_five_errors_from_one_real_address_block_only_that_address(self):
        for _ in range(5):
            self.assertEqual(self.enter_from(WRONG, OTHER_ADDRESS)['body'], {'error': WRONG_MESSAGE})
        self.assertEqual(self.enter_from(PASSWORD, OTHER_ADDRESS)['body'], {'error': BLOCKED_MESSAGE})
        self.assertEqual(self.enter_from(PASSWORD, OWNER_REAL)['status'], 200)
        self.assertEqual(self.global_attempts()[0][0], 5)

    def test_forged_x_real_ip_that_changes_every_time_falls_in_one_shared_count(self):
        """O visitante escreve X-Real-IP; se o balanceador não o substituísse, X-Forwarded-For (acrescentado por ele) discorda."""
        for index in range(5):
            forged = {'HTTP_X_REAL_IP': '192.0.2.%d' % index, 'HTTP_X_FORWARDED_FOR': '192.0.2.%d, %s' % (index, OTHER_ADDRESS)}
            self.assertEqual(self.enter(WRONG, BALANCER, **forged)['body'], {'error': WRONG_MESSAGE})
        forged = {'HTTP_X_REAL_IP': '192.0.2.99', 'HTTP_X_FORWARDED_FOR': '192.0.2.99, ' + OTHER_ADDRESS}
        self.assertEqual(self.enter(PASSWORD, BALANCER, **forged)['body'], {'error': BLOCKED_MESSAGE})
        self.assertEqual(self.enter_from(PASSWORD, OWNER_REAL)['status'], 200)

    def test_forging_the_owner_address_before_the_balancer_entry_does_not_block_the_owner(self):
        for _ in range(6):
            self.enter_from(WRONG, OTHER_ADDRESS, forwarded=OWNER_REAL)
        self.assertEqual(self.enter_from(PASSWORD, OWNER_REAL)['status'], 200)

    def test_changing_the_forwarded_list_does_not_escape_the_limit(self):
        for index in range(5):
            self.assertEqual(self.enter_from(WRONG, OTHER_ADDRESS, forwarded='192.0.2.%d' % index)['body'], {'error': WRONG_MESSAGE})
        self.assertEqual(self.enter_from(PASSWORD, OTHER_ADDRESS, forwarded='192.0.2.99')['body'], {'error': BLOCKED_MESSAGE})

    def test_many_real_addresses_reach_the_global_limit_but_not_the_owner_device(self):
        first = self.enter_from(PASSWORD, OWNER_REAL)
        device, header = cookie_value(first, DEVICE_COOKIE)
        self.assertTrue(device)
        self.assertIn('HttpOnly', header)
        self.assertIn('Secure', header)
        self.assertIn('SameSite=Strict', header)
        self.assertIn('Max-Age=%d' % cloud_app.DEVICE_SECONDS, header)
        for index in range(cloud_app.LOGIN_GLOBAL_ATTEMPTS):
            self.assertEqual(self.enter_from(WRONG, '203.0.113.%d' % index)['body'], {'error': WRONG_MESSAGE})
        self.assertEqual(self.global_attempts()[0][0], cloud_app.LOGIN_GLOBAL_ATTEMPTS)
        # Um endereço novo, sem aparelho conhecido, encontra o limite global; o aparelho do dono entra.
        self.assertEqual(self.enter_from(PASSWORD, '203.0.113.200')['body'], {'error': BLOCKED_MESSAGE})
        hashed = len(self.hashed)
        self.assertEqual(self.enter_from(PASSWORD, '203.0.113.201', HTTP_COOKIE='%s=%s' % (DEVICE_COOKIE, device))['status'], 200)
        self.assertEqual(len(self.hashed), hashed + 1)
        # Um cookie inventado não é aparelho conhecido.
        self.assertEqual(self.enter_from(PASSWORD, OWNER_REAL, HTTP_COOKIE='%s=inventado-1234567890' % DEVICE_COOKIE)['body'], {'error': BLOCKED_MESSAGE})

    def test_known_device_has_its_own_count_of_five(self):
        device, _ = cookie_value(self.enter_from(PASSWORD, OWNER_REAL), DEVICE_COOKIE)
        with_device = {'HTTP_COOKIE': '%s=%s' % (DEVICE_COOKIE, device)}
        for _ in range(5):  # o endereço do dono bloqueado por outra pessoa não atinge o aparelho
            self.enter_from(WRONG, OWNER_REAL)
        self.assertEqual(self.enter_from(PASSWORD, OWNER_REAL)['body'], {'error': BLOCKED_MESSAGE})
        renewed = self.enter_from(PASSWORD, OWNER_REAL, **with_device)
        self.assertEqual(renewed['status'], 200)
        self.assertEqual(cookie_value(renewed, DEVICE_COOKIE)[0], device, 'o aparelho conhecido mantém o cookie e renova o prazo')
        for _ in range(5):
            self.assertEqual(self.enter_from(WRONG, '203.0.113.77', **with_device)['body'], {'error': WRONG_MESSAGE})
        self.assertEqual(self.enter_from(PASSWORD, '203.0.113.78', **with_device)['body'], {'error': BLOCKED_MESSAGE})
        self.assertEqual(self.global_attempts()[0][0], 5, 'as falhas do aparelho conhecido não entram na soma global')

    def test_device_that_expires_while_the_password_is_checked_gets_a_new_cookie(self):
        device, _ = cookie_value(self.enter_from(PASSWORD, OWNER_REAL), DEVICE_COOKIE)

        def expire(checking):
            with closing(sqlite3.connect(self.auth.path)) as db, db:
                db.execute('UPDATE devices SET expires=1')
        self.during_hash = expire
        renewed = self.enter_from(PASSWORD, OWNER_REAL, HTTP_COOKIE='%s=%s' % (DEVICE_COOKIE, device))
        self.during_hash = None
        fresh, _ = cookie_value(renewed, DEVICE_COOKIE)
        self.assertEqual(renewed['status'], 200)
        self.assertNotEqual(fresh, device)
        with closing(sqlite3.connect(self.auth.path)) as db:
            self.assertEqual(db.execute('SELECT digest FROM devices').fetchall(), [(hashlib.sha256(fresh.encode()).hexdigest(),)])

    def test_one_home_ipv6_connection_does_not_lock_the_owner_out_even_after_exit(self):
        """Dez redes /64 da mesma /56, cinco erros cada; o dono sai e entra de novo no mesmo aparelho."""
        entered = self.enter_from(PASSWORD, OWNER_REAL)
        session, device = cookie_value(entered, SESSION_COOKIE)[0], cookie_value(entered, DEVICE_COOKIE)[0]
        for network in range(10):
            for _ in range(5):
                self.assertIn(self.enter_from(WRONG, '2001:db8:aa00:%x::1' % network)['body']['error'], (WRONG_MESSAGE, BLOCKED_MESSAGE))
        self.assertEqual(self.global_attempts()[0][0], 5, 'a /56 inteira gasta uma vaga de cinco, não cinquenta')
        result = {}
        env = {'PATH_INFO': '/sair', 'REQUEST_METHOD': 'POST', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https',
               'HTTP_COOKIE': '%s=%s; %s=%s' % (SESSION_COOKIE, session, DEVICE_COOKIE, device), 'wsgi.input': io.BytesIO(b'{}'),
               'CONTENT_LENGTH': '2', 'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1',
               'REMOTE_ADDR': BALANCER, **behind(OWNER_REAL)}
        b''.join(self.app(env, lambda status, headers: result.update(cookies=[v for k, v in headers if k == 'Set-Cookie'])))
        self.assertFalse(any(cookie.startswith(DEVICE_COOKIE) for cookie in result['cookies']), 'Sair não apaga o aparelho')
        again = self.enter_from(PASSWORD, OWNER_REAL, HTTP_COOKIE='%s=%s' % (DEVICE_COOKIE, device))
        self.assertEqual((again['status'], again['body']), (200, {'ok': True}))
        self.assertEqual(self.enter_from(PASSWORD, '198.51.100.60')['status'], 200, 'nem um aparelho novo fica preso')
        self.assertEqual(self.enter_from(PASSWORD, '2001:db8:aa00:ff::7')['body'], {'error': BLOCKED_MESSAGE})

    def test_long_forwarded_list_does_not_give_a_second_count(self):
        long_list = '9.9.9.9,' * 300 + OTHER_ADDRESS
        for _ in range(5):
            self.assertEqual(self.enter(WRONG, BALANCER, HTTP_X_REAL_IP=OTHER_ADDRESS, HTTP_X_FORWARDED_FOR=long_list)['body'], {'error': WRONG_MESSAGE})
        self.assertEqual(self.enter_from(PASSWORD, OTHER_ADDRESS)['body'], {'error': BLOCKED_MESSAGE})
        self.assertEqual(self.enter(PASSWORD, BALANCER, HTTP_X_REAL_IP=OTHER_ADDRESS, HTTP_X_FORWARDED_FOR=long_list)['body'], {'error': BLOCKED_MESSAGE})

    def test_expired_counts_are_removed(self):
        """Antes, cada endereço que errou deixava uma linha para sempre (45 por janela de 16 minutos, abaixo do limite global)."""
        moment = 1000.0
        for window in range(3):
            with patch.object(cloud_app.time, 'time', return_value=moment):
                for index in range(45):
                    self.assertEqual(self.enter_from(WRONG, '203.0.%d.%d' % (window, index + 1))['body'], {'error': WRONG_MESSAGE})
            self.assertEqual(len(self.attempts()), 45, 'só as contagens da janela atual ficam')
            moment += cloud_app.LOGIN_BLOCK_SECONDS + 60
        with patch.object(cloud_app.time, 'time', return_value=moment):
            self.enter_from(WRONG, '198.51.100.99')
        self.assertEqual((len(self.attempts()), self.global_attempts()), (1, [(1, moment + cloud_app.LOGIN_BLOCK_SECONDS)]))

    def test_open_session_without_device_gets_one_when_the_panel_loads(self):
        """Sessões abertas antes desta versão: o painel grava o cookie de aparelho no primeiro carregamento."""
        session = cookie_value(self.enter_from(PASSWORD, OWNER_REAL), SESSION_COOKIE)[0]
        with closing(sqlite3.connect(self.auth.path)) as db, db:
            db.execute('DELETE FROM devices')

        def get(path, cookie):
            out = {}
            env = {'PATH_INFO': path, 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie,
                   'REMOTE_ADDR': BALANCER, **behind(OWNER_REAL)}
            b''.join(self.app(env, lambda status, headers: out.update(status=int(status.split()[0]), cookies=[v for k, v in headers if k == 'Set-Cookie'])))
            return out
        with_session = '%s=%s' % (SESSION_COOKIE, session)
        self.assertEqual(get('/style.css', with_session)['cookies'], [], 'só o painel e o estado gravam')
        self.assertEqual(get('/api/state', '')['cookies'], [], 'sem sessão, nada')
        first = get('/api/state', with_session)
        device, header = cookie_value(first, DEVICE_COOKIE)
        self.assertEqual(first['status'], 200)
        self.assertIn('Max-Age=%d' % cloud_app.DEVICE_SECONDS, header)
        known = '%s; %s=%s' % (with_session, DEVICE_COOKIE, device)
        self.assertEqual((get('/api/state', known)['cookies'], get('/', known)['cookies']), ([], []))
        self.assertTrue(get('/', with_session + '; %s=inventado-123' % DEVICE_COOKIE)['cookies'][0].startswith(DEVICE_COOKIE + '='))
        # O aparelho gravado assim vale na próxima entrada, mesmo com o limite global atingido.
        for index in range(cloud_app.LOGIN_GLOBAL_ATTEMPTS):
            self.enter_from(WRONG, '203.0.113.%d' % index)
        self.assertEqual(self.enter_from(PASSWORD, OWNER_REAL, HTTP_COOKIE='%s=%s' % (DEVICE_COOKIE, device))['status'], 200)

    def test_forget_in_another_tab_while_the_state_loads_does_not_bring_the_device_back(self):
        """A aba B já passou por valid() quando a aba A usa "Sair e esquecer"; B não pode gravar um aparelho novo."""
        entered = self.enter_from(PASSWORD, OWNER_REAL)
        both = '%s=%s; %s=%s' % (SESSION_COOKIE, cookie_value(entered, SESSION_COOKIE)[0], DEVICE_COOKIE, cookie_value(entered, DEVICE_COOKIE)[0])
        checked, forgotten, answers = threading.Event(), threading.Event(), {}
        original = self.auth.session_user

        def session_user(token, now=None):
            result = original(token, now)
            if threading.current_thread().name == 'aba-b':
                checked.set()
                forgotten.wait(5)
            return result
        self.auth.session_user = session_user
        tab_b = threading.Thread(name='aba-b', target=lambda: answers.setdefault('b', self.request('GET', '/api/state', both)))
        tab_b.start()
        self.assertTrue(checked.wait(5))
        answers['a'] = self.request('POST', '/sair-e-esquecer', both)
        forgotten.set()
        tab_b.join(10)
        self.auth.session_user = original
        self.assertEqual(answers['a']['status'], 200)
        self.assertEqual(answers['b']['status'], 200)
        self.assertEqual([cookie for cookie in answers['b']['cookies'] if cookie.startswith(DEVICE_COOKIE)], [])
        with closing(sqlite3.connect(self.auth.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0], 0)

    def test_forget_while_another_tab_keeps_loading_the_state(self):
        """Sem gancho: a aba B pede /api/state em laço enquanto a aba A usa "Sair e esquecer" (antes, cerca de 8% das rodadas no ataque a9)."""
        for _ in range(150):
            with closing(sqlite3.connect(self.auth.path)) as db, db:
                db.execute('DELETE FROM devices')
            entered = self.enter_from(PASSWORD, OWNER_REAL)
            both = '%s=%s; %s=%s' % (SESSION_COOKIE, cookie_value(entered, SESSION_COOKIE)[0], DEVICE_COOKIE, cookie_value(entered, DEVICE_COOKIE)[0])
            stop, running, got = threading.Event(), threading.Event(), []

            def tab_b():
                while not stop.is_set():
                    got.extend(cookie for cookie in self.request('GET', '/api/state', both)['cookies'] if cookie.startswith(DEVICE_COOKIE))
                    running.set()
            loader = threading.Thread(target=tab_b)
            loader.start()
            self.assertTrue(running.wait(5))
            self.assertEqual(self.request('POST', '/sair-e-esquecer', both)['status'], 200)
            stop.set()
            loader.join(10)
            with closing(sqlite3.connect(self.auth.path)) as db:
                self.assertEqual((got, db.execute('SELECT COUNT(*) FROM devices').fetchone()[0]), ([], 0))

    def request(self, method, path, cookie):
        out = {}
        body = b'{}' if method == 'POST' else b''
        env = {'PATH_INFO': path, 'REQUEST_METHOD': method, 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie,
               'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)), 'HTTP_ORIGIN': 'https://example.test',
               'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': BALANCER, **behind(OWNER_REAL)}
        b''.join(self.app(env, lambda status, headers: out.update(status=int(status.split()[0]), cookies=[v for k, v in headers if k == 'Set-Cookie'])))
        return out

    def session_without_device(self):
        """Sessão aberta sem aparelho (como as da 3.5.0): só o cookie da sessão no navegador."""
        token = cookie_value(self.enter_from(PASSWORD, OWNER_REAL), SESSION_COOKIE)[0]
        with closing(sqlite3.connect(self.auth.path)) as db, db:
            db.execute('DELETE FROM devices')
        return token

    def known_devices(self):
        with closing(sqlite3.connect(self.auth.path)) as db:
            return db.execute('SELECT COUNT(*) FROM devices').fetchone()[0]

    def test_forget_also_removes_the_device_another_tab_saved_for_the_same_session(self):
        """E3: a aba B (lenta) gravou o aparelho desta sessão; a aba A usa "Sair e esquecer" com só o cookie da sessão."""
        token = self.session_without_device()
        only_session = '%s=%s' % (SESSION_COOKIE, token)
        saved_by_b = cookie_value(self.request('GET', '/api/state', only_session), DEVICE_COOKIE)[0]
        self.assertTrue(saved_by_b)
        self.assertEqual(self.known_devices(), 1)
        self.assertEqual(self.request('POST', '/sair-e-esquecer', only_session)['status'], 200)
        self.assertEqual(self.known_devices(), 0, 'o aparelho gravado pela outra aba também é esquecido')
        # Com o cookie de B no navegador, o aparelho não é mais conhecido: entra na contagem global como qualquer visitante.
        for index in range(cloud_app.LOGIN_GLOBAL_ATTEMPTS):
            self.enter_from(WRONG, '203.0.113.%d' % index)
        self.assertEqual(self.enter_from(PASSWORD, OWNER_REAL, HTTP_COOKIE='%s=%s' % (DEVICE_COOKIE, saved_by_b))['body'], {'error': BLOCKED_MESSAGE})

    def test_forget_with_the_other_tab_saving_in_the_middle(self):
        """E3 com gancho: B passa por valid() e grava o aparelho enquanto A já está saindo; nada sobra."""
        token = self.session_without_device()
        only_session = '%s=%s' % (SESSION_COOKIE, token)
        checked, release, answers = threading.Event(), threading.Event(), {}
        original = self.auth.ensure_device

        def ensure(device, session, now=None):
            checked.set()
            release.wait(5)
            return original(device, session, now)
        self.auth.ensure_device = ensure
        tab_b = threading.Thread(target=lambda: answers.setdefault('b', self.request('GET', '/api/state', only_session)))
        tab_b.start()
        self.assertTrue(checked.wait(5))
        release.set()
        tab_b.join(10)
        self.auth.ensure_device = original
        answers['a'] = self.request('POST', '/sair-e-esquecer', only_session)
        self.assertEqual((answers['a']['status'], answers['b']['status'], self.known_devices()), (200, 200, 0))

    def test_forget_while_another_tab_loads_without_a_device_in_a_loop(self):
        """Laço natural: sessão sem aparelho, a aba B carrega o estado e a aba A sai e esquece num instante qualquer
        (antes, 51 de 200 rodadas terminavam com um aparelho conhecido no navegador)."""
        lock, hits = threading.Lock(), 0

        def apply(jar, cookies):
            with lock:
                for header in cookies:
                    parsed = SimpleCookie()
                    parsed.load(header)
                    for name, morsel in parsed.items():
                        if morsel['max-age'] == '0' or not morsel.value:
                            jar.pop(name, None)
                        else:
                            jar[name] = morsel.value

        def header(jar):
            with lock:
                return '; '.join('%s=%s' % item for item in jar.items())
        for round_ in range(200):
            jar = {SESSION_COOKIE: self.session_without_device()}
            tab_b = threading.Thread(target=lambda: apply(jar, self.request('GET', '/api/state', header(jar))['cookies']))
            tab_b.start()
            if round_ % 2:
                time.sleep(0.0005 * (round_ % 7))
            apply(jar, self.request('POST', '/sair-e-esquecer', header(jar))['cookies'])
            tab_b.join(10)
            device = jar.get(DEVICE_COOKIE)
            if device:
                with closing(sqlite3.connect(self.auth.path)) as db:
                    hits += db.execute('SELECT COUNT(*) FROM devices WHERE digest=?', (hashlib.sha256(device.encode()).hexdigest(),)).fetchone()[0]
        self.assertEqual(hits, 0)

    def test_ensure_device_needs_a_live_session(self):
        token = cookie_value(self.enter_from(PASSWORD, OWNER_REAL), SESSION_COOKIE)[0]
        with closing(sqlite3.connect(self.auth.path)) as db, db:
            db.execute('DELETE FROM devices')
        self.assertIsNone(self.auth.ensure_device(None, 'sessao-inexistente'))
        self.assertIsNone(self.auth.ensure_device(None, ''))
        self.assertTrue(self.auth.ensure_device(None, token))
        self.auth.logout(token)
        self.assertIsNone(self.auth.ensure_device(None, token))

    def test_login_still_sends_the_session_cookie_last(self):
        entered = self.enter_from(PASSWORD, OWNER_REAL)
        self.assertEqual(len(entered['cookies']), 2)
        self.assertTrue(entered['cookies'][-1].startswith(SESSION_COOKIE + '='))
        self.assertTrue(self.auth.valid(cookie_value(entered, SESSION_COOKIE)[0]))

    def occupy(self, real, count=5, started=0.0):
        with closing(sqlite3.connect(self.auth.path)) as db, db:
            bucket = hashlib.sha256((SALT.hex() + real).encode()).hexdigest()
            for index in range(count):
                db.execute('INSERT INTO checking VALUES(?,?,?)', ('vaga-%s-%d' % (real, index), bucket, started))

    def test_simultaneous_check_slots_are_per_real_address(self):
        with patch.object(cloud_app.time, 'time', return_value=1.0):
            self.occupy(OTHER_ADDRESS)
            self.assertEqual(self.enter_from(PASSWORD, OTHER_ADDRESS)['body'], {'error': BUSY_MESSAGE})
            self.assertEqual(self.enter_from(PASSWORD, OWNER_REAL)['status'], 200)

    def test_global_cap_of_simultaneous_checks_spares_the_known_device(self):
        device, _ = cookie_value(self.enter_from(PASSWORD, OWNER_REAL), DEVICE_COOKIE)
        with patch.object(cloud_app.time, 'time', return_value=1.0):
            for index in range(cloud_app.LOGIN_GLOBAL_CHECKS):
                self.occupy('203.0.113.%d' % index, count=1)
            self.assertEqual(self.enter_from(PASSWORD, '203.0.113.150')['body'], {'error': BUSY_MESSAGE})
            self.assertEqual(self.enter_from(PASSWORD, OWNER_REAL, HTTP_COOKIE='%s=%s' % (DEVICE_COOKIE, device))['status'], 200)

    def test_owner_reads_the_address_diagnosis_and_visitors_do_not(self):
        session, _ = cookie_value(self.enter_from(PASSWORD, OWNER_REAL), SESSION_COOKIE)
        result = {}

        def get(cookie):
            env = {'PATH_INFO': '/api/acesso/endereco', 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https',
                   'HTTP_COOKIE': cookie, 'REMOTE_ADDR': BALANCER, **behind(OWNER_REAL)}
            body = b''.join(self.app(env, lambda status, headers: result.update(status=int(status.split()[0]))))
            return result['status'], json.loads(body)
        status, report = get('%s=%s' % (SESSION_COOKIE, session))
        self.assertEqual((status, report['endereco_da_contagem'], report['confia_no_proxy']), (200, OWNER_REAL, True))
        self.assertEqual(get('')[0], 401)


class OlderAccessBaseTest(unittest.TestCase):
    def test_devices_table_without_the_session_column_still_works(self):
        """access.sqlite3 de uma cópia de teste anterior: devices sem a coluna session ganha a coluna e funciona."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        with closing(sqlite3.connect(folder / 'access.sqlite3')) as db, db:
            db.execute('CREATE TABLE devices(digest TEXT PRIMARY KEY,expires REAL NOT NULL)')
            db.execute("INSERT INTO devices VALUES('antigo',1e12)")
        with patch.object(cloud_app.hashlib, 'pbkdf2_hmac', quick_hash):
            auth = CloudAuth(folder, credentials())
            criar_usuario(folder, credentials(), senha=PASSWORD)
            token, device = auth.enter(EMAIL, PASSWORD, ADDRESS, now=10.0)
            with closing(sqlite3.connect(auth.path)) as db:
                self.assertIn('session', [row[1] for row in db.execute('PRAGMA table_info(devices)')])
                self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0], 2)
            auth.logout(token, device, forget=True)
            with closing(sqlite3.connect(auth.path)) as db:
                self.assertEqual(db.execute('SELECT digest FROM devices').fetchall(), [('antigo',)])
            CloudAuth(folder, credentials())  # abrir de novo não tenta acrescentar a coluna outra vez


def _open_old_access_base(folder, start, results):
    """Processo filho: abre a base antiga ao mesmo tempo que os outros (como os processos da hospedagem)."""
    import cloud_app as module
    module.hashlib.pbkdf2_hmac = quick_hash
    start.wait(10)
    try:
        module.CloudAuth(folder, credentials())
        results.put('ok')
    except Exception as error:
        results.put('%s: %s' % (type(error).__name__, error))


class OlderAccessBaseConcurrencyTest(unittest.TestCase):
    def test_several_processes_open_the_old_base_at_the_same_time(self):
        """Antes, dois processos viam a coluna session faltando e o segundo ALTER falhava com "duplicate column name"."""
        import multiprocessing
        context = multiprocessing.get_context('spawn')
        errors = []
        for _ in range(8):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            folder = Path(tmp.name)
            with closing(sqlite3.connect(folder / 'access.sqlite3')) as db, db:  # base inteira do commit anterior, sem session
                db.executescript('CREATE TABLE sessions(digest TEXT PRIMARY KEY,expires REAL NOT NULL); CREATE TABLE attempts(bucket TEXT PRIMARY KEY,count INTEGER NOT NULL,expires REAL NOT NULL); '
                                 'CREATE TABLE checking(id TEXT PRIMARY KEY,bucket TEXT NOT NULL,started REAL NOT NULL); CREATE TABLE devices(digest TEXT PRIMARY KEY,expires REAL NOT NULL);')
            start, results = context.Barrier(6), context.Queue()
            workers = [context.Process(target=_open_old_access_base, args=(str(folder), start, results)) for _ in range(6)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(30)
            answers = [results.get(timeout=5) for _ in workers]
            errors.extend(answer for answer in answers if answer != 'ok')
            with closing(sqlite3.connect(folder / 'access.sqlite3')) as db:
                self.assertEqual([row[1] for row in db.execute('PRAGMA table_info(devices)')].count('session'), 1)
        self.assertEqual(errors, [])


class LocalModeTest(HttpLoginCase):
    """Fora da hospedagem nada muda: REMOTE_ADDR, mesmo que alguém escreva os cabeçalhos."""

    def test_insecure_local_server_ignores_proxy_headers(self):
        app = CloudApplication(self.folder, 'http://127.0.0.1:8123', allow_insecure_local=True)
        self.assertFalse(app.trust_proxy)
        self.app, self.auth = app, app.auth
        for index in range(5):
            env = {'HTTP_HOST': '127.0.0.1:8123', 'HTTP_ORIGIN': 'http://127.0.0.1:8123', 'wsgi.url_scheme': 'http', **behind('192.0.2.%d' % index)}
            self.assertEqual(self.enter(WRONG, '127.0.0.1', **env)['body'], {'error': WRONG_MESSAGE})
        env = {'HTTP_HOST': '127.0.0.1:8123', 'HTTP_ORIGIN': 'http://127.0.0.1:8123', 'wsgi.url_scheme': 'http', **behind('192.0.2.99')}
        self.assertEqual(self.enter(PASSWORD, '127.0.0.1', **env)['body'], {'error': BLOCKED_MESSAGE})

    def test_deployment_setting_turns_the_headers_off_and_other_values_fall_back_to_off(self):
        (self.folder / 'deployment.json').write_text(json.dumps({'origin': 'https://example.test', 'trust_proxy_headers': False}))
        app = CloudApplication(self.folder, 'https://example.test')
        self.assertFalse(app.trust_proxy)
        (self.folder / 'deployment.json').write_text(json.dumps({'origin': 'https://example.test'}))
        self.assertTrue(CloudApplication(self.folder, 'https://example.test').trust_proxy)
        # Um "false" entre aspas (ou qualquer outro valor) não derruba o site: desliga os cabeçalhos e avisa no log de erros.
        for value in ('false', 'sim', None, 0, 1):
            (self.folder / 'deployment.json').write_text(json.dumps({'origin': 'https://example.test', 'trust_proxy_headers': value}))
            with patch('sys.stderr', new_callable=io.StringIO) as log:
                self.assertFalse(CloudApplication(self.folder, 'https://example.test').trust_proxy, value)
            self.assertIn('trust_proxy_headers', log.getvalue())

    def test_with_headers_turned_off_the_balancer_is_one_shared_address(self):
        (self.folder / 'deployment.json').write_text(json.dumps({'origin': 'https://example.test', 'trust_proxy_headers': False}))
        self.app = CloudApplication(self.folder, 'https://example.test')
        self.auth = self.app.auth
        for index in range(5):
            self.enter(WRONG, BALANCER, **behind('203.0.113.%d' % index))
        self.assertEqual(self.enter(PASSWORD, BALANCER, **behind(OWNER_REAL))['body'], {'error': BLOCKED_MESSAGE})

    def test_login_route_takes_the_address_only_from_client_address(self):
        seen = []

        def fixed(environ, trust_proxy=False):
            seen.append((environ.get('REMOTE_ADDR'), trust_proxy))
            return 'endereco-ficticio'
        with patch.object(cloud_app, 'client_address', fixed):
            for index in range(5):
                self.enter(WRONG, '198.51.100.%d' % index)
            blocked = self.enter(PASSWORD, '198.51.100.200')
        self.assertEqual(blocked['body'], {'error': BLOCKED_MESSAGE})
        self.assertEqual(seen, [('198.51.100.%d' % index, True) for index in range(5)] + [('198.51.100.200', True)])
        self.assertEqual(self.enter(PASSWORD, '198.51.100.200')['status'], 200)

    def test_request_without_address_still_counts_in_a_shared_bucket(self):
        for _ in range(5):
            self.enter(WRONG, None)
        self.assertEqual(self.enter(PASSWORD, None)['body'], {'error': BLOCKED_MESSAGE})


class LogoutTest(HttpLoginCase):
    def post_exit(self, cookie, body=b'{}', **headers):
        result = {}
        env = {'PATH_INFO': '/sair', 'REQUEST_METHOD': 'POST', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie,
               'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)), 'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json',
               'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': ADDRESS, **headers}

        def start(status, response_headers):
            result.update(status=int(status.split()[0]), cookies=[value for key, value in response_headers if key == 'Set-Cookie'])
        result['body'] = json.loads(b''.join(self.app(env, start)))
        return result

    def session(self):
        return cookie_value(self.enter(PASSWORD), SESSION_COOKIE)[0]

    def test_exit_with_a_valid_session_ends_it(self):
        token = self.session()
        result = self.post_exit('%s=%s' % (SESSION_COOKIE, token))
        self.assertEqual((result['status'], result['body']), (200, {'ok': True}))
        self.assertEqual(result['cookies'], ['%s=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0' % SESSION_COOKIE])
        self.assertFalse(self.auth.valid(token))

    def devices(self):
        with closing(sqlite3.connect(self.auth.path)) as db:
            return db.execute('SELECT COUNT(*) FROM devices').fetchone()[0]

    def test_exit_keeps_the_device_and_exit_and_forget_removes_it(self):
        clear_session = '%s=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0' % SESSION_COOKIE
        clear_device = '%s=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0' % DEVICE_COOKIE
        for expired in (False, True):
            entered = self.enter(PASSWORD)
            token, device = cookie_value(entered, SESSION_COOKIE)[0], cookie_value(entered, DEVICE_COOKIE)[0]
            if expired:
                with closing(sqlite3.connect(self.auth.path)) as db, db:
                    db.execute('UPDATE sessions SET expires=0')
            cookie = '%s=%s; %s=%s' % (SESSION_COOKIE, token, DEVICE_COOKIE, device)
            kept = self.post_exit(cookie)
            self.assertEqual((kept['status'], kept['cookies'], self.devices()), (200, [clear_session], 1), 'Sair mantém o aparelho')
            forgot = self.post_exit(cookie, PATH_INFO='/sair-e-esquecer')
            self.assertEqual((forgot['status'], forgot['body']), (200, {'ok': True, 'next': '/entrar'}))
            self.assertEqual((forgot['cookies'], self.devices()), ([clear_device, clear_session], 0))
        # Um visitante não apaga o aparelho de outra pessoa: só o do cookie que ele mesmo manda.
        device = cookie_value(self.enter(PASSWORD), DEVICE_COOKIE)[0]
        self.post_exit('%s=inventado-123' % DEVICE_COOKIE, PATH_INFO='/sair-e-esquecer')
        self.assertEqual(self.devices(), 1)
        self.assertTrue(device)

    def test_exit_without_session_accepts_only_small_bodies(self):
        """POST sem sessão (sair) lia e interpretava até 14 MB de qualquer visitante."""
        for path in ('/sair', '/sair-e-esquecer', '/entrar'):
            big = self.post_exit('', PATH_INFO=path, body=b'{"x":"' + b'a' * 8990 + b'"}')
            self.assertEqual((big['status'], big['body']), (400, {'error': 'O envio excedeu o tamanho permitido.'}), path)
        token = self.session()
        owner = self.post_exit('%s=%s' % (SESSION_COOKIE, token), body=b'{"x":"' + b'a' * 8990 + b'"}')
        self.assertEqual(owner['status'], 200, 'com sessão, o teto continua o de sempre')

    def test_exit_with_an_expired_session_succeeds_and_points_to_the_password(self):
        token = self.session()
        with closing(sqlite3.connect(self.auth.path)) as db, db:
            db.execute('UPDATE sessions SET expires=0')
        self.assertFalse(self.auth.valid(token))
        for cookie in ('%s=%s' % (SESSION_COOKIE, token), '%s=inexistente' % SESSION_COOKIE, ''):
            result = self.post_exit(cookie)
            self.assertEqual((result['status'], result['body']), (200, {'ok': True, 'next': '/entrar'}), cookie)
            self.assertEqual(result['cookies'], ['%s=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0' % SESSION_COOKIE])
        self.assertEqual(self.sessions(), 0)

    def test_exit_from_another_site_is_still_refused(self):
        for headers in ({'HTTP_ORIGIN': 'https://outro.test'}, {'HTTP_X_META_REQUEST': ''}, {'CONTENT_TYPE': 'text/plain'}):
            result = self.post_exit('', **headers)
            self.assertEqual((result['status'], result['cookies']), (403, []), headers)

    def test_other_posts_without_session_are_still_refused(self):
        result = self.post_exit('', PATH_INFO='/api/command')
        self.assertEqual((result['status'], result['body']), (401, {'error': 'Entre no seu painel para alterar registros.'}))


if __name__ == '__main__':
    unittest.main()
