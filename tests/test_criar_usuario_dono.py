"""deploy/versao-3.10.0/criar_usuario_dono.py (issue #80, item 2 da lista de testes do desenho).

Por ``main`` com entrada injetada, sobre hospedagens fictícias no formato da 3.9.0 (PBKDF2 barato, trocado no hashlib); pelo
caminho real (linha de comando) num pseudo-terminal e com stdin redirecionado, em subprocesso, com o PBKDF2 real; e a partir
de uma pasta no formato do pacote extraído (manifest.json, payload/ e scripts/). Só dados fictícios.
"""
import contextlib
import getpass
import hashlib
import io
import json
import os
import pty
import select
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import access_users
from cloud_app import CloudAuth
import acesso_console as ac

SCRIPT = ac.PASTA / 'criar_usuario_dono.py'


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
        self.m = ac.carregar('criar_usuario_dono.py')

    def rodar(self, entrada, modulo=None, raiz=None):
        return ac.rodar(modulo or self.m, raiz or self.raiz, entrada)

    def fotografia(self):
        """Tudo o que uma recusa não pode mudar."""
        return {nome: ac.sha256_arquivo(self.data / nome) for nome in ('access.sqlite3', 'metas.sqlite3', 'config.json', 'owner-auth.json')}

    def assert_nada_mudou(self, antes, codigo, texto):
        self.assertEqual(codigo, 1, texto)
        self.assertEqual(self.fotografia(), antes, texto)
        try:
            self.assertNotIn('users', ac.tabelas(self.acesso))
        except sqlite3.DatabaseError:
            pass  # o teste do access corrompido: o sha256 igual já diz que nada mudou
        self.assertEqual(ac.backups(self.data, 'antes-usuarios-'), [], texto)
        self.assertEqual([p.name for p in ac.backups(self.data) if p.name.startswith('.')], [])


