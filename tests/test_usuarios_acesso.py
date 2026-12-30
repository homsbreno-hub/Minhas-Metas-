"""Entrada com e-mail e senha (issue #80): usuários, vínculos de sessão e de aparelho, limites (sem limite por e-mail na 3.10.0) e saudação.

Dados fictícios: pessoa@exemplo.invalid, senha fictícia e "Pessoa fictícia". O PBKDF2 é trocado por um cálculo barato
onde há dezenas de tentativas; o caminho com o PBKDF2 real está em test_landing, test_evolucao e nos demais que usam
tests/acesso_ficticio.py sem ``compute``.
"""
import copy
import hashlib
import io
import json
import re
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

import access_users
import cloud_app
from acesso_ficticio import APELIDO, EMAIL, SAL, SENHA, credenciais, criar_acesso, criar_usuario
from cloud_app import CloudApplication, CloudAuth, DEVICE_COOKIE, SESSION_COOKIE
from domain import Store

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Nome da configuração', seed=[], schedule=[], monthly_goals={'2026-12': 50000})
WRONG = 'senha-errada-ficticia'
OTHER_EMAIL = 'outra.pessoa@exemplo.invalid'
ADDRESS = '198.51.100.7'
WRONG_LOGIN = 'E-mail ou senha não conferem.'
BLOCKED = 'Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.'
SIGNED_OUT = 'Entre com seu e-mail e sua senha para acessar seus dados.'
NOW = 1000.0


def quick_hash(name, password, salt, iterations, dklen=None):
    return hashlib.sha256(salt + password).digest()


def email_bucket(email):
    return hashlib.sha256((SAL.hex() + 'email:' + email).encode()).hexdigest()


class NormalizeEmailTest(unittest.TestCase):
    def test_accepts_what_the_email_field_accepts_in_lowercase_and_trimmed(self):
        for typed, kept in [('  Pessoa@Exemplo.INVALID ', 'pessoa@exemplo.invalid'), ('a@b', 'a@b'),
                            ("p.e!s#s$o%a&'*+/=?^_`{|}~-@exemplo.invalid", "p.e!s#s$o%a&'*+/=?^_`{|}~-@exemplo.invalid"),
                            ('pessoa@sub-dominio.exemplo.invalid', 'pessoa@sub-dominio.exemplo.invalid'),
                            ('pessoa@xn--exmplo-gva.invalid', 'pessoa@xn--exmplo-gva.invalid'),  # domínio internacional em punycode
                            ('p@' + 'a' * 63 + '.invalid', 'p@' + 'a' * 63 + '.invalid'),
                            ('\tpessoa@exemplo.invalid\n', 'pessoa@exemplo.invalid')]:
            self.assertEqual(access_users.normalize_email(typed), kept, typed)

    def test_refuses_what_the_email_field_refuses_or_rewrites(self):
        for typed in (None, 42, b'pessoa@exemplo.invalid', '', 'a@', '@b', 'ab', 'pessoa', 'pessoa@@exemplo.invalid',
                      'pes@soa@exemplo.invalid', 'pes soa@exemplo.invalid', 'pessoa@exem plo.invalid', 'pessôa@exemplo.invalid',
                      'pessoa@exêmplo.invalid', 'pessoa@例え.テスト', 'peKoa@exemplo.invalid',  # sinal de kelvin vira "k" no lower()
                      'pessoa@-exemplo.invalid', 'pessoa@exemplo-.invalid', 'pessoa@exemplo..invalid', 'pessoa@.exemplo.invalid',
                      'pessoa@exemplo.invalid.', 'pessoa@exemplo_invalid', '"pessoa"@exemplo.invalid', 'pessoa(x)@exemplo.invalid',
                      'p@' + 'a' * 64 + '.invalid', 'p' * 250 + '@a.bc', 'pessoa@exemplo.invalid\x00'):
            self.assertIsNone(access_users.normalize_email(typed), repr(typed))

    def test_database_check_refuses_what_normalize_would_refuse(self):
        with tempfile.TemporaryDirectory() as folder, closing(sqlite3.connect(Path(folder) / 'a.sqlite3')) as db:
            access_users.ensure_schema(db)
            insert = 'INSERT INTO users(email,preferred_name,salt,iterations,password_hash,created) VALUES(?,?,?,?,?,?)'
            for email in ('Pessoa@exemplo.invalid', 'pessôa@exemplo.invalid', 'pes soa@exemplo.invalid', 'semarroba', '@x.y'):
                with self.assertRaises(sqlite3.IntegrityError, msg=email):
                    db.execute(insert, (email, 'P', '00', 600000, '00', 0))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(insert, (EMAIL, ' ', '00', 600000, '00', 0))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(insert, (EMAIL, 'P', '00', 1000, '00', 0))
            db.execute(insert, (EMAIL, 'P', '00', 600000, '00', 0))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(insert, (EMAIL, 'Outro', '00', 600000, '00', 0))


