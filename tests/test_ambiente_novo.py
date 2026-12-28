"""Ambiente novo com a 3.10.0 (issue #80): setup_cloud.py grava só a senha (data/owner-auth.json) e, sem o usuário 1 em
data/access.sqlite3, ninguém entra. O setup e o HOSPEDAGEM.md precisam mandar criar o usuário com o script do pacote, e
esse caminho precisa deixar o dono entrar.

Só dados fictícios (pessoa@exemplo.invalid, senha fictícia), numa pasta temporária.
"""
import contextlib
import hashlib
import io
import json
import re
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import setup_cloud
from cloud_app import CloudApplication
from domain import Store
import acesso_console as ac
import test_deploy_3100 as d3100  # só as funções do pacote (o módulo, não as classes de teste)

REPO = Path(__file__).resolve().parents[1]
SENHA = 'senha-apenas-ficticia-123'
ORIGEM = 'https://pessoaficticia.pythonanywhere.com'
ENDERECO = '203.0.113.5'


class AmbienteNovoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name) / 'metas'
        self.data = self.raiz / 'data'
        self.data.mkdir(parents=True)
        hashing = patch.object(hashlib, 'pbkdf2_hmac', ac.quick_hash)
        hashing.start()
        self.addCleanup(hashing.stop)
        config = json.loads((REPO / 'config.example.json').read_text())
        (self.data / 'config.json').write_text(json.dumps(config))
        Store(self.data, config)

    def setup(self):
        """O setup_cloud.py pela linha de comando, com a senha digitada duas vezes (getpass trocado). Devolve a saída."""
        saida = io.StringIO()
        with patch.object(setup_cloud.getpass, 'getpass', side_effect=[SENHA, SENHA]), contextlib.redirect_stdout(saida):
            setup_cloud.main(['--username', 'pessoaficticia'], root=self.raiz)
        return saida.getvalue()

    def entra(self, email):
        app = CloudApplication(self.data, ORIGEM)
        try:
            app.auth.enter(email, SENHA, ENDERECO)
            return True
        except ValueError:
            return False

    def test_o_setup_nao_diz_que_o_acesso_esta_pronto_e_manda_criar_o_usuario(self):
        texto = self.setup()
        self.assertTrue((self.data / 'owner-auth.json').is_file())
        self.assertNotIn('Acesso configurado', texto)
        self.assertIn('scripts/criar_usuario_dono.py', texto)
        self.assertIn('pacote', texto)
        self.assertIn('ninguém entra', texto)
        self.assertNotIn(SENHA, texto)

    def test_setup_novo_e_o_script_do_dono_deixam_entrar_com_email_e_senha(self):
        self.setup()
        # Primeira abertura (o Reload): cria data/access.sqlite3, ainda sem usuário. Ninguém entra.
        self.assertFalse(self.entra(ac.EMAIL))
        with closing(sqlite3.connect(self.data / 'access.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM users').fetchone(), (0,))
        # O passo que o setup e o HOSPEDAGEM.md mandam dar: o script do dono, com a senha do setup.
        codigo, texto = ac.rodar(ac.carregar('criar_usuario_dono.py'), self.raiz, ac.respostas(senha=SENHA, apelido='Pessoa'))
        self.assertEqual(codigo, 0, texto)
        self.assertIn('Conferência de ponta a ponta: ok', texto)
        self.assertTrue(self.entra(ac.EMAIL))
        self.assertFalse(self.entra(ac.OUTRO_EMAIL))

    def test_o_script_do_pacote_extraido_cria_o_usuario_no_ambiente_novo(self):
        """O caminho real da hospedagem: o script de scripts/ do pacote da 3.10.0 (o do repositório é recusado lá)."""
        pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, pasta, True)
        nome, dados, _ = d3100.build_3100(pasta / 'repo')
        extraido = pasta / 'deploy-3.10.0'
        (pasta / nome).write_bytes(dados)
        with zipfile.ZipFile(pasta / nome) as pacote:
            pacote.extractall(extraido)
        self.setup()
        self.assertFalse(self.entra(ac.EMAIL))
        modulo = ac.carregar('criar_usuario_dono.py', extraido / 'scripts')
        self.assertEqual(modulo.origem(extraido / 'scripts')[0], 'pacote')
        codigo, texto = ac.rodar(modulo, self.raiz, ac.respostas(senha=SENHA, apelido='Pessoa'))
        self.assertEqual(codigo, 0, texto)
        self.assertTrue(self.entra(ac.EMAIL))

    def test_hospedagem_md_tem_o_passo_do_usuario_do_dono(self):
        texto = (REPO / 'HOSPEDAGEM.md').read_text()
        inicial = texto.split('## Instalação inicial', 1)
        self.assertEqual(len(inicial), 2, 'falta a seção "Instalação inicial" no HOSPEDAGEM.md')
        secao = inicial[1].split('\n## ', 1)[0]
        for trecho in ('setup_cloud.py', 'Reload', 'scripts/criar_usuario_dono.py', 'Conferência de ponta a ponta: ok', '--raiz'):
            self.assertIn(trecho, secao)
        migracao = texto.split('## Migração para outra hospedagem', 1)[1].split('\n## ', 1)[0]
        self.assertIn('access.sqlite3', migracao)
        self.assertIn('criar_usuario_dono.py', migracao)
        # A mensagem do setup aponta para a seção certa.
        self.assertIsNotNone(re.search(r'HOSPEDAGEM\.md, "Instalação inicial"', setup_cloud.PROXIMO_PASSO))


if __name__ == '__main__':
    unittest.main()
