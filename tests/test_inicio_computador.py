"""Início do computador (issue #30): os dados que a primeira tela resume e as páginas que o servidor entrega.

"A receber agora" (celular e computador) mostra state['due']: pagamentos com a previsão vencida que ainda não foram
confirmados; o bloco some quando a lista fica vazia. A montagem da tela é do navegador (static/display-mode.js, testada em
tests/test_display_mode.cjs e tests/browser/); aqui fica o contrato do servidor. Dados fictícios.
"""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

from cloud_app import CloudApplication, SESSION_COOKIE
from domain import Store
from acesso_ficticio import criar_usuario, corpo

ROOT = Path(__file__).parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 300000})
TODAY = '2026-12-12'


class DueNowTest(unittest.TestCase):
    """O que alimenta "A receber agora"."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.today = patch('domain.today', return_value=TODAY);self.today.start();self.addCleanup(self.today.stop)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        for kind, source, amount, date in [('pending', 'Bar Exemplo', '275,00', '2026-12-11'),
                                           ('scheduled', 'Evento Exemplo', '380,00', TODAY),
                                           ('pending', 'Projeto Exemplo', '1800,00', '2026-12-20'),
                                           ('payment', 'Empresa Exemplo', '8500,00', '2026-12-05')]:
            self.store.apply(self.store.proposal({'kind': kind, 'income_category': 'freelance', 'source': source, 'label': 'Registro fictício',
                                                  'amounts': [amount], 'date': date}))

    def due(self):
        return [(row['source'], row['amount_cents'], row['due_on']) for row in self.store.snapshot(TODAY)['due']]

    def row(self, source):
        return next(row for row in self.store.snapshot(TODAY)['ledger'] if row['source'] == source)

    def test_only_forecasts_already_reached_and_not_confirmed(self):
        # Vencido ontem e vencendo hoje entram; o futuro e o já recebido ficam de fora.
        self.assertEqual(sorted(self.due()), [('Bar Exemplo', 27500, '2026-12-11'), ('Evento Exemplo', 38000, TODAY)])

    def test_confirming_or_cancelling_takes_the_payment_out(self):
        bar = self.row('Bar Exemplo')
        self.store.command({'entity': 'ledger', 'action': 'receive', 'id': bar['id'], 'revision': bar['revision'], 'request_key': 'recebi-bar', 'date': TODAY})
        self.assertEqual(self.due(), [('Evento Exemplo', 38000, TODAY)])
        event = self.row('Evento Exemplo')
        self.store.command({'entity': 'ledger', 'action': 'cancel', 'id': event['id'], 'revision': event['revision'], 'request_key': 'cancela-evento'})
        # Lista vazia: no Início o bloco "A receber agora" some (celular e computador).
        self.assertEqual(self.due(), [])


class OwnerPageTest(unittest.TestCase):
    """A página do dono carrega o arranjo de telas e o "Sair" que pede confirmação; a apresentação pública não."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);folder = Path(self.tmp.name)
        Store(folder, copy.deepcopy(CONFIG));(folder / 'config.json').write_text(json.dumps(CONFIG))
        salt = bytes(range(16));self.password = 'senha-apenas-ficticia-123'
        auth = {'salt': salt.hex(), 'iterations': 600000, 'password_hash': hashlib.pbkdf2_hmac('sha256', self.password.encode(), salt, 600000).hex()}
        (folder / 'owner-auth.json').write_text(json.dumps(auth));criar_usuario(folder, auth);self.app = CloudApplication(folder, 'https://example.test')

    def request(self, path, method='GET', payload=None, cookie=''):
        body = json.dumps(payload).encode() if payload is not None else b'';result = {}
        env = {'PATH_INFO': path, 'REQUEST_METHOD': method, 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie,
               'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)), 'HTTP_ORIGIN': 'https://example.test',
               'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': '127.0.0.1'}

        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))
        result['body'] = b''.join(self.app(env, start));return result

    def login(self):
        r = self.request('/entrar', 'POST', corpo(self.password));self.assertEqual(r['status'], 200)
        cookie = SimpleCookie();cookie.load(r['headers']['Set-Cookie']);return SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value

    def test_owner_page_loads_the_layouts_and_the_exit_button(self):
        cookie = self.login();html = self.request('/', cookie=cookie)['body'].decode()
        # display-mode.js monta o Início do computador e do celular; cloud.js cria o "Sair" que a confirmação protege.
        for asset in ('/display-mode.css', '/display-mode.js', '/cloud.js', '/cloud.css'):
            self.assertIn(asset, html)
        self.assertNotIn('public-access', html)
        for asset, kind in (('/display-mode.js', 'javascript'), ('/display-mode.css', 'text/css')):
            r = self.request(asset, cookie=cookie)
            self.assertEqual(r['status'], 200);self.assertIn(kind, r['headers']['Content-Type'])

    def test_visitor_never_gets_the_owner_home(self):
        # Sem senha, "/" é a apresentação: nem o painel nem o script que monta o Início.
        html = self.request('/')['body'].decode()
        self.assertNotIn('/display-mode.js', html);self.assertNotIn('id="due-list"', html)
        self.assertEqual(self.request('/display-mode.js')['headers'].get('Location'), '/entrar')


if __name__ == '__main__':
    unittest.main()
