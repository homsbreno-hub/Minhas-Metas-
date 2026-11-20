"""WSGI de hospedagem: consulta pública e editor autenticado, sem ponte local do Codex."""
from __future__ import annotations
import hashlib
import hmac
import io
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from email.message import Message
from http import HTTPStatus
from http.cookies import SimpleCookie
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from domain import Store
from public_server import PublicHandler, ReadOnlyStore
from server import Handler, ROOT

SESSION_COOKIE='__Host-metas-session'
SESSION_SECONDS=12*60*60
LOGIN_HTML='''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>Entrar · Minhas metas</title><link rel="icon" href="/lion-real.png"><link rel="stylesheet" href="/tokens.css"><link rel="stylesheet" href="/style.css"><link rel="stylesheet" href="/cloud.css"><script src="/login.js" defer></script></head><body class="login-page"><main class="login-card"><img src="/lion-real.png" width="64" height="64" alt="Leão real"><p class="eyebrow">SEU PRÓXIMO PASSO</p><h1>Seu painel, Breno.</h1><p>Entre para registrar trabalhos e confirmar recebimentos. As outras pessoas continuam acompanhando pela consulta pública.</p><form id="owner-login"><label class="field">Sua senha<input type="password" id="owner-password" autocomplete="current-password" required minlength="12" maxlength="512"></label><button class="button primary full" type="submit">Entrar no meu painel</button><p id="login-error" role="alert" hidden></p></form><a href="/" class="button quiet">Voltar à consulta pública</a></main></body></html>'''
CLOUD_ASSETS={'/cloud.js':'cloud.js','/cloud.css':'cloud.css','/login.js':'login.js'}

class CloudAgent:
    """Apenas a API configurada na hospedagem. Não procura login ou executável local."""
    available=False
    mode='cloud'
    last_success=None
    failed=False
    def status(self):
        available=bool(os.environ.get('OPENAI_API_KEY') and os.environ.get('OPENAI_MODEL'))
        return {'ai_available':available,'ai_connected':bool(self.last_success),'ai_backend':'openai' if available else 'rules',
                'ai_status':'connected' if self.last_success else 'ready' if available else 'offline'}

class CloudAuth:
    def __init__(self,folder,credentials):
        self.credentials=credentials
        if credentials.get('iterations',0)<600000:
            raise ValueError('A senha de acesso precisa ser configurada pelo instalador.')
        if len(bytes.fromhex(credentials['salt']))<16 or len(bytes.fromhex(credentials['password_hash']))!=32:
            raise ValueError('Configuração de acesso inválida.')
        self.path=Path(folder)/'access.sqlite3'
        with self.db() as db:
            db.executescript('CREATE TABLE IF NOT EXISTS sessions(digest TEXT PRIMARY KEY,expires REAL NOT NULL); CREATE TABLE IF NOT EXISTS attempts(bucket TEXT PRIMARY KEY,count INTEGER NOT NULL,expires REAL NOT NULL);')
        self.path.chmod(0o600)
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    def login(self,password,remote,now=None):
        now=time.time() if now is None else now
        if not isinstance(password,str) or not 12<=len(password)<=512:
            raise ValueError('Não foi possível entrar. Confira sua senha.')
        bucket=hashlib.sha256((self.credentials['salt']+str(remote)).encode()).hexdigest()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT count,expires FROM attempts WHERE bucket=?',(bucket,)).fetchone()
            if old and old[0]>=5 and old[1]>now:
                raise ValueError('Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.')
            valid=hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(self.credentials['salt']),self.credentials['iterations']).hex(),self.credentials['password_hash'])
            if not valid:
                count=old[0]+1 if old and old[1]>now else 1
                db.execute('INSERT INTO attempts VALUES(?,?,?) ON CONFLICT(bucket) DO UPDATE SET count=excluded.count,expires=excluded.expires',(bucket,count,now+900))
            else:
                db.execute('DELETE FROM attempts WHERE bucket=?',(bucket,))
                db.execute('DELETE FROM sessions WHERE expires<=?',(now,))
                token=secrets.token_urlsafe(32)
                db.execute('INSERT INTO sessions VALUES(?,?)',(hashlib.sha256(token.encode()).hexdigest(),now+SESSION_SECONDS))
        if not valid:raise ValueError('Não foi possível entrar. Confira sua senha.')
        return token
    def valid(self,token,now=None):
        if not token or not isinstance(token,str) or len(token)>128:return False
        now=time.time() if now is None else now
        with self.db() as db:
            return db.execute('SELECT 1 FROM sessions WHERE digest=? AND expires>?',(hashlib.sha256(token.encode()).hexdigest(),now)).fetchone() is not None
    def logout(self,token):
        if token:
            with self.db() as db:db.execute('DELETE FROM sessions WHERE digest=?',(hashlib.sha256(token.encode()).hexdigest(),))

class WSGIResponse:
    def __init__(self,server,environ):
        self.server=server;self.path=environ.get('PATH_INFO','/');self.wfile=io.BytesIO();self.status=200;self.response_headers=[]
        self.headers=Message()
        for key,value in environ.items():
            if key.startswith('HTTP_'):self.headers[key[5:].replace('_','-')]=value
        for key,name in [('CONTENT_TYPE','Content-Type'),('CONTENT_LENGTH','Content-Length')]:
            if key in environ:self.headers[name]=environ[key]
    def send_response(self,status,*args):self.status=status
    def send_header(self,key,value):self.response_headers.append((str(key),str(value)))
    def end_headers(self):pass
    def allowed(self):return True  # Host, HTTPS and authentication are checked before dispatch.
    def respond(self,data,status=200,content_type='application/json; charset=utf-8',extra=None):
        if isinstance(data,bytes) and content_type.startswith('text/html'):
            data=data.replace(b'</head>',b'<link rel="stylesheet" href="/cloud.css"><script src="/cloud.js" defer></script></head>')
        if isinstance(data,dict) and self.path=='/api/state' and isinstance(self,OwnerRequest):
            data={**data,'access':'owner_cloud'}
        elif isinstance(data,dict) and self.path=='/api/state' and data.get('access')=='public_readonly':
            data={**data,'login_available':True}
        extra={'X-Robots-Tag':'noindex, nofollow, noarchive',**(extra or {})}
        return Handler.respond(self,data,status,content_type,extra)

