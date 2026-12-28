"""deploy/versao-3.10.0/corrigir_email_dono.py (issue #80, decisão do dono de 28/12/2026): e-mail gravado errado.

Por ``main`` com entrada injetada, sobre hospedagens fictícias em que o criar_usuario_dono.py gravou um e-mail errado; o
caminho real (linha de comando) sem terminal, em subprocesso; e a partir de uma pasta no formato do pacote extraído. Só dados
fictícios.
"""
import hashlib
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cloud_app import CloudAuth
import acesso_console as ac

ERRADO = 'pessoa.errada@exemplo.invalid'
NOVO = 'pessoa.certa@exemplo.invalid'
SCRIPT = ac.PASTA / 'corrigir_email_dono.py'
INTOCADAS = ('sessions', 'devices', 'attempts', 'checking', 'session_users', 'device_users')


def respostas(senha=ac.SENHA, email=NOVO, repetido=None, final_email=None, final_senha=None):
    """Respostas do corrigir_email_dono, na ordem dele."""
    return [senha, email, email if repetido is None else repetido, email if final_email is None else final_email,
            senha if final_senha is None else final_senha]


class Caso(unittest.TestCase):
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
        criar = ac.carregar('criar_usuario_dono.py')
        codigo, texto = ac.rodar(criar, self.raiz, ac.respostas(email=ERRADO))
        self.assertEqual(codigo, 0, texto)
        self.m = ac.carregar('corrigir_email_dono.py')

    def rodar(self, entrada, modulo=None, raiz=None):
        return ac.rodar(modulo or self.m, raiz or self.raiz, entrada)

    def intocado(self):
        return ({tabela: ac.conteudo(self.acesso, tabela) for tabela in INTOCADAS},
                ac.linhas(self.acesso, 'SELECT id,full_name,preferred_name,salt,iterations,password_hash,created,status FROM users'),
                ac.esquema(self.acesso), {n: ac.sha256_arquivo(self.data / n) for n in ('metas.sqlite3', 'config.json', 'owner-auth.json')})

    def email(self):
        return ac.linhas(self.acesso, 'SELECT email FROM users')

    def recusa(self, entrada, trecho, modulo=None):
        antes = ac.sha256_arquivo(self.acesso)
        codigo, texto = self.rodar(entrada, modulo)
        self.assertEqual(codigo, 1, texto)
        self.assertIn(trecho, texto)
        self.assertEqual(ac.sha256_arquivo(self.acesso), antes)
        self.assertEqual(ac.backups(self.data, 'antes-correcao-email-'), [])
        return texto


