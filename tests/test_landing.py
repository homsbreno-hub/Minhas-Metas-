"""Apresentação pública (/) e página de entrada (/entrar): o que o visitante sem senha recebe e o que continua fechado."""
import copy
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from http.cookies import SimpleCookie
from pathlib import Path

from cloud_app import CloudApplication, PUBLIC_ASSETS, SESSION_COOKIE
from domain import Store
from acesso_ficticio import criar_usuario, corpo

ROOT = Path(__file__).parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[])
# rei.webp: retrato pequeno do Rei na apresentação (#94); o lion-real.png do painel continua fechado para o visitante.
NEW_ASSETS = {'/landing.js': 'text/javascript', '/lion-mark.webp': 'image/webp', '/rei.webp': 'image/webp', '/demo/inicio.webp': 'image/webp',
              '/demo/agenda.webp': 'image/webp', '/demo/registros.webp': 'image/webp'}
DEMO = ROOT / 'scripts' / 'landing_demo'
# Valores reais do proprietário: fora do Git, no mesmo arquivo que scripts/landing_demo/capture.cjs lê.
PRIVATE_TERMS = Path(os.environ.get('LANDING_PRIVATE_TERMS') or DEMO / 'termos-privados.txt')


def plain(text):
    text = ''.join(c for c in unicodedata.normalize('NFD', text.lower()) if not unicodedata.combining(c))
    return ' '.join(text.split())


def read_terms(file):
    return tuple(plain(line) for line in file.read_text().splitlines() if line.strip() and not line.strip().startswith('#'))


# Mesma trava de scripts/landing_demo/capture.cjs: nomes reais do proprietário e de empresas reais do código.
FORBIDDEN = read_terms(DEMO / 'termos-proibidos.txt')
PUBLIC_PAGES = ('landing.html', 'entrar.html')
# Assinatura aprovada pelo dono para a apresentação (#94): a única forma em que "Homs" pode aparecer na página pública.
# Na página, as duas partes ficam em marcações próprias (<span>designed by</span> <strong>Homs AI</strong>).
SIGNATURE = re.compile(r'designed by(?:\s*<[^>]+>)*\s*homs ai')


def public_text(html):
    return SIGNATURE.sub('', plain(html))


