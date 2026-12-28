"""Reversão da 3.10.0 e deploy/versao-3.10.0/restaurar_acesso.py (issue #80, item 3 da lista de testes do desenho).

Reversão: com o código da 3.9.0 publicada (o commit de deploy/versao-3.9.0/publicacao.json, por git archive numa pasta
temporária, rodado em subprocesso) sobre o access migrado pelo criar_usuario_dono.py e usado pela 3.10.0: a senha entra pelo
/entrar sem erro, a sessão aberta pela 3.10.0 continua, e de volta ao código novo a sessão e o aparelho criados pela 3.9.0
valem como usuário 1.

restaurar_acesso.py: recusa com a 3.10.0 na pasta, guarda o access atual, e uma sessão encerrada e um aparelho esquecido
depois do backup continuam inválidos depois de restaurar; um bloqueio vigente em attempts continua. Só dados fictícios.
"""
import hashlib
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import access_users
from cloud_app import DEVICE_COOKIE, GLOBAL_BUCKET, LOGIN_GLOBAL_ATTEMPTS, SESSION_COOKIE, CloudAuth
import acesso_console as ac
import acesso_ficticio

SCRIPT = ac.PASTA / 'restaurar_acesso.py'
CONFIG = json.loads((ac.REPO / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[])
ORIGIN = 'https://example.test'

# Código da 3.9.0: abre a aplicação como no Reload e faz os pedidos de ``sys.argv[3]`` (JSON), devolvendo status e cookies.
COMO_390 = r'''
import io, json, sys
from http.cookies import SimpleCookie
code, folder, pedidos = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
sys.path.insert(0, code)
import cloud_app
if pedidos == "criar":
    from domain import Store
    Store(__import__("pathlib").Path(folder), json.loads(sys.argv[4]))
    print("{}"); sys.exit(0)
app = cloud_app.CloudApplication(folder, "https://example.test")
saida = []
for metodo, caminho, cookie, corpo in pedidos:
    dados = json.dumps(corpo).encode() if corpo is not None else b""
    resposta = {}
    environ = {"PATH_INFO": caminho, "REQUEST_METHOD": metodo, "HTTP_HOST": "example.test", "wsgi.url_scheme": "https",
               "wsgi.input": io.BytesIO(dados), "CONTENT_LENGTH": str(len(dados)), "CONTENT_TYPE": "application/json",
               "HTTP_ORIGIN": "https://example.test", "HTTP_X_META_REQUEST": "1", "REMOTE_ADDR": "198.51.100.30",
               "HTTP_COOKIE": cookie}
    corpo_resposta = b"".join(app(environ, lambda status, headers: resposta.update(status=int(status.split()[0]), headers=headers)))
    biscoitos = {}
    for nome, valor in resposta["headers"]:
        if nome.lower() == "set-cookie":
            c = SimpleCookie(); c.load(valor); biscoitos.update({k: m.value for k, m in c.items()})
    saida.append({"status": resposta["status"], "cookies": biscoitos, "corpo": corpo_resposta[:300].decode(errors="replace")})
print(json.dumps(saida))
'''


class Codigo390:
    """O código da 3.9.0 publicada numa pasta temporária (uma vez por classe)."""

    @classmethod
    def preparar(cls, caso):
        tmp = tempfile.TemporaryDirectory()
        caso.addClassCleanup(tmp.cleanup)
        cls.pasta = ac.codigo_publicado(Path(tmp.name) / 'codigo-390')
        cls.cloud_app_390 = (cls.pasta / 'cloud_app.py').read_bytes()
        # server.py da 3.9.0 lê config.json da pasta do código ao ser importado (como no desenvolvimento local).
        (cls.pasta / 'config.json').write_bytes((ac.REPO / 'config.example.json').read_bytes())
        assert not (cls.pasta / 'access_users.py').exists()

    @classmethod
    def rodar(cls, data, pedidos, *extra):
        feito = subprocess.run([sys.executable, '-I', '-c', COMO_390, str(cls.pasta), str(data), json.dumps(pedidos), *extra],
                               capture_output=True, text=True, timeout=300)
        if feito.returncode:
            raise AssertionError('código da 3.9.0 falhou: ' + feito.stderr[-2000:])
        return json.loads(feito.stdout)


class ReversaoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Codigo390.preparar(cls)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / 'data'
        self.data.mkdir()
        Codigo390.rodar(self.data, 'criar', json.dumps(CONFIG))  # base criada pela 3.9.0
        (self.data / 'config.json').write_text(json.dumps(CONFIG))
        self.credencial = acesso_ficticio.criar_acesso(self.data)  # PBKDF2 real: o código da 3.9.0 roda sem troca

    def test_volta_a_390_entra_com_a_senha_e_a_sessao_da_3100_continua(self):
        auth = CloudAuth(self.data, self.credencial)
        token, aparelho = auth.enter(ac.EMAIL, ac.SENHA, '198.51.100.7')
        cookie_3100 = '%s=%s; %s=%s' % (SESSION_COOKIE, token, DEVICE_COOKIE, aparelho)
        resultado = Codigo390.rodar(self.data, [
            ['GET', '/api/state', cookie_3100, None],                    # a sessão da 3.10.0 continua na 3.9.0
            ['POST', '/entrar', '', {'password': ac.SENHA}],             # a 3.9.0 entra com {password}, sem 500
            ['POST', '/entrar', '', {'password': 'senha-errada-ficticia'}]])
        self.assertEqual(resultado[0]['status'], 200, resultado[0])
        self.assertEqual(resultado[1]['status'], 200, resultado[1])
        self.assertNotIn('columns', json.dumps(resultado))
        sessao_390, aparelho_390 = resultado[1]['cookies'][SESSION_COOKIE], resultado[1]['cookies'][DEVICE_COOKIE]
        self.assertTrue(sessao_390 and aparelho_390)
        self.assertEqual(resultado[2]['status'], 400)
        # Esquema das tabelas antigas intacto: a 3.9.0 gravou com INSERT posicional.
        caminho = self.data / 'access.sqlite3'
        with sqlite3.connect(caminho) as db:
            digest_s = hashlib.sha256(sessao_390.encode()).hexdigest()
            digest_a = hashlib.sha256(aparelho_390.encode()).hexdigest()
            self.assertIsNone(db.execute('SELECT 1 FROM session_users WHERE session_digest=?', (digest_s,)).fetchone())
            self.assertIsNone(db.execute('SELECT 1 FROM device_users WHERE device_digest=?', (digest_a,)).fetchone())
        # De volta ao código novo: a sessão e o aparelho criados pela 3.9.0 valem como usuário 1 (e ganham vínculo).
        novo = CloudAuth(self.data, self.credencial)
        self.assertEqual(novo.session_user(sessao_390)['id'], 1)
        self.assertEqual(novo.session_user(token)['id'], 1)
        with sqlite3.connect(caminho) as db:
            self.assertEqual(access_users.linked_user(db, 'devices', digest_a, time.time()), 1)
            self.assertEqual(db.execute('SELECT user_id FROM session_users WHERE session_digest=?', (digest_s,)).fetchone(), (1,))
        # O aparelho da 3.9.0 é conhecido do usuário 1: entra mesmo com o limite global cheio.
        with sqlite3.connect(caminho) as db:
            db.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?)', (GLOBAL_BUCKET, LOGIN_GLOBAL_ATTEMPTS, time.time() + 900))
        novo.enter(ac.EMAIL, ac.SENHA, '203.0.113.5', aparelho_390)