class CorrigirTest(Caso):
    def test_corrige_so_o_email_do_usuario_1_com_backup_e_conferencias(self):
        antes = self.intocado()
        codigo, texto = self.rodar(respostas(email='  Pessoa.Certa@EXEMPLO.invalid'))
        self.assertEqual(codigo, 0, texto)
        self.assertIn('E-mail do usuário 1 corrigido.', texto)
        self.assertIn('Conferência de ponta a ponta: ok', texto)
        self.assertEqual(self.email(), [(NOVO,)])
        self.assertEqual(self.intocado(), antes)
        [backup] = ac.backups(self.data, 'antes-correcao-email-')
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertEqual(ac.linhas(backup, 'SELECT email FROM users'), [(ERRADO,)])
        self.assertIn(ac.sha256_arquivo(backup) + '  ' + backup.name + '\n', (self.data / 'backups' / 'SHA256SUMS').read_text())
        [recibo] = ac.backups(self.data, 'recibo-correcao-email-')
        self.assertEqual(stat.S_IMODE(recibo.stat().st_mode), 0o600)
        dados = json.loads(recibo.read_text())
        self.assertEqual((dados['email_alterado'], dados['email_mascara'], dados['conferencia_ponta_a_ponta'],
                          dados['conferencia_estrutural'], dados['owner_auth_inalterado']),
                         (True, 'p***@exemplo.invalid', 'ok', 'ok', True))
        # Nenhum e-mail completo (o errado e o certo) na saída nem nos arquivos de texto.
        tudo = texto + ac.textos_gravados(self.data)
        for segredo in (ERRADO, NOVO, 'pessoa.errada', 'pessoa.certa', ac.SENHA):
            self.assertNotIn(segredo, tudo)

    def test_o_login_entra_com_o_email_novo_e_a_sessao_continua(self):
        auth = CloudAuth(self.data, json.loads((self.data / 'owner-auth.json').read_text()))
        token, _ = auth.enter(ERRADO, ac.SENHA, '198.51.100.7')
        self.assertEqual(self.rodar(respostas())[0], 0)
        self.assertEqual(auth.session_user(token)['id'], 1)  # a sessão aberta continua
        self.assertEqual(auth.session_user(auth.enter(NOVO, ac.SENHA, '198.51.100.8')[0])['id'], 1)
        with self.assertRaises(ValueError):
            auth.enter(ERRADO, ac.SENHA, '198.51.100.9')

    def test_o_mesmo_email_nao_muda_nada_e_confere(self):
        antes = self.intocado()
        codigo, texto = self.rodar(respostas(email=ERRADO))
        self.assertEqual(codigo, 0, texto)
        self.assertIn('já era esse: nada mudou', texto)
        self.assertEqual(self.email(), [(ERRADO,)])
        self.assertEqual(self.intocado(), antes)

    def test_ponta_a_ponta_reprovada_fica_no_recibo(self):
        codigo, texto = self.rodar(respostas(final_email=ERRADO))
        self.assertEqual(codigo, 1)
        self.assertIn('REPROVADA', texto)
        self.assertEqual(self.email(), [(NOVO,)])
        [recibo] = ac.backups(self.data, 'recibo-correcao-email-')
        self.assertEqual(json.loads(recibo.read_text())['conferencia_ponta_a_ponta'], 'reprovada')

    def test_falha_no_meio_desfaz(self):
        original = self.m.fotografia
        chamadas = []

        def muda_na_segunda(db):
            chamadas.append(1)
            if len(chamadas) == 2:
                db.execute("UPDATE sessions SET expires=expires+1")  # o que a correção nunca pode fazer
            return original(db)
        antes = self.intocado()
        with patch.object(self.m, 'fotografia', muda_na_segunda):
            codigo, texto = self.rodar(respostas())
        self.assertEqual(codigo, 1)
        self.assertIn('outra coisa além do e-mail mudou', texto)
        self.assertEqual(self.email(), [(ERRADO,)])
        self.assertEqual(self.intocado(), antes)
        self.assertEqual(len(ac.backups(self.data, 'antes-correcao-email-')), 1)  # o backup fica