class LandingTest(unittest.TestCase):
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

    def test_visitor_gets_new_landing_files(self):
        for path, kind in NEW_ASSETS.items():
            with self.subTest(path=path):
                r = self.request(path)
                self.assertEqual(r['status'], 200)
                self.assertTrue(r['headers']['Content-Type'].startswith(kind))
                self.assertEqual(r['body'], (ROOT / 'static' / path.lstrip('/')).read_bytes())
                self.assertIn('noindex', r['headers']['X-Robots-Tag'])

    def test_demo_images_are_light(self):
        total = sum((ROOT / 'static' / name).stat().st_size for name, _ in PUBLIC_ASSETS.values() if name.startswith('demo/'))
        self.assertLess(total, 400 * 1024)
        for name, _ in PUBLIC_ASSETS.values():
            if name.endswith('.webp'):
                with self.subTest(name=name):self.assertEqual((ROOT / 'static' / name).read_bytes()[8:12], b'WEBP')

    def test_visitor_still_blocked_elsewhere(self):
        for path in ['/tokens.css', '/style.css', '/app.js', '/index.html', '/entrar.html', '/landing.html', '/demo/', '/demo/outra.webp',
                     '/demo/../tokens.css', '/static/landing.js', '/data/metas.sqlite3', '/lion-real.png', '/lion-real.png/', '/rei.webp/', '/rei.png', '/static/rei.webp', '/config.json']:
            with self.subTest(path=path):
                r = self.request(path)
                self.assertEqual(r['status'], 303)
                self.assertEqual(r['headers']['Location'], '/entrar')
        for path in ['/api/state', '/api/export']:
            with self.subTest(path=path):self.assertEqual(self.request(path)['status'], 401)
        for path in ['/landing.js', '/demo/inicio.webp', '/', '/api/propose']:
            with self.subTest(post=path):self.assertEqual(self.request(path, 'POST', {'kind': 'payment'})['status'], 401)

    def test_landing_content(self):
        r = self.request('/');html = r['body'].decode()
        self.assertEqual(r['status'], 200)
        self.assertIn('noindex', r['headers']['X-Robots-Tag']);self.assertIn('<meta name="robots" content="noindex,nofollow">', html)
        self.assertIn("default-src 'self'", r['headers']['Content-Security-Policy'])
        self.assertEqual(len(re.findall(r'<button[^>]*data-subscribe', html)), 2)
        self.assertIn('Assinar o plano mensal', html);self.assertIn('Em breve', html)
        self.assertIn('href="/entrar"', html);self.assertIn('id="demonstracao"', html)
        self.assertIn('role="status"', html);self.assertIn('aria-live="polite"', html)
        self.assertNotIn('type="password"', html);self.assertNotIn('<form', html)
        self.assertNotIn(' style=', html);self.assertIsNone(re.search(r'<script(?![^>]*\bsrc=)', html), 'sem script inline')
        for path in NEW_ASSETS:
            if path != '/lion-mark.webp':self.assertIn(path, html)
        self.assertNotIn('/lion-real.png', html, 'a apresentação usa o rei.webp pequeno e público')
        self.assertEqual(len(SIGNATURE.findall(plain(html))), 2, 'assinatura no cabeçalho e no rodapé')
        for term in FORBIDDEN:
            with self.subTest(term=term):self.assertNotIn(term, public_text(html))
        self.assertIn('A assinatura ainda não está aberta. Em breve.', (ROOT / 'static' / 'landing.js').read_text())

    def test_private_terms_absent(self):
        if not PRIVATE_TERMS.exists():
            self.skipTest(f'{PRIVATE_TERMS} não existe: valores reais do proprietário não conferidos nesta cópia')
        terms = read_terms(PRIVATE_TERMS);self.assertTrue(terms)
        for page in PUBLIC_PAGES:
            text = plain((ROOT / 'static' / page).read_text())
            for term in terms:
                with self.subTest(page=page):self.assertNotIn(term, text)

    def test_day_opening_quote_matches_assistant(self):
        """O balão da abertura do dia repete, palavra por palavra, o que chat_rules.day_opening gera para a base da demonstração."""
        code = ('import json,sys;sys.path.insert(0,sys.argv[1]);sys.path.insert(0,sys.argv[2]);import demo_state,tempfile,chat_rules\n'
                'with tempfile.TemporaryDirectory() as folder:state=demo_state.build(folder)\n'
                'print(json.dumps(chat_rules.day_opening(state,9)["reply"]))')
        run = subprocess.run([sys.executable, '-c', code, str(ROOT), str(DEMO)], capture_output=True, text=True, cwd=ROOT, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        expected = json.loads(run.stdout).split('\n')
        bubble = re.search(r'<p class="[^"]*chat-bubble-reply[^"]*" data-day-opening>(.*?)</p>', (ROOT / 'static' / 'landing.html').read_text())
        self.assertIsNotNone(bubble)
        # Os valores ficam em <span class="money"> (R$ junto do número); a frase, sem as marcações, é a do assistente.
        self.assertEqual([re.sub(r'<[^>]+>', '', part) for part in bubble.group(1).split('<br>')], expected)

    def test_entrar_shows_password_form_and_login_works(self):
        page = self.request('/entrar')
        self.assertEqual(page['status'], 200)
        html = page['body'].decode()
        self.assertIn('id="owner-login"', html);self.assertIn('type="password"', html);self.assertIn('/login.js', html)
        self.assertIn('href="/"', html)
        for term in FORBIDDEN:
            with self.subTest(term=term):self.assertNotIn(term, plain(html))
        r = self.request('/entrar', 'POST', corpo(self.password));self.assertEqual(r['status'], 200)
        cookie = SimpleCookie();cookie.load(r['headers']['Set-Cookie']);header = SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value
        self.assertEqual(self.request('/entrar', cookie=header)['headers']['Location'], '/')
        panel = self.request('/', cookie=header)['body'].decode()
        self.assertIn('/cloud.js', panel);self.assertNotIn('data-subscribe', panel)
        self.assertEqual(self.request('/demo/inicio.webp', cookie=header)['status'], 200)
        # O painel do proprietário continua usando o leão original, fechado só para o visitante.
        self.assertEqual(self.request('/lion-real.png', cookie=header)['status'], 200)


if __name__ == '__main__':
    unittest.main()