class RestaurarCaso(unittest.TestCase):
    """Hospedagem fictícia com a 3.9.0 na pasta (código da 3.9.0 publicada), o usuário 1 criado pelo script e uso depois do
    backup antes-usuarios: sessão encerrada, aparelho esquecido, sessão nova, prazo renovado e um bloqueio vigente."""

    @classmethod
    def setUpClass(cls):
        Codigo390.preparar(cls)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.raiz = self.tmp / 'metas'
        hashing = patch.object(hashlib, 'pbkdf2_hmac', ac.quick_hash)
        hashing.start()
        self.addCleanup(hashing.stop)
        self.data = ac.hospedagem(self.raiz, compute=ac.quick_hash)
        self.acesso = self.data / 'access.sqlite3'
        (self.raiz / 'cloud_app.py').write_bytes(Codigo390.cloud_app_390)  # a 3.9.0 no ar (depois de reverter.py e Reload)
        self.assertEqual(ac.rodar(ac.carregar('criar_usuario_dono.py'), self.raiz, ac.respostas())[0], 0)
        [self.backup] = ac.backups(self.data, 'antes-usuarios-')
        with sqlite3.connect(self.acesso) as db:
            # Depois do backup: "Sair" na sessão a, "Sair e esquecer" no aparelho a, sessão nova, prazo renovado e bloqueio.
            db.execute('DELETE FROM sessions WHERE digest=?', (ac.digest('sessao-vigente-a'),))
            db.execute('DELETE FROM session_users WHERE session_digest=?', (ac.digest('sessao-vigente-a'),))
            db.execute('DELETE FROM devices WHERE digest=?', (ac.digest('aparelho-vigente-a'),))
            db.execute('DELETE FROM device_users WHERE device_digest=?', (ac.digest('aparelho-vigente-a'),))
            db.execute('INSERT INTO sessions VALUES(?,?)', (ac.digest('sessao-depois'), ac.FUTURO))
            db.execute('INSERT INTO session_users VALUES(?,1)', (ac.digest('sessao-depois'),))
            db.execute('UPDATE sessions SET expires=? WHERE digest=?', (ac.FUTURO + 99, ac.digest('sessao-vigente-b')))
            db.execute("INSERT INTO attempts VALUES('bloqueio-vigente',5,?)", (ac.FUTURO,))
        self.m = ac.carregar('restaurar_acesso.py')

    def rodar(self, entrada=('RESTAURAR',), backup=None, modulo=None):
        return ac.rodar(modulo or self.m, self.raiz, iter(entrada), str(backup or self.backup))

    def recusa(self, trecho, **kwargs):
        antes = ac.sha256_arquivo(self.acesso)
        codigo, texto = self.rodar(**kwargs)
        self.assertEqual(codigo, 1, texto)
        self.assertIn(trecho, texto)
        self.assertEqual(ac.sha256_arquivo(self.acesso), antes)
        self.assertEqual(ac.backups(self.data, 'antes-restauracao-acesso-'), [])
        return texto