class CriarTest(Caso):
    def test_cria_o_usuario_com_backup_conferido_e_vinculos_dos_vigentes(self):
        antigas = {tabela: (ac.conteudo(self.acesso, tabela), ac.esquema(self.acesso, (tabela,))) for tabela in self.m.OLD_TABLES}
        antes = self.fotografia()
        codigo, texto = self.rodar(ac.respostas(email='  Pessoa@Exemplo.INVALID '))
        self.assertEqual(codigo, 0, texto)
        self.assertIn('Conferência de ponta a ponta: ok', texto)
        # Backup: um, 600 na pasta 700, íntegro, igual à base de antes e com o sha256 registrado.
        [backup] = ac.backups(self.data, 'antes-usuarios-')
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(backup.parent.stat().st_mode), 0o700)
        self.assertEqual(ac.linhas(backup, 'PRAGMA integrity_check'), [('ok',)])
        self.assertNotIn('users', ac.tabelas(backup))
        for tabela, (linhas, sql) in antigas.items():
            self.assertEqual(ac.conteudo(backup, tabela), linhas, tabela)
            # Tabelas da 3.9.0 com o mesmo SQL e o mesmo conteúdo depois da migração.
            self.assertEqual(ac.conteudo(self.acesso, tabela), linhas, tabela)
            self.assertEqual(ac.esquema(self.acesso, (tabela,)), sql, tabela)
        self.assertEqual((self.data / 'backups' / 'SHA256SUMS').read_text(), ac.sha256_arquivo(backup) + '  ' + backup.name + '\n')
        # Usuário 1: e-mail normalizado, nome da sugestão, nome completo vazio e a credencial de owner-auth.json byte a byte.
        credencial = json.loads((self.data / 'owner-auth.json').read_text())
        self.assertEqual(ac.linhas(self.acesso, 'SELECT id,email,full_name,preferred_name,salt,iterations,password_hash,status FROM users'),
                         [(1, ac.EMAIL, '', 'Pessoa fictícia', credencial['salt'], credencial['iterations'], credencial['password_hash'], 'ativo')])
        # Só os vigentes ganham vínculo.
        self.assertEqual(sorted(ac.linhas(self.acesso, 'SELECT session_digest,user_id FROM session_users')),
                         sorted((ac.digest(n), 1) for n in ('sessao-vigente-a', 'sessao-vigente-b')))
        self.assertEqual(sorted(ac.linhas(self.acesso, 'SELECT device_digest,user_id FROM device_users')),
                         sorted((ac.digest(n), 1) for n in ('aparelho-vigente-a', 'aparelho-vigente-b')))
        depois = self.fotografia()
        self.assertNotEqual(depois.pop('access.sqlite3'), antes.pop('access.sqlite3'))
        self.assertEqual(depois, antes)  # metas.sqlite3, config.json e owner-auth.json intactos
        # Recibo: 600, só números, caminhos e a máscara.
        [recibo] = ac.backups(self.data, 'recibo-usuarios-')
        self.assertEqual(stat.S_IMODE(recibo.stat().st_mode), 0o600)
        dados = json.loads(recibo.read_text())
        self.assertEqual((dados['conferencia_ponta_a_ponta'], dados['conferencia_estrutural'], dados['email_mascara']),
                         ('ok', 'ok', 'p***@exemplo.invalid'))
        self.assertEqual((dados['sessoes_vigentes'], dados['aparelhos_vigentes'], dados['vinculos_novos_sessoes'],
                          dados['vinculos_novos_aparelhos'], dados['usuario_criado'], dados['owner_auth_inalterado']), (2, 2, 2, 2, True, True))
        self.assertEqual(dados['backup_sha256'], ac.sha256_arquivo(backup))

    def test_o_login_novo_entra_e_a_sessao_antiga_vale_como_usuario_1(self):
        self.assertEqual(self.rodar(ac.respostas())[0], 0)
        auth = CloudAuth(self.data, json.loads((self.data / 'owner-auth.json').read_text()))
        token, _ = auth.enter(ac.EMAIL.upper(), ac.SENHA, '198.51.100.7')
        self.assertEqual(auth.session_user(token)['id'], 1)
        with self.assertRaises(ValueError):
            auth.enter(ac.OUTRO_EMAIL, ac.SENHA, '198.51.100.7')
        self.assertEqual(auth.session_user('sessao-vigente-a')['id'], 1)

    def test_o_email_completo_nao_aparece_na_saida_nem_nos_arquivos(self):
        email = 'pessoa.completa+teste@exemplo.invalid'
        erros = io.StringIO()
        with contextlib.redirect_stderr(erros), contextlib.redirect_stdout(erros):
            codigo, texto = self.rodar(ac.respostas(email=email))
        self.assertEqual(codigo, 0, texto)
        tudo = texto + erros.getvalue() + ac.textos_gravados(self.data)
        for segredo in (email, 'pessoa.completa', ac.SENHA):
            self.assertNotIn(segredo, tudo)
        self.assertIn('p***@exemplo.invalid', texto)
        credencial = json.loads((self.data / 'owner-auth.json').read_text())
        for segredo in (credencial['salt'], credencial['password_hash']):
            self.assertNotIn(segredo, tudo)

    def test_sugestao_do_config_e_nome_digitado(self):
        codigo, texto = self.rodar(ac.respostas(apelido='  Apelido fictício '))
        self.assertEqual(codigo, 0, texto)
        self.assertIn('[Enter: Pessoa fictícia]', texto)
        self.assertEqual(ac.linhas(self.acesso, 'SELECT preferred_name FROM users'), [('Apelido fictício',)])

    def test_nome_comprido_e_pedido_de_novo_e_tres_erros_param(self):
        longo = 'x' * 61
        entrada = [ac.SENHA, ac.EMAIL, ac.EMAIL, longo, 'Nome fictício', ac.EMAIL, ac.SENHA]
        self.assertEqual(self.rodar(entrada)[0], 0)
        self.assertEqual(ac.linhas(self.acesso, 'SELECT preferred_name FROM users'), [('Nome fictício',)])

    def test_sem_sugestao_o_nome_vazio_nao_passa(self):
        (self.data / 'config.json').write_text('{}')
        antes = self.fotografia()
        codigo, texto = self.rodar([ac.SENHA, ac.EMAIL, ac.EMAIL, '', ' ', longo_demais()])
        self.assert_nada_mudou(antes, codigo, texto)
        self.assertIn('Nome não informado', texto)