class RecusaTest(Caso):
    def test_senha_errada(self):
        self.recusa(respostas(senha='senha-errada-ficticia'), 'A senha não confere')

    def test_emails_diferentes(self):
        self.recusa(respostas(repetido=ERRADO), 'não são iguais')

    def test_email_invalido(self):
        for email in ('pessôa@exemplo.invalid', 'pessoa@@exemplo.invalid', 'pessoa@exemplo.invalidK'):
            with self.subTest(email=email):
                self.recusa(respostas(email=email), 'não é válido')

    def test_ctrl_c_durante_o_backup_apaga_a_copia_parcial(self):
        # A cópia oculta já tem o e-mail e o hash do usuário 1: com Ctrl+C no meio do backup, ela sai.
        original = self.m.base.integro
        vistas = []

        def interrompe(caminho):
            if Path(caminho).name.startswith('.antes-correcao-email-'):
                vistas.append(Path(caminho).stat().st_size)
                raise KeyboardInterrupt
            return original(caminho)
        with patch.object(self.m.base, 'integro', interrompe):
            texto = self.recusa(respostas(), 'Interrompido. Nada foi alterado.')
        self.assertTrue(vistas and vistas[0] > 0)
        self.assertEqual([p.name for p in ac.backups(self.data) if p.name.startswith('.')], [], texto)
        self.assertEqual(self.email(), [(ERRADO,)])

    def test_sem_usuario_1(self):
        outra = self.tmp / 'outra'
        ac.hospedagem(outra, compute=ac.quick_hash)
        antes = ac.sha256_arquivo(outra / 'data' / 'access.sqlite3')
        codigo, texto = ac.rodar(self.m, outra, iter(()))
        self.assertEqual(codigo, 1)
        self.assertIn('criar_usuario_dono.py', texto)
        self.assertEqual(ac.sha256_arquivo(outra / 'data' / 'access.sqlite3'), antes)

    def test_usuario_com_senha_diferente_da_de_owner_auth(self):
        with sqlite3.connect(self.acesso) as db:
            db.execute("UPDATE users SET password_hash=? WHERE id=1", ('22' * 32,))
        self.recusa(iter(()), 'não é a de owner-auth.json')

    def test_trava_ocupada(self):
        import fcntl
        handle = os.open(str(self.raiz), os.O_RDONLY)
        self.addCleanup(os.close, handle)
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.recusa(iter(()), 'está rodando agora')

    def test_injecao_recusada_na_raiz_da_hospedagem(self):
        with patch.object(self.m.base, 'DEFAULT_ROOT', str(self.raiz)):
            self.recusa(iter(()), 'Entrada injetada não é aceita')

    def test_sem_terminal_pela_linha_de_comando(self):
        antes = ac.sha256_arquivo(self.acesso)
        feito = subprocess.run([sys.executable, '-I', str(SCRIPT), '--raiz', str(self.raiz)], input=ac.SENHA + '\n',
                               capture_output=True, text=True, timeout=120)
        self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
        self.assertIn('console interativo', feito.stdout)
        self.assertEqual(ac.sha256_arquivo(self.acesso), antes)


def ate_a_ponta_a_ponta(email=NOVO):
    """Respostas até o e-mail novo repetido; na pergunta seguinte (a conferência de ponta a ponta, depois do COMMIT), Ctrl+C."""
    yield ac.SENHA
    yield email
    yield email
    raise KeyboardInterrupt