class AccessCase(unittest.TestCase):
    """CloudAuth sobre uma pasta temporária com owner-auth.json e o usuário 1 fictícios."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.hashed = []
        hashing = patch.object(access_users.hashlib, 'pbkdf2_hmac', self.observed_hash)
        hashing.start()
        self.addCleanup(hashing.stop)
        self.credentials = criar_acesso(self.folder, compute=quick_hash)
        self.auth = CloudAuth(self.folder, self.credentials)
        del self.hashed[:]  # o script do dono confere a senha atual e faz a conferência de ponta a ponta

    def observed_hash(self, name, password, salt, iterations, dklen=None):
        self.hashed.append((password.decode(), salt.hex()))
        return quick_hash(name, password, salt, iterations, dklen)

    def db(self):
        return closing(sqlite3.connect(self.auth.path))

    def rows(self, sql, *args):
        with self.db() as db:
            return db.execute(sql, args).fetchall()

    def attempt(self, email, password, now=NOW, remote=ADDRESS, device=None):
        try:
            return ('ok',) + self.auth.enter(email, password, remote, device, now)
        except ValueError as error:
            return ('recusado', str(error))

    def second_user(self, status='ativo', email=OTHER_EMAIL):
        return criar_usuario(self.folder, credenciais('outra-senha-ficticia', quick_hash, bytes(range(1, 17))), email, 'Outra pessoa', 2, status)

    def old_device(self, expires=NOW + 10000, session=None):
        """Aparelho gravado pela 3.9.0 (sem vínculo em device_users), como depois do instalador e antes do Reload."""
        device = 'aparelho-antigo-%d' % len(self.rows('SELECT digest FROM devices'))
        with self.db() as db, db:
            db.execute('INSERT INTO devices VALUES(?,?,?)', (hashlib.sha256(device.encode()).hexdigest(), expires, session))
        return device

    def old_session(self, expires=NOW + 10000):
        """Sessão gravada pela 3.9.0 (INSERT posicional, sem vínculo em session_users)."""
        token = 'sessao-antiga-%d' % len(self.rows('SELECT digest FROM sessions'))
        with self.db() as db, db:
            db.execute('INSERT INTO sessions VALUES(?,?)', (hashlib.sha256(token.encode()).hexdigest(), expires))
        return token

    def block_global(self, now=NOW):
        with self.db() as db, db:
            db.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?)', (cloud_app.GLOBAL_BUCKET, cloud_app.LOGIN_GLOBAL_ATTEMPTS, now + 900))


class SchemaTest(AccessCase):
    def test_new_tables_only_and_old_tables_unchanged(self):
        tables = {name: sql for name, sql in self.rows("SELECT name,sql FROM sqlite_master WHERE type IN ('table','index') AND sql IS NOT NULL")}
        self.assertEqual(set(tables), {'sessions', 'attempts', 'checking', 'devices', 'users', 'session_users', 'device_users', 'session_users_user'})
        self.assertEqual([row[1] for row in self.rows('PRAGMA table_info(sessions)')], ['digest', 'expires'])
        self.assertEqual([row[1] for row in self.rows('PRAGMA table_info(devices)')], ['digest', 'expires', 'session'])
        self.assertEqual([row[1] for row in self.rows('PRAGMA table_info(attempts)')], ['bucket', 'count', 'expires'])
        self.assertEqual([row[1] for row in self.rows('PRAGMA table_info(checking)')], ['id', 'bucket', 'started'])

    def test_user_one_copies_salt_and_hash_of_owner_auth(self):
        user = self.rows('SELECT id,email,full_name,preferred_name,salt,iterations,password_hash,status FROM users')
        self.assertEqual(user, [(1, EMAIL, '', APELIDO, self.credentials['salt'], 600000, self.credentials['password_hash'], 'ativo')])


class LoginTest(AccessCase):
    def test_enters_with_uppercase_and_spaces_around_the_email(self):
        result = self.attempt('  PESSOA@Exemplo.Invalid  ', SENHA)
        self.assertEqual(result[0], 'ok')
        self.assertEqual(self.auth.user_for(result[1], NOW + 1), 1)
        self.assertEqual(self.rows('SELECT user_id FROM session_users'), [(1,)])
        self.assertEqual(self.rows('SELECT user_id FROM device_users'), [(1,)])

    def test_same_answer_for_wrong_password_unknown_email_blocked_user_and_user_two(self):
        self.second_user()
        answers = {'senha errada': self.attempt(EMAIL, WRONG), 'e-mail inexistente': self.attempt('ninguem@exemplo.invalid', SENHA),
                   'usuario 2 com a senha dele': self.attempt(OTHER_EMAIL, 'outra-senha-ficticia'),
                   'formato invalido': self.attempt('sem-arroba', SENHA), 'senha curta': self.attempt(EMAIL, 'curta')}
        with self.db() as db, db:
            db.execute("UPDATE users SET status='bloqueado' WHERE id=1")
        answers['usuario bloqueado'] = self.attempt(EMAIL, SENHA, remote='203.0.113.1')
        self.assertEqual(answers, {name: ('recusado', WRONG_LOGIN) for name in answers})
        self.assertEqual(self.rows('SELECT COUNT(*) FROM sessions'), [(0,)])

    def test_pbkdf2_runs_once_per_attempt_and_with_the_fake_credential_without_user(self):
        self.attempt(EMAIL, WRONG)
        self.attempt('ninguem@exemplo.invalid', WRONG)
        self.second_user()
        self.attempt(OTHER_EMAIL, 'outra-senha-ficticia')
        self.assertEqual(len(self.hashed), 3)
        self.assertEqual(self.hashed[0][1], self.credentials['salt'])
        self.assertEqual(self.hashed[1][1], self.auth.dummy['salt'])
        self.assertEqual(self.hashed[2][1], self.auth.dummy['salt'], 'id diferente de 1: credencial falsa (trava até a #77)')
        self.assertEqual(self.auth.dummy['iterations'], self.credentials['iterations'])

    def test_invalid_format_neither_hashes_nor_counts(self):
        for email, password in (('', SENHA), (None, SENHA), (['x'], SENHA), ('pessôa@exemplo.invalid', SENHA), (EMAIL, None),
                                (EMAIL, 'x' * 513), (EMAIL, 'curta'), ('a' * 300 + '@b.c', SENHA)):
            self.assertEqual(self.attempt(email, password), ('recusado', WRONG_LOGIN))
        self.assertEqual((self.hashed, self.rows('SELECT * FROM attempts')), ([], []))

    def test_no_email_limit_a_third_party_does_not_lock_the_owner_out(self):
        # Decisão do dono de 28/12/2026: sem limite por e-mail na 3.10.0 (volta na #79). Um terceiro que sabe o e-mail do
        # dono erra a senha muitas vezes de um único endereço: só esse endereço fica bloqueado.
        for index in range(8):
            expected = WRONG_LOGIN if index < 5 else BLOCKED
            self.assertEqual(self.attempt(EMAIL, WRONG, NOW + index, '203.0.113.66'), ('recusado', expected), index)
        # O dono, de outro endereço e de um aparelho novo (sem cookie), entra na hora.
        result = self.attempt(EMAIL, SENHA, NOW + 10, '192.0.2.50')
        self.assertEqual(result[0], 'ok')
        self.assertTrue(result[2], 'aparelho novo criado')
        # Nenhuma contagem por e-mail foi gravada; o endereço do terceiro continua bloqueado.
        self.assertEqual(self.rows('SELECT COUNT(*) FROM attempts WHERE bucket=?', email_bucket(EMAIL)), [(0,)])
        self.assertEqual(self.attempt(EMAIL, SENHA, NOW + 11, '203.0.113.66'), ('recusado', BLOCKED))

    def test_no_email_limit_across_addresses_below_the_global(self):
        # Cinco ou mais erros com o e-mail do dono, cada um de um endereço, abaixo do global: o dono entra de um aparelho novo.
        for index in range(12):
            self.assertEqual(self.attempt(EMAIL, WRONG, NOW + index, '203.0.113.%d' % index), ('recusado', WRONG_LOGIN))
        self.assertEqual(self.attempt(EMAIL, SENHA, NOW + 20, '192.0.2.51')[0], 'ok')
        self.assertEqual(self.attempt('ninguem@exemplo.invalid', WRONG, NOW + 21, '192.0.2.52'), ('recusado', WRONG_LOGIN))

    def test_success_keeps_the_global_count(self):
        self.attempt(EMAIL, WRONG, NOW, '203.0.113.1')
        self.assertEqual(self.attempt(EMAIL, SENHA, NOW + 1, '203.0.113.1')[0], 'ok')
        self.assertEqual(self.rows('SELECT count FROM attempts WHERE bucket=?', cloud_app.GLOBAL_BUCKET), [(1,)])
        self.assertEqual(self.rows('SELECT COUNT(*) FROM attempts WHERE bucket<>?', cloud_app.GLOBAL_BUCKET), [(0,)])


class KnownDeviceTest(AccessCase):
    def known_device(self):
        result = self.attempt(EMAIL, SENHA, NOW, '192.0.2.1')
        self.assertEqual(result[0], 'ok')
        return result[2]

    def test_known_device_is_spared_from_the_global_limit_even_with_a_wrong_email(self):
        device = self.known_device()
        self.block_global()
        self.assertEqual(self.attempt(EMAIL, SENHA, NOW + 6, '192.0.2.77'), ('recusado', BLOCKED), 'aparelho novo: bloqueado')
        # No aparelho de sempre, o e-mail digitado errado dá a mensagem de sempre, nunca "Muitas tentativas".
        for typed in ('pesoa@exemplo.invalid', 'ninguem@exemplo.invalid', EMAIL):
            self.assertEqual(self.attempt(typed, WRONG, NOW + 7, '192.0.2.77', device), ('recusado', WRONG_LOGIN), typed)
        result = self.attempt(EMAIL, SENHA, NOW + 8, '192.0.2.77', device)
        self.assertEqual(result[0], 'ok')
        self.assertEqual(result[2], device, 'o mesmo aparelho é renovado')

    def test_known_device_still_has_its_own_limit(self):
        device = self.known_device()
        for index in range(5):
            self.attempt('pesoa@exemplo.invalid', WRONG, NOW + index, device=device)
        self.assertEqual(self.attempt(EMAIL, SENHA, NOW + 6, device=device), ('recusado', BLOCKED))

    def test_device_of_another_user_counts_only_its_own_attempts(self):
        self.second_user()
        device = 'aparelho-da-outra-pessoa'
        with self.db() as db, db:
            digest = hashlib.sha256(device.encode()).hexdigest()
            db.execute('INSERT INTO devices(digest,expires,session) VALUES(?,?,NULL)', (digest, NOW + 10000))
            db.execute('INSERT INTO device_users(device_digest,user_id) VALUES(?,2)', (digest,))
        for index in range(5):
            self.attempt(EMAIL, WRONG, NOW + index, '203.0.113.%d' % index)
        self.block_global()
        # Como na 3.9.0: aparelho conhecido conta só as próprias tentativas; os erros com o e-mail do usuário 1 vindos de
        # outros endereços e o global não se aplicam (sem limite por e-mail na 3.10.0).
        self.assertEqual(self.attempt('ninguem@exemplo.invalid', WRONG, NOW + 6, device=device), ('recusado', WRONG_LOGIN))
        for index in range(4):
            self.attempt(OTHER_EMAIL, WRONG, NOW + 7 + index, device=device)
        self.assertEqual(self.attempt(OTHER_EMAIL, 'outra-senha-ficticia', NOW + 12, device=device), ('recusado', BLOCKED),
                         'a quinta falha no aparelho bloqueia o aparelho')

    def test_device_of_a_blocked_user_is_not_known(self):
        device = self.known_device()
        with self.db() as db, db:
            db.execute("UPDATE users SET status='bloqueado' WHERE id=1")
        self.block_global()
        self.assertEqual(self.attempt(EMAIL, SENHA, NOW + 1, device=device), ('recusado', BLOCKED))


class OldDeviceTest(AccessCase):
    """Aparelho sem vínculo, gravado pelo código da 3.9.0 depois da migração."""

    def test_old_device_stays_known_while_user_one_is_the_only_user(self):
        device = self.old_device()
        self.block_global()
        self.assertEqual(self.attempt('pesoa@exemplo.invalid', WRONG, NOW, device=device), ('recusado', WRONG_LOGIN))
        result = self.attempt(EMAIL, SENHA, NOW + 1, device=device)
        self.assertEqual((result[0], result[2]), ('ok', device))
        self.assertEqual(self.rows('SELECT user_id FROM device_users WHERE device_digest=?', hashlib.sha256(device.encode()).hexdigest()), [(1,)],
                         'enter() grava o vínculo que faltava')

    def test_old_device_is_not_known_with_two_users(self):
        device = self.old_device()
        self.second_user()
        self.block_global()
        self.assertEqual(self.attempt(EMAIL, SENHA, NOW, device=device), ('recusado', BLOCKED))

    def test_old_device_is_not_known_with_no_user(self):
        device = self.old_device()
        with self.db() as db, db:
            db.execute('DELETE FROM users')
        self.block_global()
        self.assertEqual(self.attempt(EMAIL, SENHA, NOW, device=device), ('recusado', BLOCKED))

    def test_expired_old_device_is_not_known(self):
        device = self.old_device(expires=NOW - 1)
        self.block_global()
        self.assertEqual(self.attempt(EMAIL, SENHA, NOW, device=device), ('recusado', BLOCKED))

    def test_ensure_device_links_an_old_device_without_a_new_cookie(self):
        device = self.old_device()
        token = self.attempt(EMAIL, SENHA, NOW, '192.0.2.1')[1]
        with self.db() as db, db:
            db.execute('DELETE FROM device_users WHERE device_digest=?', (hashlib.sha256(device.encode()).hexdigest(),))
        self.assertIsNone(self.auth.ensure_device(device, token, NOW + 1))
        self.assertEqual(self.rows('SELECT user_id FROM device_users WHERE device_digest=?', hashlib.sha256(device.encode()).hexdigest()), [(1,)])
        # De novo: nada muda, nenhuma linha a mais.
        self.assertIsNone(self.auth.ensure_device(device, token, NOW + 2))
        self.assertEqual(self.rows('SELECT COUNT(*) FROM device_users'), [(2,)])


class SessionUserTest(AccessCase):
    def test_linked_session(self):
        token = self.attempt(EMAIL, SENHA)[1]
        self.assertEqual(self.auth.session_user(token, NOW + 1), {'id': 1, 'preferred_name': APELIDO})
        self.assertTrue(self.auth.valid(token, NOW + 1))
        self.assertIsNone(self.auth.user_for(token, NOW + cloud_app.SESSION_SECONDS + 1), 'sessão vencida')

    def test_unlinked_session_counts_as_user_one_and_gets_the_link(self):
        token = self.old_session()
        self.assertEqual(self.auth.user_for(token, NOW), 1)
        self.assertEqual(self.rows('SELECT user_id FROM session_users'), [(1,)])

    def test_unlinked_session_with_zero_or_two_users_is_refused(self):
        token = self.old_session()
        self.second_user()
        self.assertIsNone(self.auth.user_for(token, NOW))
        with self.db() as db, db:
            db.execute('DELETE FROM users')
        self.assertIsNone(self.auth.user_for(token, NOW))
        self.assertEqual(self.rows('SELECT COUNT(*) FROM session_users'), [(0,)])

    def test_blocked_user_loses_the_session_at_the_next_request(self):
        token = self.attempt(EMAIL, SENHA)[1]
        with self.db() as db, db:
            db.execute("UPDATE users SET status='bloqueado' WHERE id=1")
        self.assertIsNone(self.auth.user_for(token, NOW + 1))
        with self.db() as db, db:
            db.execute("UPDATE users SET status='ativo' WHERE id=1")
        self.assertEqual(self.auth.user_for(token, NOW + 1), 1, 'só leitura: nada foi apagado')

    def test_session_of_user_two_is_refused(self):
        self.second_user()
        token = self.old_session()
        with self.db() as db, db:
            db.execute('INSERT INTO session_users VALUES(?,2)', (hashlib.sha256(token.encode()).hexdigest(),))
        self.assertIsNone(self.auth.user_for(token, NOW))

    def test_session_linked_to_a_missing_user_is_refused(self):
        token = self.old_session()
        with self.db() as db, db:
            db.execute('INSERT INTO session_users VALUES(?,7)', (hashlib.sha256(token.encode()).hexdigest(),))
        self.assertIsNone(self.auth.user_for(token, NOW))

    def test_logout_and_forget_remove_the_links(self):
        _, token, device = self.attempt(EMAIL, SENHA, NOW, '192.0.2.1')
        self.auth.logout(token, device)
        self.assertEqual((self.rows('SELECT COUNT(*) FROM session_users'), self.rows('SELECT COUNT(*) FROM device_users')), ([(0,)], [(1,)]))
        _, token, device = self.attempt(EMAIL, SENHA, NOW + 1, '192.0.2.1', device)
        other = self.auth.ensure_device(None, token, NOW + 2)  # outra aba gravou outro aparelho para a mesma sessão
        self.assertTrue(other)
        self.assertEqual(self.rows('SELECT COUNT(*) FROM device_users'), [(2,)])
        self.auth.logout(token, device, forget=True)
        self.assertEqual([self.rows('SELECT COUNT(*) FROM ' + name) for name in ('sessions', 'session_users', 'devices', 'device_users')],
                         [[(0,)]] * 4)

    def test_orphan_links_are_harmless_and_cleaned_on_login(self):
        token = self.attempt(EMAIL, SENHA)[1]
        with self.db() as db, db:  # volta à 3.9.0 que apagou a sessão e o aparelho
            db.execute('DELETE FROM sessions')
            db.execute('DELETE FROM devices')
        self.assertIsNone(self.auth.user_for(token, NOW + 1))
        self.attempt(EMAIL, SENHA, NOW + 2)
        self.assertEqual(self.rows('SELECT COUNT(*) FROM session_users'), [(1,)])
        self.assertEqual(self.rows('SELECT COUNT(*) FROM device_users'), [(1,)])


def _open_old_base(folder, start, results):
    """Processo filho: abre uma base 3.9.0 ao mesmo tempo que os outros (como os processos da hospedagem)."""
    import cloud_app as module
    start.wait(10)
    try:
        module.CloudAuth(folder, credenciais(SENHA, quick_hash))
        results.put('ok')
    except Exception as error:
        results.put('%s: %s' % (type(error).__name__, error))


class OldBaseConcurrencyTest(unittest.TestCase):
    def test_several_processes_open_a_390_base_at_the_same_time(self):
        import multiprocessing
        context = multiprocessing.get_context('spawn')
        for _ in range(4):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            folder = Path(tmp.name)
            with closing(sqlite3.connect(folder / 'access.sqlite3')) as db, db:  # esquema da 3.9.0, com linhas
                db.executescript('CREATE TABLE sessions(digest TEXT PRIMARY KEY,expires REAL NOT NULL); CREATE TABLE attempts(bucket TEXT PRIMARY KEY,count INTEGER NOT NULL,expires REAL NOT NULL); '
                                 'CREATE TABLE checking(id TEXT PRIMARY KEY,bucket TEXT NOT NULL,started REAL NOT NULL); CREATE TABLE devices(digest TEXT PRIMARY KEY,expires REAL NOT NULL,session TEXT);')
                db.execute("INSERT INTO sessions VALUES('s',1e12)")
                db.execute("INSERT INTO devices VALUES('d',1e12,'s')")
            start, results = context.Barrier(6), context.Queue()
            workers = [context.Process(target=_open_old_base, args=(str(folder), start, results)) for _ in range(6)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(30)
            self.assertEqual([results.get(timeout=5) for _ in workers], ['ok'] * 6)
            with closing(sqlite3.connect(folder / 'access.sqlite3')) as db:
                self.assertEqual(db.execute('SELECT * FROM sessions').fetchall(), [('s', 1e12)])
                self.assertEqual(db.execute('SELECT * FROM devices').fetchall(), [('d', 1e12, 's')])
                self.assertEqual(db.execute('SELECT COUNT(*) FROM users').fetchone()[0], 0)


class HttpCase(AccessCase):
    def setUp(self):
        super().setUp()
        Store(self.folder, copy.deepcopy(CONFIG))
        (self.folder / 'config.json').write_text(json.dumps(CONFIG))
        self.app = CloudApplication(self.folder, 'https://example.test')
        self.auth = self.app.auth

    def request(self, path, payload=None, cookie='', method=None, raw=None):
        body = raw if raw is not None else json.dumps(payload).encode() if payload is not None else b''
        result = {}
        env = {'PATH_INFO': path, 'REQUEST_METHOD': method or ('POST' if body else 'GET'), 'HTTP_HOST': 'example.test',
               'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie, 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
               'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': ADDRESS}

        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers), cookies=[v for k, v in headers if k == 'Set-Cookie'])
        data = b''.join(self.app(env, start))
        try:
            result['body'] = json.loads(data)
        except ValueError:
            result['body'] = data
        return result

    def login(self, email=EMAIL, password=SENHA):
        answer = self.request('/entrar', {'email': email, 'password': password})
        self.assertEqual(answer['status'], 200, answer['body'])
        jar = SimpleCookie()
        for header in answer['cookies']:
            jar.load(header)
        return '%s=%s; %s=%s' % (SESSION_COOKIE, jar[SESSION_COOKIE].value, DEVICE_COOKIE, jar[DEVICE_COOKIE].value)

    def sessions(self):
        return self.rows('SELECT COUNT(*) FROM sessions')[0][0]


class HttpLoginTest(HttpCase):
    def test_login_by_email_and_password(self):
        cookie = self.login(' Pessoa@EXEMPLO.invalid ')
        self.assertEqual(self.request('/api/state', cookie=cookie)['status'], 200)
        self.assertEqual(self.request('/health', cookie=cookie)['body']['owner_authenticated'], True)
        self.assertEqual(self.request('/health')['body']['owner_authenticated'], False)

    def test_identical_status_and_message_for_every_refusal(self):
        self.second_user()
        cases = [{'email': EMAIL, 'password': WRONG}, {'email': 'ninguem@exemplo.invalid', 'password': SENHA},
                 {'email': OTHER_EMAIL, 'password': 'outra-senha-ficticia'}, {'email': 'malformado', 'password': SENHA},
                 {'password': SENHA}, {'email': EMAIL}, {}]
        answers = [self.request('/entrar', body) for body in cases]
        for body, answer in zip(cases, answers):
            self.assertEqual((answer['status'], answer['body']), (400, {'error': WRONG_LOGIN}), body)
            self.assertEqual(answer['cookies'], [], body)
        self.assertEqual(self.sessions(), 0)

    def test_post_root_without_session_does_not_log_in(self):
        answer = self.request('/', {'email': EMAIL, 'password': SENHA})
        self.assertEqual((answer['status'], answer['body']), (401, {'error': 'Entre no seu painel para alterar registros.'}))
        self.assertEqual((self.sessions(), self.hashed), (0, []))

    def test_visitor_gets_401_on_data_and_303_on_panel_files(self):
        self.assertEqual((self.request('/api/state')['status'], self.request('/api/state')['body']), (401, {'error': SIGNED_OUT}))
        self.assertEqual(self.request('/api/action', {'action': 'undo'})['status'], 401)
        panel = self.request('/app.js')
        self.assertEqual((panel['status'], panel['headers'].get('Location')), (303, '/entrar'))

    def test_login_page_has_email_and_password_fields(self):
        html = self.request('/entrar')['body'].decode()
        for piece in ('id="owner-email"', 'type="email"', 'autocomplete="username"', 'maxlength="254"', 'id="owner-password"',
                      'autocomplete="current-password"', 'Digite seu e-mail e sua senha para continuar.', 'Perdeu o acesso? Fale com o suporte.'):
            self.assertIn(piece, html)
        self.assertLess(html.index('owner-email'), html.index('owner-password'))
        # Sem script inline, com ou sem atributos (a CSP bloquearia, mas a página não pode depender só dela), sem estilo nem
        # evento em atributo (mesma conferência de test_landing.py).
        self.assertIsNone(re.search(r'<script(?![^>]*\bsrc=)', html), 'sem script inline')
        self.assertIsNone(re.search(r'<[^>]*\son[a-z]+\s*=', html, re.I), 'sem evento em atributo')
        self.assertNotIn(' style=', html)

    def test_get_root_links_an_old_device(self):
        cookie = self.login()
        device = cookie.split(DEVICE_COOKIE + '=')[1]
        with self.db() as db, db:
            db.execute('DELETE FROM device_users')
        page = self.request('/', cookie=cookie)
        self.assertEqual(page['status'], 200)
        self.assertEqual(page['cookies'], [], 'aparelho existente: nenhum cookie novo')
        self.assertEqual(self.rows('SELECT user_id FROM device_users WHERE device_digest=?', hashlib.sha256(device.encode()).hexdigest()), [(1,)])

    def test_old_session_cookie_still_opens_the_panel_and_gains_a_linked_device(self):
        token = self.old_session(expires=time.time() + 3600)
        page = self.request('/', cookie='%s=%s' % (SESSION_COOKIE, token))
        self.assertEqual(page['status'], 200)
        self.assertEqual(len([c for c in page['cookies'] if c.startswith(DEVICE_COOKIE)]), 1)
        self.assertEqual(self.rows('SELECT user_id FROM session_users'), [(1,)])
        self.assertEqual(self.rows('SELECT user_id FROM device_users'), [(1,)])

    def test_exit_and_forget_through_http(self):
        cookie = self.login()
        self.assertEqual(self.request('/sair', {}, cookie)['status'], 200)
        self.assertEqual((self.rows('SELECT COUNT(*) FROM session_users'), self.rows('SELECT COUNT(*) FROM device_users')), ([(0,)], [(1,)]))
        cookie = self.login()  # sem o cookie do primeiro aparelho: um segundo aparelho
        forgotten = hashlib.sha256(cookie.split(DEVICE_COOKIE + '=')[1].encode()).hexdigest()
        self.assertEqual(self.rows('SELECT COUNT(*) FROM device_users'), [(2,)])
        self.assertEqual(self.request('/sair-e-esquecer', {}, cookie)['status'], 200)
        self.assertEqual(self.rows('SELECT COUNT(*) FROM session_users'), [(0,)])
        self.assertEqual(self.rows('SELECT COUNT(*) FROM device_users WHERE device_digest=?', forgotten), [(0,)])
        self.assertEqual(self.rows('SELECT device_digest FROM device_users'), self.rows('SELECT digest FROM devices'), 'o primeiro aparelho continua')


class GreetingTest(HttpCase):
    """Saudação do painel: "como quer ser chamado" (users.preferred_name), também depois de uma ação."""

    def test_state_and_every_answer_with_state_bring_the_preferred_name(self):
        cookie = self.login()
        self.assertEqual(self.request('/api/state', cookie=cookie)['body']['owner'], APELIDO)
        proposal = self.request('/api/propose', {'kind': 'pending', 'source': 'Freela fictício', 'label': 'Teste', 'date': '2026-12-10',
                                                 'amounts': ['100'], 'income_category': 'freelance', 'request_key': 'saudacao'}, cookie)
        applied = self.request('/api/apply', {'id': proposal['body']['id'], 'revision': 0}, cookie)
        self.assertEqual((applied['status'], applied['body']['state']['owner']), (200, APELIDO))
        row = [r for r in self.request('/api/state', cookie=cookie)['body']['ledger'] if r['label'] == 'Teste'][0]
        action = self.request('/api/action', {'action': 'cancel', 'id': row['id'], 'revision': 0, 'request_key': 'saudacao-cancelar'}, cookie)
        self.assertEqual((action['status'], action['body']['state']['owner']), (200, APELIDO))

    def test_config_owner_is_untouched_and_stays_the_reserve(self):
        cookie = self.login()
        self.assertEqual(json.loads((self.folder / 'config.json').read_text())['owner'], 'Nome da configuração')
        self.assertEqual(self.app.server.store.snapshot()['owner'], 'Nome da configuração')
        with self.db() as db, db:
            db.execute("UPDATE users SET preferred_name='Apelido trocado' WHERE id=1")
        self.assertEqual(self.request('/api/state', cookie=cookie)['body']['owner'], 'Apelido trocado')

    def test_chat_answer_state_is_renamed_too(self):
        # Rei 2: a resposta do chat passa a trazer o estado; o apelido da sessão vale nele também.
        cookie = self.login()
        answer = self.request('/api/chat', {'text': 'oi', 'photo_ids': [], 'request_key': 'saudacao-chat'}, cookie)
        self.assertEqual(answer['status'], 200)
        self.assertEqual(answer['body']['state']['owner'], APELIDO)
        self.assertEqual(self.request('/api/state', cookie=cookie)['body']['owner'], APELIDO)



class NoEmailLimitDocsTest(unittest.TestCase):
    """Decisão do dono de 28/12/2026: sem limite por e-mail na 3.10.0 (volta na #79). Nenhum documento pode dizer que a
    entrada ou a homologação bloqueiam o e-mail; docs/homologacao.md diz o que a regra `acesso` confere no lugar."""

    ROOT = Path(__file__).resolve().parents[1]
    DOCS = ('README.md', 'HOSPEDAGEM.md', 'CHANGELOG.md', 'docs/homologacao.md', 'deploy/versao-3.10.0/ROTEIRO.md',
            'deploy/versao-3.10.0/mudancas_aprovadas.json')
    OLD = re.compile(r'bloqueiam o e-mail|bloqueia o e-mail|e-mail bloqueado|falhas por e-mail|mesmo e-mail bloqueiam|'
                     r'limite do e-mail', re.IGNORECASE)

    def test_no_document_describes_an_email_limit(self):
        for name in self.DOCS:
            with self.subTest(arquivo=name):
                found = [line[:120] for line in (self.ROOT / name).read_text().splitlines() if self.OLD.search(line)]
                self.assertEqual(found, [], name)

    def test_homologation_doc_describes_the_absence(self):
        row = next(line for line in (self.ROOT / 'docs/homologacao.md').read_text().splitlines() if line.startswith('| `acesso` |'))
        for expected in ('não há limite por e-mail', 'de um ou de vários endereços', 'abaixo do global',
                         'isento do global cheio', '#79'):
            self.assertIn(expected, row)


if __name__ == '__main__':
    unittest.main()