def longo_demais():
    return 'y' * 61


class RecusaTest(Caso):
    """Recusas antes de gravar: nada muda, nenhum backup."""

    def recusa(self, entrada, trecho):
        antes = self.fotografia()
        codigo, texto = self.rodar(entrada)
        self.assert_nada_mudou(antes, codigo, texto)
        self.assertIn(trecho, texto)
        return texto

    def test_senha_atual_errada(self):
        self.recusa(ac.respostas(senha='senha-errada-ficticia'), 'A senha não confere')

    def test_emails_diferentes(self):
        self.recusa(ac.respostas(repetido=ac.OUTRO_EMAIL), 'não são iguais')

    def test_email_malformado_ou_fora_do_ascii(self):
        for email in ('pessoa@@exemplo.invalid', 'pessôa@exemplo.invalid', 'pessoa@exêmplo.invalid', 'pessoa@exemplo.invalidK',
                      'pes soa@exemplo.invalid', 'sem-arroba', ''):
            with self.subTest(email=email):
                texto = self.recusa(ac.respostas(email=email), 'não é válido')
                if email:
                    self.assertNotIn(email, texto)

    def test_falta_arquivo_da_aplicacao(self):
        for nome in ('metas.sqlite3', 'access.sqlite3', 'owner-auth.json'):
            with self.subTest(nome=nome):
                guardado = (self.data / nome).read_bytes()
                (self.data / nome).unlink()
                codigo, texto = self.rodar(['nao-deve-ser-lido'])
                self.assertEqual(codigo, 1)
                self.assertIn('Falta em', texto)
                self.assertNotIn('Senha atual', texto)
                (self.data / nome).write_bytes(guardado)

    def test_owner_auth_invalido(self):
        (self.data / 'owner-auth.json').write_text(json.dumps({'salt': '00', 'iterations': 1000, 'password_hash': '00'}))
        self.recusa(['nao-deve-ser-lido'], 'owner-auth.json não é uma configuração de acesso válida')

    def test_access_sem_as_tabelas_da_390(self):
        with sqlite3.connect(self.acesso) as db:
            db.execute('DROP TABLE checking')
        self.recusa(['nao-deve-ser-lido'], 'não tem as tabelas da 3.9.0')

    def test_access_corrompido(self):
        dados = bytearray(self.acesso.read_bytes())
        dados[100:4096] = b'\xff' * (4096 - 100)
        self.acesso.write_bytes(bytes(dados))
        self.recusa(['nao-deve-ser-lido'], 'integrity_check')

    def test_backup_que_falha_nao_deixa_gravar(self):
        original = self.m.integro

        def copia_ruim(caminho):
            return False if Path(caminho).name.startswith('.antes-usuarios-') else original(caminho)
        with patch.object(self.m, 'integro', copia_ruim):
            texto = self.recusa(ac.respostas(), 'O backup do acesso não passou no PRAGMA integrity_check')
        self.assertFalse((self.data / 'backups' / 'SHA256SUMS').exists())
        self.assertIn('Nada foi alterado', texto)

    def test_ctrl_c_durante_o_backup_apaga_a_copia_parcial(self):
        # Ctrl+C com a cópia oculta já cheia (e-mail e hash, numa reexecução): ela sai, e "Nada foi alterado" é verdade.
        original = self.m.integro
        vistas = []

        def interrompe(caminho):
            if Path(caminho).name.startswith('.antes-usuarios-'):
                vistas.append(Path(caminho).stat().st_size)
                raise KeyboardInterrupt
            return original(caminho)
        with patch.object(self.m, 'integro', interrompe):
            texto = self.recusa(ac.respostas(), 'Interrompido. Nada foi alterado.')
        self.assertTrue(vistas and vistas[0] > 0, 'a cópia parcial existia, com dados, quando veio o Ctrl+C')
        self.assertFalse((self.data / 'backups' / 'SHA256SUMS').exists())
        self.assertEqual([p.name for p in (self.data / 'backups').iterdir()], [], texto)

    def test_backup_diferente_da_origem_nao_deixa_gravar(self):
        original = self.m.resumo
        chamadas = []

        def resumo(db):
            chamadas.append(1)
            valor = original(db)
            if len(chamadas) == 2:  # o da cópia
                valor['tabelas']['sessions'] = (0, 'diferente')
            return valor
        with patch.object(self.m, 'resumo', resumo):
            self.recusa(ac.respostas(), 'O backup do acesso não corresponde ao banco atual')

    def test_entrada_que_acaba_no_meio(self):
        self.recusa([ac.SENHA, ac.EMAIL], 'As respostas acabaram')