class OwnerRequest(WSGIResponse,Handler):pass
class VisitorRequest(WSGIResponse,PublicHandler):pass

class CloudApplication:
    def __init__(self,folder,origin,auth_file=None,allow_insecure_local=False):
        self.folder=Path(folder).resolve()
        parsed=urlsplit(origin)
        if parsed.path not in ('','/') or parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise ValueError('Informe somente a origem HTTPS da plataforma.')
        local=allow_insecure_local and parsed.hostname in ('127.0.0.1','localhost')
        if parsed.scheme!='https' and not local:raise ValueError('A hospedagem exige HTTPS.')
        if not parsed.netloc:raise ValueError('Endereço da plataforma inválido.')
        self.origin=origin.rstrip('/');self.host=parsed.netloc.lower();self.insecure=local
        if not (self.folder/'metas.sqlite3').is_file():raise ValueError('Importe a base existente antes de ativar a hospedagem. Nenhuma importação automática foi feita.')
        config=json.loads((self.folder/'config.json').read_text())
        credentials=json.loads(Path(auth_file or self.folder/'owner-auth.json').read_text())
        self.auth=CloudAuth(self.folder,credentials)
        self.server=SimpleNamespace(store=Store(self.folder,config),agent=CloudAgent(),chat_lock=threading.Lock())
        self.public_server=SimpleNamespace(store=ReadOnlyStore(self.folder,config))
    def cookie(self,token,clear=False):
        return f'{SESSION_COOKIE}={token}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age={0 if clear else SESSION_SECONDS}'
    def __call__(self,environ,start_response):
        path=environ.get('PATH_INFO','/');method=environ.get('REQUEST_METHOD','GET').upper()
        try:
            cookies=SimpleCookie();cookies.load(environ.get('HTTP_COOKIE',''));token=cookies[SESSION_COOKIE].value if SESSION_COOKIE in cookies else ''
        except Exception:token=''
        owner=self.auth.valid(token)
        request=OwnerRequest(self.server,environ) if owner else VisitorRequest(self.public_server,environ)
        try:
            if environ.get('HTTP_HOST','').lower()!=self.host:
                request.respond({'error':'Endereço não permitido.'},403)
            elif not self.insecure and environ.get('wsgi.url_scheme')!='https' and environ.get('HTTP_X_FORWARDED_PROTO')!='https':
                request.respond(b'',308,extra={'Location':self.origin+path})
            elif method in ('GET','HEAD'):
                if path=='/entrar':request.respond(LOGIN_HTML.encode(),content_type='text/html; charset=utf-8')
                elif path in CLOUD_ASSETS:
                    name=CLOUD_ASSETS[path];request.respond((ROOT/'static'/name).read_bytes(),content_type='text/css; charset=utf-8' if name.endswith('.css') else 'text/javascript; charset=utf-8')
                elif path=='/health':request.respond({'status':'ok','mode':'cloud','owner_authenticated':owner})
                else:request.do_GET()
            elif method=='POST':
                if path!='/entrar' and not owner:
                    request.respond({'error':'Entre no seu painel para alterar registros.'},401)
                elif environ.get('HTTP_ORIGIN')!=self.origin or environ.get('HTTP_X_META_REQUEST')!='1' or not environ.get('CONTENT_TYPE','').startswith('application/json'):
                    request.respond({'error':'Origem ou formato do envio não permitido.'},403)
                else:
                    length=int(environ.get('CONTENT_LENGTH') or 0)
                    limit=8192 if path=='/entrar' else 14000000
                    if not 0<length<=limit:raise ValueError('O envio excedeu o tamanho permitido.')
                    raw=environ['wsgi.input'].read(length)
                    data=json.loads(raw)
                    if not isinstance(data,dict):raise ValueError('Envio inválido.')
                    if path=='/entrar':
                        new_token=self.auth.login(data.get('password'),environ.get('REMOTE_ADDR','unknown'))
                        request.respond({'ok':True},extra={'Set-Cookie':self.cookie(new_token)})
                    elif not owner:request.respond({'error':'Entre no seu painel para alterar registros.'},401)
                    elif path=='/sair':
                        self.auth.logout(token);request.respond({'ok':True},extra={'Set-Cookie':self.cookie('',True)})
                    else:request.route_post(path,data)
            else:request.respond({'error':'Método não permitido.'},405)
        except (ValueError,KeyError,TypeError,json.JSONDecodeError):
            request.respond({'error':'Não foi possível concluir. Confira os dados e tente novamente.'},400)
        except sqlite3.IntegrityError:
            request.respond({'error':'O registro já existe ou foi atualizado. Recarregue antes de repetir.'},409)
        except Exception:
            request.respond({'error':'Não foi possível concluir. Seus registros anteriores foram preservados.'},500)
        headers=request.response_headers
        if self.origin.startswith('https:'):headers.append(('Strict-Transport-Security','max-age=31536000'))
        start_response(f'{request.status} {HTTPStatus(request.status).phrase}',headers)
        return [b'' if method=='HEAD' else request.wfile.getvalue()]


def create_app(folder,origin):
    return CloudApplication(folder,origin)