class RestaurarTest(RestaurarCaso):
    def test_restaura_guarda_o_atual_e_mantem_so_a_intersecao(self):
        atual = {t: ac.conteudo(self.acesso, t) for t in ac.tabelas(self.acesso)}
        codigo, texto = self.rodar()
        self.assertEqual(codigo, 0, texto)
        self.assertIn('Restaurado e conferido', texto)
        # O access de antes ficou guardado, íntegro, igual ao de antes e com o sha256 registrado.
        [guarda] = ac.backups(self.data, 'antes-restauracao-acesso-')
        self.assertEqual(stat.S_IMODE(guarda.stat().st_mode), 0o600)
        self.assertEqual({t: ac.conteudo(guarda, t) for t in ac.tabelas(guarda)}, atual)
        self.assertIn(ac.sha256_arquivo(guarda) + '  ' + guarda.name + '\n', (self.data / 'backups' / 'SHA256SUMS').read_text())
        self.assertTrue(self.backup.exists())  # nenhum backup apagado
        # Esquema do backup: as tabelas da 3.10.0 saem.
        self.assertEqual(ac.esquema(self.acesso), ac.esquema(self.backup))
        self.assertNotIn('users', ac.tabelas(self.acesso))
        # Sessões e aparelhos: só os que existem nos dois, com os prazos do atual. A encerrada, a esquecida e a criada depois
        # do backup não voltam nem ficam.
        self.assertEqual(sorted(ac.conteudo(self.acesso, 'sessions')),
                         sorted([(ac.digest('sessao-vigente-b'), ac.FUTURO + 99), (ac.digest('sessao-vencida'), ac.PASSADO)]))
        self.assertEqual(sorted(r[0] for r in ac.conteudo(self.acesso, 'devices')),
                         sorted(ac.digest(n) for n in ('aparelho-vigente-b', 'aparelho-vencido')))
        # Tentativas e conferências do atual, inclusive o bloqueio vigente.
        self.assertEqual(ac.conteudo(self.acesso, 'attempts'), atual['attempts'])
        self.assertIn(('bloqueio-vigente', 5, ac.FUTURO), ac.conteudo(self.acesso, 'attempts'))
        self.assertEqual(ac.conteudo(self.acesso, 'checking'), atual['checking'])
        self.assertEqual(ac.linhas(self.acesso, 'PRAGMA integrity_check'), [('ok',)])
        [recibo] = ac.backups(self.data, 'recibo-restauracao-acesso-')
        dados = json.loads(recibo.read_text())
        self.assertEqual(stat.S_IMODE(recibo.stat().st_mode), 0o600)
        self.assertEqual((dados['tabelas_removidas'], dados['sessoes'], dados['aparelhos'], dados['conferencia']),
                         (['device_users', 'session_users', 'users'], {'atual': 3, 'mantidas': 2, 'removidas': 1},
                          {'atual': 2, 'mantidas': 2, 'removidas': 0}, 'ok'))
        self.assertNotIn(ac.EMAIL, texto + ac.textos_gravados(self.data))

    def test_a_390_continua_entrando_depois_de_restaurar(self):
        self.assertEqual(self.rodar()[0], 0)
        auth390 = 'import sys; sys.path.insert(0, sys.argv[1]); import cloud_app, json; a = cloud_app.CloudAuth(sys.argv[2], json.loads(open(sys.argv[3]).read())); print(a.valid(sys.argv[4]))'
        # A sessão é de um digest fictício: confere só que a 3.9.0 abre o banco restaurado e responde.
        feito = subprocess.run([sys.executable, '-I', '-c', auth390, str(Codigo390.pasta), str(self.data), str(self.data / 'owner-auth.json'), 'x'],
                               capture_output=True, text=True, timeout=120)
        self.assertEqual((feito.returncode, feito.stdout.strip()), (0, 'False'), feito.stderr)

    def test_backup_de_depois_da_3100_traz_users_e_so_os_vinculos_que_ficam(self):
        corrigir = ac.carregar('corrigir_email_dono.py')
        novo = 'pessoa.nova@exemplo.invalid'
        self.assertEqual(ac.rodar(corrigir, self.raiz, [ac.SENHA, novo, novo, novo, ac.SENHA])[0], 0)
        [depois] = ac.backups(self.data, 'antes-correcao-email-')  # tem users com o e-mail de antes da correção
        with sqlite3.connect(self.acesso) as db:
            db.execute('DELETE FROM sessions WHERE digest=?', (ac.digest('sessao-depois'),))  # "Sair" depois deste backup
        codigo, texto = self.rodar(backup=depois)
        self.assertEqual(codigo, 0, texto)
        self.assertEqual(ac.linhas(self.acesso, 'SELECT email FROM users'), [(ac.EMAIL,)])
        self.assertEqual(sorted(r[0] for r in ac.conteudo(self.acesso, 'session_users')), [ac.digest('sessao-vigente-b')])
        self.assertEqual(ac.esquema(self.acesso), ac.esquema(depois))