class TransacaoTest(Caso):
    def test_falha_no_meio_da_gravacao_desfaz_tudo_e_guarda_o_backup(self):
        original = self.m.gravar_usuario

        def grava_e_falha(db, *args):
            original(db, *args)
            raise sqlite3.OperationalError('falha simulada no meio da gravação')
        antes = ac.sha256_arquivo(self.acesso)
        with patch.object(self.m, 'gravar_usuario', grava_e_falha), self.assertRaises(sqlite3.OperationalError):
            self.rodar(ac.respostas())
        self.assertEqual(ac.sha256_arquivo(self.acesso), antes)
        self.assertNotIn('users', ac.tabelas(self.acesso))
        self.assertEqual(len(ac.backups(self.data, 'antes-usuarios-')), 1)  # o backup fica (nenhum código apaga backup)

    def test_conferencia_dentro_da_transacao_reprovada_desfaz(self):
        with patch.object(self.m, 'problemas_na_transacao', lambda *args: ['1 sessão(ões) sem vínculo']):
            codigo, texto = self.rodar(ac.respostas())
        self.assertEqual(codigo, 1)
        self.assertIn('Nada foi alterado; o backup ficou em', texto)
        self.assertNotIn('users', ac.tabelas(self.acesso))

    def test_segunda_execucao_e_idempotente_e_liga_so_o_que_surgiu(self):
        self.assertEqual(self.rodar(ac.respostas())[0], 0)
        usuario = ac.linhas(self.acesso, 'SELECT * FROM users')
        with sqlite3.connect(self.acesso) as db:  # sessão e aparelho abertos pela 3.9.0 depois do script
            db.execute('INSERT INTO sessions VALUES(?,?)', (ac.digest('sessao-nova'), ac.FUTURO))
            db.execute('INSERT INTO devices VALUES(?,?,NULL)', (ac.digest('aparelho-novo'), ac.FUTURO))
        codigo, texto = self.rodar(ac.respostas())
        self.assertEqual(codigo, 0, texto)
        self.assertIn('nada mudou em users', texto)
        self.assertEqual(ac.linhas(self.acesso, 'SELECT * FROM users'), usuario)
        self.assertEqual(len(ac.linhas(self.acesso, 'SELECT * FROM session_users')), 3)
        self.assertEqual(len(ac.linhas(self.acesso, 'SELECT * FROM device_users')), 3)
        self.assertEqual(len(ac.backups(self.data, 'antes-usuarios-')), 2)
        recibos = [json.loads(p.read_text()) for p in ac.backups(self.data, 'recibo-usuarios-')]
        self.assertEqual([(r['usuario_criado'], r['vinculos_novos_sessoes'], r['vinculos_novos_aparelhos']) for r in recibos],
                         [(True, 2, 2), (False, 1, 1)])

    def test_dados_diferentes_na_segunda_execucao_param_sem_gravar(self):
        self.assertEqual(self.rodar(ac.respostas())[0], 0)
        for entrada in (ac.respostas(email=ac.OUTRO_EMAIL), ac.respostas(apelido='Outro nome')):
            with self.subTest(entrada=entrada[3]):
                antes = ac.sha256_arquivo(self.acesso)
                codigo, texto = self.rodar(entrada)
                self.assertEqual(codigo, 1)
                self.assertIn('corrigir_email_dono.py', texto)
                self.assertEqual(ac.sha256_arquivo(self.acesso), antes)
                self.assertNotIn(ac.OUTRO_EMAIL, texto)

    def test_outro_usuario_ja_gravado_para_sem_gravar(self):
        with sqlite3.connect(self.acesso) as db:
            access_users.ensure_schema(db)
            access_users.create_user(db, ac.OUTRO_EMAIL, 'Outra pessoa', '00' * 16, 600000, '11' * 32, user_id=2)
        antes = ac.sha256_arquivo(self.acesso)
        codigo, texto = self.rodar(ac.respostas())
        self.assertEqual(codigo, 1)
        self.assertEqual(ac.sha256_arquivo(self.acesso), antes)
        self.assertNotIn(ac.OUTRO_EMAIL, texto)