class TravaDoInstaladorTest(Caso):
    """O recibo que o instalador (deploy/versao-3.10.0/arquivos.py, owner_receipt_problems) aceita. ERRADO e NOVO têm a mesma
    máscara (p***@exemplo.invalid): só a impressão do e-mail e o recibo pendente os separam."""

    def setUp(self):
        super().setUp()
        self.arquivos = ac.carregar('arquivos.py')

    def trava(self):
        return self.arquivos.owner_receipt_problems(self.data, self.raiz, self.email()[0][0])[0]

    def test_ctrl_c_entre_o_commit_e_a_ponta_a_ponta_deixa_o_recibo_pendente(self):
        self.assertEqual(self.trava(), [])  # controle: o recibo do criar_usuario_dono, com o e-mail gravado hoje
        self.assertEqual(self.arquivos.mask(ERRADO), self.arquivos.mask(NOVO))
        codigo, texto = self.rodar(ate_a_ponta_a_ponta())
        self.assertEqual(codigo, 1, texto)
        self.assertIn('O e-mail ficou corrigido; a conferência de ponta a ponta não foi feita, o recibo ficou pendente', texto)
        self.assertEqual(self.email(), [(NOVO,)])  # o COMMIT aconteceu
        recibos = ac.backups(self.data, 'recibo-correcao-email-')
        self.assertEqual(len(recibos), 1)
        dados = json.loads(recibos[0].read_text())
        self.assertEqual((dados['conferencia_estrutural'], dados['conferencia_ponta_a_ponta']), ('pendente', 'pendente'))
        problemas = self.trava()
        self.assertTrue(any('pendente' in p for p in problemas), problemas)
        # Rodar de novo com o mesmo e-mail confere e libera.
        codigo, texto = self.rodar(respostas())
        self.assertEqual(codigo, 0, texto)
        self.assertEqual(self.trava(), [])

    def test_email_trocado_com_a_mesma_mascara_e_recusado_pela_impressao(self):
        with sqlite3.connect(self.acesso) as db:
            db.execute('UPDATE users SET email=? WHERE id=1', (NOVO,))
        problemas = self.trava()
        self.assertIn('a impressão do e-mail do recibo mais recente não é a do e-mail do usuário 1 gravado', problemas)

    def test_recibo_sem_impressao_e_recusado_com_mensagem_clara(self):
        [recibo] = ac.backups(self.data, 'recibo-usuarios-')
        dados = json.loads(recibo.read_text())
        dados.pop('email_impressao')
        recibo.write_text(json.dumps(dados))
        problemas = self.trava()
        self.assertTrue(any('não tem a impressão do e-mail' in p and 'rode o script de novo' in p for p in problemas), problemas)

    def test_disco_cheio_no_recibo_pendente_nao_trava_o_instalador(self):
        import errno
        original, cortes = self.m.base.arquivo_novo, []

        def cheio(caminho, conteudo):
            if 'recibo-correcao-email-' in Path(caminho).name and not cortes:
                cortes.append(1)
                handle = os.open(str(caminho), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                os.write(handle, conteudo[:len(conteudo) // 2])
                os.close(handle)
                raise OSError(errno.ENOSPC, 'No space left on device')
            return original(caminho, conteudo)
        with patch.object(self.m.base, 'arquivo_novo', cheio):
            codigo, texto = self.rodar(respostas())
        self.assertEqual(codigo, 1, texto)
        self.assertEqual(self.email(), [(ERRADO,)])
        self.assertEqual(ac.backups(self.data, 'recibo-correcao-email-'), [])
        self.assertEqual([p.name for p in ac.backups(self.data) if p.name.startswith('.')], [])
        self.assertEqual(self.trava(), [])  # o recibo do criar continua valendo para o e-mail gravado
        self.assertEqual(self.rodar(respostas())[0], 0)
        self.assertEqual(self.trava(), [])

    def test_impressao_e_o_hmac_com_o_sal_e_nao_revela_o_email(self):
        self.assertEqual(self.rodar(respostas())[0], 0)
        [recibo] = ac.backups(self.data, 'recibo-correcao-email-')
        dados = json.loads(recibo.read_text())
        sal = bytes.fromhex(json.loads((self.data / 'owner-auth.json').read_text())['salt'])
        import hmac
        self.assertEqual(dados['email_impressao'], hmac.new(sal, NOVO.encode(), hashlib.sha256).hexdigest())
        self.assertEqual(dados['email_impressao'], self.arquivos.email_fingerprint(sal.hex(), NOVO))
        self.assertEqual((dados['conferencia_estrutural'], dados['conferencia_ponta_a_ponta']), ('ok', 'ok'))
        self.assertEqual([p.name for p in ac.backups(self.data) if p.name.startswith('.')], [])  # sem temporário do recibo
        self.assertNotIn('pessoa.certa', ac.textos_gravados(self.data))


class PacoteTest(Caso):
    def test_roda_do_pacote(self):
        pacote = ac.pacote_extraido(self.tmp / 'deploy-3.10.0')
        m = ac.carregar('corrigir_email_dono.py', pacote / 'scripts')
        self.assertEqual(Path(m.base.__file__), (pacote / 'scripts' / 'criar_usuario_dono.py').resolve())
        codigo, texto = self.rodar(respostas(), modulo=m)
        self.assertEqual(codigo, 0, texto)
        self.assertEqual(self.email(), [(NOVO,)])

    def test_script_irmao_adulterado_nem_carrega(self):
        for adulterado in ('scripts/criar_usuario_dono.py', 'scripts/corrigir_email_dono.py'):
            with self.subTest(adulterado=adulterado):
                pacote = ac.pacote_extraido(self.tmp / adulterado.replace('/', '-'), adulterar=adulterado)
                with self.assertRaises(SystemExit) as parada:
                    ac.carregar('corrigir_email_dono.py', pacote / 'scripts')
                self.assertIn('não é o do pacote', str(parada.exception))

    def test_payload_adulterado_e_recusado(self):
        pacote = ac.pacote_extraido(self.tmp / 'payload', adulterar='payload/access_users.py')
        self.recusa(respostas(), 'payload/access_users.py não é o do pacote', ac.carregar('corrigir_email_dono.py', pacote / 'scripts'))


if __name__ == '__main__':
    unittest.main()