class RecusaTest(RestaurarCaso):
    def test_recusa_com_a_3100_na_pasta(self):
        for caso in ('access_users', 'cloud_app'):
            with self.subTest(caso=caso):
                if caso == 'access_users':
                    (self.raiz / 'access_users.py').write_bytes((ac.REPO / 'access_users.py').read_bytes())
                else:
                    (self.raiz / 'access_users.py').unlink()
                    (self.raiz / 'cloud_app.py').write_bytes((ac.REPO / 'cloud_app.py').read_bytes())
                texto = self.recusa('ainda está na pasta da aplicação', entrada=())
                self.assertIn('reverter.py', texto)

    def test_sem_confirmacao_nada_muda(self):
        self.recusa('Restauração não confirmada', entrada=('restaurar',))

    def test_sha256_do_backup_que_nao_confere(self):
        somas = self.data / 'backups' / 'SHA256SUMS'
        somas.write_text(somas.read_text().replace(ac.sha256_arquivo(self.backup), '0' * 64))
        self.recusa('O sha256 do backup não confere', entrada=())

    def test_backup_sem_registro(self):
        solto = self.tmp / 'solto.sqlite3'
        solto.write_bytes(self.backup.read_bytes())
        self.recusa('não está registrado', entrada=(), backup=solto)

    def test_o_proprio_access_nao_e_backup(self):
        self.recusa('não um backup', entrada=(), backup=self.acesso)

    def test_backup_corrompido(self):
        dados = bytearray(self.backup.read_bytes())
        dados[100:4096] = b'\xff' * (4096 - 100)
        self.backup.write_bytes(bytes(dados))
        somas = self.data / 'backups' / 'SHA256SUMS'
        somas.write_text(somas.read_text() + ac.sha256_arquivo(self.backup) + '  ' + self.backup.name + '\n')
        self.recusa('integrity_check', entrada=())

    def test_trava_ocupada(self):
        import fcntl
        handle = os.open(str(self.raiz), os.O_RDONLY)
        self.addCleanup(os.close, handle)
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.recusa('está rodando agora', entrada=())

    def test_injecao_recusada_na_raiz_da_hospedagem(self):
        with patch.object(self.m.base, 'DEFAULT_ROOT', str(self.raiz)):
            self.recusa('Entrada injetada não é aceita', entrada=())

    def test_falha_no_meio_desfaz_tudo(self):
        original = self.m.restaurar

        def restaura_e_falha(db, feito):
            original(db, feito)
            raise sqlite3.OperationalError('falha simulada no meio da restauração')
        antes = ac.sha256_arquivo(self.acesso)
        with patch.object(self.m, 'restaurar', restaura_e_falha), self.assertRaises(sqlite3.OperationalError):
            self.rodar()
        self.assertEqual(ac.sha256_arquivo(self.acesso), antes)
        self.assertIn('users', ac.tabelas(self.acesso))
        self.assertEqual(len(ac.backups(self.data, 'antes-restauracao-acesso-')), 1)  # a guarda fica

    def test_sem_terminal_pela_linha_de_comando(self):
        antes = ac.sha256_arquivo(self.acesso)
        feito = subprocess.run([sys.executable, '-I', str(SCRIPT), str(self.backup), '--raiz', str(self.raiz)], input='RESTAURAR\n',
                               capture_output=True, text=True, timeout=120)
        self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
        self.assertIn('console interativo', feito.stdout)
        self.assertEqual(ac.sha256_arquivo(self.acesso), antes)

    def test_do_pacote_usa_o_sha256_do_manifesto(self):
        pacote = ac.pacote_extraido(self.tmp / 'deploy-3.10.0')
        m = ac.carregar('restaurar_acesso.py', pacote / 'scripts')
        self.assertEqual(m.base.sha256_cloud_app_anterior((pacote / 'scripts').resolve()),
                         hashlib.sha256(Codigo390.cloud_app_390).hexdigest())
        codigo, texto = self.rodar(modulo=m)
        self.assertEqual(codigo, 0, texto)


if __name__ == '__main__':
    unittest.main()