class PontaAPontaTest(Caso):
    def test_email_diferente_no_fim_reprova_e_o_recibo_diz(self):
        codigo, texto = self.rodar(ac.respostas(final_email=ac.OUTRO_EMAIL))
        self.assertEqual(codigo, 1)
        self.assertIn('Conferência de ponta a ponta: REPROVADA', texto)
        self.assertIn('O usuário ficou gravado', texto)
        [recibo] = ac.backups(self.data, 'recibo-usuarios-')
        self.assertEqual(json.loads(recibo.read_text())['conferencia_ponta_a_ponta'], 'reprovada')
        self.assertEqual(len(ac.linhas(self.acesso, 'SELECT * FROM users')), 1)
        self.assertNotIn(ac.OUTRO_EMAIL, texto + ac.textos_gravados(self.data))

    def test_ctrl_c_na_ponta_a_ponta_deixa_o_recibo_pendente(self):
        def ate_a_ponta_a_ponta():
            yield from ac.respostas()[:4]
            raise KeyboardInterrupt
        codigo, texto = self.rodar(ate_a_ponta_a_ponta())
        self.assertEqual(codigo, 1, texto)
        self.assertIn('o recibo ficou pendente', texto)
        self.assertEqual(len(ac.linhas(self.acesso, 'SELECT * FROM users')), 1)  # gravado
        [recibo] = ac.backups(self.data, 'recibo-usuarios-')
        dados = json.loads(recibo.read_text())
        self.assertEqual((dados['conferencia_estrutural'], dados['conferencia_ponta_a_ponta'], dados['owner_auth_inalterado']),
                         ('pendente', 'pendente', None))
        problemas = ac.carregar('arquivos.py').owner_receipt_problems(self.data, self.raiz, ac.EMAIL)[0]
        self.assertTrue(any('pendente' in p for p in problemas), problemas)

    def test_disco_cheio_no_recibo_pendente_nao_deixa_recibo_cortado(self):
        # Disco cheio no meio da gravação do recibo pendente (escrita parcial seguida de ENOSPC): nada fica gravado no acesso,
        # nenhum recibo cortado sobra com o nome final, e rodar de novo com espaço deixa a trava do instalador sem problemas.
        import errno
        original, cortes = self.m.arquivo_novo, []

        def cheio(caminho, conteudo):
            if 'recibo-usuarios-' in Path(caminho).name and not cortes:
                cortes.append(Path(caminho).name)
                handle = os.open(str(caminho), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                os.write(handle, conteudo[:len(conteudo) // 2])
                os.close(handle)
                raise OSError(errno.ENOSPC, 'No space left on device')
            return original(caminho, conteudo)
        with patch.object(self.m, 'arquivo_novo', cheio):
            codigo, texto = self.rodar(ac.respostas())
        self.assertEqual(codigo, 1, texto)
        self.assertIn('Não consegui gravar o recibo', texto)
        self.assertTrue(cortes)
        self.assertNotIn('users', ac.tabelas(self.acesso))
        self.assertEqual([p.name for p in ac.backups(self.data) if 'recibo' in p.name], [], 'nenhum recibo, nem temporário')
        codigo, texto = self.rodar(ac.respostas())
        self.assertEqual(codigo, 0, texto)
        self.assertEqual(ac.carregar('arquivos.py').owner_receipt_problems(self.data, self.raiz, ac.EMAIL)[0], [])

    def test_interrupcao_na_gravacao_do_recibo_apaga_o_temporario(self):
        original = self.m.os.replace

        def interrompe(origem, destino):
            if 'recibo-usuarios-' in Path(destino).name:
                raise KeyboardInterrupt
            return original(origem, destino)
        with patch.object(self.m.os, 'replace', interrompe):
            codigo, texto = self.rodar(ac.respostas())
        self.assertEqual(codigo, 1, texto)
        self.assertEqual([p.name for p in ac.backups(self.data) if 'recibo' in p.name], [])
        self.assertNotIn('users', ac.tabelas(self.acesso))

    def test_senha_diferente_no_fim_reprova(self):
        codigo, texto = self.rodar(ac.respostas(final_senha='senha-errada-ficticia'))
        self.assertEqual(codigo, 1)
        self.assertIn('REPROVADA', texto)


class TravaTest(Caso):
    def test_a_trava_do_instalador_impede_rodar_junto(self):
        handle = os.open(str(self.raiz), os.O_RDONLY)
        self.addCleanup(os.close, handle)
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)  # como app_lock do instalador
        antes = self.fotografia()
        codigo, texto = self.rodar(iter(()))
        self.assert_nada_mudou(antes, codigo, texto)
        self.assertIn('Outra instalação, reversão ou script do acesso está rodando', texto)

    def test_dois_processos_ao_mesmo_tempo(self):
        """O primeiro para na pergunta da senha com a trava; o segundo é recusado; solto o primeiro, o segundo passa."""
        pronto, seguir = self.tmp / 'pronto', self.tmp / 'seguir'
        codigo = (
            'import importlib.util, io, sys, time\n'
            'from pathlib import Path\n'
            'spec = importlib.util.spec_from_file_location("c", sys.argv[1]); m = importlib.util.module_from_spec(spec)\n'
            'spec.loader.exec_module(m)\n'
            'def respostas():\n'
            '    Path(sys.argv[3]).write_text("1")\n'
            '    while not Path(sys.argv[4]).exists(): time.sleep(0.02)\n'
            '    yield "senha-errada-ficticia"\n'
            'out = io.StringIO()\n'
            'r = m.main(["--raiz", sys.argv[2]], entrada=respostas(), saida=out)\n'
            'print(out.getvalue()); sys.exit(r)\n')
        primeiro = subprocess.Popen([sys.executable, '-I', '-c', codigo, str(SCRIPT), str(self.raiz), str(pronto), str(seguir)],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: primeiro.poll() is None and primeiro.kill())
        limite = time.time() + 60
        while not pronto.exists() and time.time() < limite and primeiro.poll() is None:
            time.sleep(0.02)
        self.assertTrue(pronto.exists(), primeiro.stderr.read() if primeiro.poll() is not None else '')
        antes = self.fotografia()
        codigo2, texto = self.rodar(ac.respostas())
        self.assert_nada_mudou(antes, codigo2, texto)
        self.assertIn('está rodando agora', texto)
        seguir.write_text('1')
        saida, erros = primeiro.communicate(timeout=60)
        self.assertEqual(primeiro.returncode, 1, saida + erros)
        self.assertIn('A senha não confere', saida)
        self.assertEqual(self.rodar(ac.respostas())[0], 0)


class InjecaoETerminalTest(Caso):
    def nao_le(self):
        def respostas():
            raise AssertionError('nenhuma resposta podia ser lida')
            yield  # pragma: no cover
        return respostas()

    def test_injecao_recusada_na_raiz_da_hospedagem(self):
        for raiz in (self.m.DEFAULT_ROOT, self.m.DEFAULT_ROOT + '/', self.m.DEFAULT_ROOT + '/data/..'):
            with self.subTest(raiz=raiz):
                codigo, texto = ac.rodar(self.m, raiz, self.nao_le())
                self.assertEqual(codigo, 1)
                self.assertIn('Entrada injetada não é aceita', texto)

    def test_injecao_recusada_quando_a_raiz_resolvida_e_a_da_hospedagem(self):
        """Com DEFAULT_ROOT apontando para a hospedagem fictícia (e por um link), nada é lido nem alterado."""
        link = self.tmp / 'link-para-a-raiz'
        link.symlink_to(self.raiz)
        antes = self.fotografia()
        with patch.object(self.m, 'DEFAULT_ROOT', str(self.raiz)):
            for raiz in (self.raiz, link):
                codigo, texto = ac.rodar(self.m, raiz, self.nao_le())
                self.assert_nada_mudou(antes, codigo, texto)
                self.assertIn('Entrada injetada não é aceita', texto)
            # Pelo repositório (sem pacote), nem a linha de comando roda na raiz da hospedagem.
            with terminal(), patch.object(getpass, 'getpass', self.fail):
                codigo = self.m.main(['--raiz', str(self.raiz)], saida=io.StringIO())
            self.assertEqual(codigo, 1)
        self.assertEqual(self.fotografia(), antes)

    def test_sem_terminal_para_antes_de_pedir_dados(self):
        saida = io.StringIO()
        antes = self.fotografia()
        with terminal(False), patch.object(getpass, 'getpass', self.fail), patch('builtins.input', self.fail):
            codigo = self.m.main(['--raiz', str(self.raiz)], saida=saida)
        self.assert_nada_mudou(antes, codigo, saida.getvalue())
        self.assertIn('console interativo', saida.getvalue())

    def test_getpasswarning_vira_erro(self):
        """O getpass que não consegue desligar o eco só avisa (GetPassWarning) e lê COM eco: aqui o aviso para o script."""
        lidas = []

        def getpass_com_eco(pergunta='Password: ', stream=None):
            warnings.warn('Can not control echo on the terminal.', getpass.GetPassWarning)
            lidas.append(pergunta)
            return ac.SENHA
        saida = io.StringIO()
        antes = self.fotografia()
        filtros = list(warnings.filters)
        with terminal(), patch.object(getpass, 'getpass', getpass_com_eco):
            codigo = self.m.main(['--raiz', str(self.raiz)], saida=saida)
        self.assert_nada_mudou(antes, codigo, saida.getvalue())
        self.assertEqual(lidas, [])
        self.assertIn('não consegue esconder', saida.getvalue())
        self.assertEqual(warnings.filters, filtros)  # o filtro não vaza para quem chamou


class _Terminal(io.StringIO):
    def __init__(self, tty):
        super().__init__()
        self.tty = tty

    def isatty(self):
        return self.tty


@contextlib.contextmanager
def terminal(tty=True):
    """stdin e stdout trocados por objetos que dizem (ou não) ser um terminal."""
    with patch.object(sys, 'stdin', _Terminal(tty)), patch.object(sys, 'stdout', _Terminal(tty)):
        yield


class Pty:
    """Lê do lado mestre do pseudo-terminal guardando TUDO o que apareceu na tela."""

    def __init__(self, fd):
        self.fd, self.tela, self.cursor = fd, '', 0

    def ler(self, espera):
        prontos, _, _ = select.select([self.fd], [], [], espera)
        if not prontos:
            return None
        try:
            parte = os.read(self.fd, 4096)
        except OSError:
            parte = b''
        self.tela += parte.decode(errors='replace')
        return parte

    def esperar(self, trecho, limite=120):
        fim = time.time() + limite
        while trecho not in self.tela[self.cursor:]:
            if time.time() > fim:
                raise AssertionError('esperava %r; tela: %r' % (trecho, self.tela[-500:]))
            if self.ler(0.5) == b'':
                raise AssertionError('o processo terminou esperando %r; tela: %r' % (trecho, self.tela[-500:]))
        self.cursor = self.tela.index(trecho, self.cursor) + len(trecho)

    def ate_o_fim(self):
        while self.ler(10):
            pass


class CaminhoRealTest(unittest.TestCase):
    """Linha de comando de verdade, em subprocesso, com o PBKDF2 real."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name) / 'metas'
        self.data = ac.hospedagem(self.raiz)

    def test_pty_nada_do_que_e_digitado_no_getpass_aparece(self):
        email = 'pessoa.digitada@exemplo.invalid'
        pid, fd = pty.fork()
        if pid == 0:  # filho: o script, com o terminal como stdin, stdout e terminal de controle
            try:
                os.execv(sys.executable, [sys.executable, '-I', str(SCRIPT), '--raiz', str(self.raiz)])
            finally:
                os._exit(127)
        tela = Pty(fd)
        try:
            for pergunta, resposta in (('Senha atual', ac.SENHA), ('E-mail (', email), ('Repita o e-mail', email),
                                       ('Como quer ser chamado', ''), ('ponta a ponta: digite', None), ('E-mail (', email),
                                       ('Senha (', ac.SENHA), ('Recibo:', None)):
                tela.esperar(pergunta)
                if resposta is not None:
                    time.sleep(0.1)  # o getpass desliga o eco depois de mostrar a pergunta
                    os.write(fd, (resposta + '\n').encode())
            tela.ate_o_fim()
        finally:
            _, status = os.waitpid(pid, 0)
            os.close(fd)
        completo = tela.tela
        self.assertEqual(os.WEXITSTATUS(status), 0, completo)
        self.assertIn('Conferência de ponta a ponta: ok', completo)
        self.assertIn('p***@exemplo.invalid', completo)
        for segredo in (email, 'pessoa.digitada', ac.SENHA):
            self.assertNotIn(segredo, completo)
        self.assertNotIn(email, ac.textos_gravados(self.data))
        self.assertEqual(ac.linhas(self.data / 'access.sqlite3', 'SELECT email FROM users'), [(email,)])

    def test_stdin_redirecionado_para_antes_de_pedir_dados(self):
        antes = ac.sha256_arquivo(self.data / 'access.sqlite3')
        feito = subprocess.run([sys.executable, '-I', str(SCRIPT), '--raiz', str(self.raiz)], input=ac.SENHA + '\n',
                               capture_output=True, text=True, timeout=120)
        self.assertEqual(feito.returncode, 1, feito.stdout + feito.stderr)
        self.assertIn('console interativo', feito.stdout)
        self.assertNotIn('Senha', feito.stdout + feito.stderr)
        self.assertEqual(ac.sha256_arquivo(self.data / 'access.sqlite3'), antes)
        self.assertFalse((self.data / 'backups').exists())


class PacoteTest(Caso):
    """A partir de uma pasta no formato do pacote extraído: access_users.py do payload, conferido pelo manifest.json."""

    def test_roda_do_pacote_e_carrega_o_payload(self):
        pacote = ac.pacote_extraido(self.tmp / 'deploy-3.10.0')
        m = ac.carregar('criar_usuario_dono.py', pacote / 'scripts')
        self.assertEqual(m.origem(m.HERE), ('pacote', pacote.resolve()))
        au = m.carregar_access_users(m.HERE)
        self.assertEqual(au.__file__, str((pacote / 'payload' / 'access_users.py').resolve()))
        self.assertNotIn(au.__name__, sys.modules)
        codigo, texto = self.rodar(ac.respostas(), modulo=m)
        self.assertEqual(codigo, 0, texto)

    def test_payload_ou_script_adulterado_e_recusado(self):
        for adulterado in ('payload/access_users.py', 'scripts/criar_usuario_dono.py'):
            with self.subTest(adulterado=adulterado):
                pacote = ac.pacote_extraido(self.tmp / adulterado.replace('/', '-'), adulterar=adulterado)
                m = ac.carregar('criar_usuario_dono.py', pacote / 'scripts')
                antes = self.fotografia()
                codigo, texto = self.rodar(ac.respostas(), modulo=m)
                self.assert_nada_mudou(antes, codigo, texto)
                self.assertIn('não é o do pacote', texto)

    def test_repositorio_carrega_o_access_users_da_raiz(self):
        self.assertEqual(self.m.origem(self.m.HERE), ('repositorio', ac.REPO))
        au = self.m.carregar_access_users(self.m.HERE)
        self.assertEqual(au.__file__, str(ac.REPO / 'access_users.py'))
        self.assertIsNot(au, access_users)
        self.assertEqual(au.normalize_email(' Pessoa@Exemplo.Invalid '), ac.EMAIL)

    def test_fora_do_pacote_e_do_repositorio_recusa(self):
        solta = self.tmp / 'solta'
        solta.mkdir()
        (solta / 'criar_usuario_dono.py').write_bytes(SCRIPT.read_bytes())
        m = ac.carregar('criar_usuario_dono.py', solta)
        antes = self.fotografia()
        codigo, texto = self.rodar(ac.respostas(), modulo=m)
        self.assert_nada_mudou(antes, codigo, texto)
        self.assertIn('de dentro do pacote extraído', texto)


if __name__ == '__main__':
    unittest.main()
