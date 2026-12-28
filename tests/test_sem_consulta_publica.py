"""Limpeza da #16, item C18 (decisão do dono de 27/12/2026): a consulta pública (public_server.py, public.js e public.css) saiu.

Quem não entrou continua como antes: "/" é a apresentação, os dados (/api/*) respondem 401, os envios respondem 401, e os
arquivos do painel (inclusive os da antiga consulta) vão para /entrar. A segunda barreira, VisitorRequest, recusa tudo sem
abrir o banco. Dados e senha fictícios.
"""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import cloud_app
from cloud_app import CloudApplication, VisitorRequest
from domain import Store
from acesso_ficticio import criar_usuario

ROOT = Path(__file__).parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[])


def environ(path, method='GET', body=b''):
    return {'PATH_INFO': path, 'REQUEST_METHOD': method, 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https', 'HTTP_COOKIE': '',
            'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)), 'HTTP_ORIGIN': 'https://example.test',
            'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': '127.0.0.1'}


class VisitorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);folder = Path(self.tmp.name)
        Store(folder, copy.deepcopy(CONFIG));(folder / 'config.json').write_text(json.dumps(CONFIG))
        salt = bytes(range(16))
        auth = {'salt': salt.hex(), 'iterations': 600000, 'password_hash': hashlib.pbkdf2_hmac('sha256', b'senha-apenas-ficticia', salt, 600000).hex()}
        (folder / 'owner-auth.json').write_text(json.dumps(auth));criar_usuario(folder, auth, senha='senha-apenas-ficticia');self.app = CloudApplication(folder, 'https://example.test')

    def request(self, path, method='GET', payload=None):
        body = json.dumps(payload).encode() if payload is not None else b'';result = {}

        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))
        result['body'] = b''.join(self.app(environ(path, method, body), start));return result

    def test_the_public_consult_is_gone(self):
        for name in ('public_server.py', 'static/public.js', 'static/public.css'):
            self.assertFalse((ROOT / name).exists(), name)
        self.assertFalse(hasattr(cloud_app, 'ReadOnlyStore'))
        self.assertIsNone(self.app.visitor_server.store, 'o visitante não tem acesso ao banco')

    def test_without_login_the_data_answer_401(self):
        for path in ('/api/state', '/api/history', '/api/earnings', '/api/acesso/endereco'):
            with self.subTest(path=path):
                answer = self.request(path)
                self.assertEqual(answer['status'], 401)
                self.assertEqual(json.loads(answer['body']), {'error': 'Entre com seu e-mail e sua senha para acessar seus dados.'})
        for path in ('/api/apply', '/api/chat', '/api/action'):
            with self.subTest(path=path):
                self.assertEqual(self.request(path, 'POST', {})['status'], 401)

    def test_without_login_the_home_is_the_presentation_and_the_panel_goes_to_the_password(self):
        home = self.request('/')
        self.assertEqual(home['status'], 200)
        html = home['body'].decode()
        self.assertNotIn('public-access', html);self.assertNotIn('/public.js', html);self.assertNotIn('/app.js', html)
        for path in ('/index.html', '/app.js', '/public.js', '/public.css', '/style.css'):
            with self.subTest(path=path):
                answer = self.request(path)
                self.assertEqual((answer['status'], answer['headers'].get('Location')), (303, '/entrar'))
        self.assertEqual(self.request('/entrar')['status'], 200)

    def test_the_second_barrier_refuses_everything(self):
        # Se um caminho escapar do despacho, VisitorRequest não serve nada do painel nem grava: 401 nos dados e nos envios,
        # /entrar no resto. Chamado direto, sem o despacho de CloudApplication.
        for path, method, expected in (('/api/state', 'GET', 401), ('/', 'GET', 303), ('/index.html', 'GET', 303),
                                       ('/api/apply', 'POST', 401), ('/api/apply', 'DELETE', 401)):
            with self.subTest(path=path, method=method):
                request = VisitorRequest(self.app.visitor_server, environ(path, method))
                getattr(request, 'do_' + method)()
                self.assertEqual(request.status, expected)
                if expected == 303:
                    self.assertIn(('Location', '/entrar'), request.response_headers)
        request = VisitorRequest(self.app.visitor_server, environ('/api/apply', 'POST'))
        request.route_post('/api/apply', {'kind': 'payment'})
        self.assertEqual(request.status, 401)


if __name__ == '__main__':
    unittest.main()
