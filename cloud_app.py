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
from urllib.parse import quote, urlsplit
from domain import SameJobQuestion, Store
from general_goals import GeneralGoalError
from monthly_goals import MonthlyGoalError
from operations import ActionValidationError
from public_server import PublicHandler, ReadOnlyStore
from server import Handler, ROOT

SESSION_COOKIE='__Host-metas-session'
SESSION_SECONDS=12*60*60
LANDING_HTML=(ROOT/'static'/'landing.html').read_text()
LOGIN_HTML=(ROOT/'static'/'entrar.html').read_text()
CLOUD_ASSETS={'/cloud.js':'cloud.js','/cloud.css':'cloud.css'}
# Únicos arquivos de static/ que o visitante sem senha recebe, além das páginas / e /entrar (e de /health, que não é arquivo).
# Cada arquivo novo da apresentação entra aqui pelo nome; nenhum outro caminho fica público (tokens.css, app.js e
# lion-real.png, que só o painel usa, continuam bloqueados).
PUBLIC_ASSETS={'/landing.css':('landing.css','text/css; charset=utf-8'),'/landing.js':('landing.js','text/javascript; charset=utf-8'),
               '/login.js':('login.js','text/javascript; charset=utf-8'),'/lion-mark.webp':('lion-mark.webp','image/webp'),
               '/demo/inicio.webp':('demo/inicio.webp','image/webp'),'/demo/agenda.webp':('demo/agenda.webp','image/webp'),
               '/demo/registros.webp':('demo/registros.webp','image/webp')}
VISITOR_PATHS=frozenset(PUBLIC_ASSETS)|{'/health'}
LOGIN_ATTEMPTS=5
LOGIN_BLOCK_SECONDS=15*60
# Vaga de cálculo deixada por um processo que morreu no meio: depois deste prazo deixa de contar.
LOGIN_CHECK_SECONDS=60
WRONG_PASSWORD='Não foi possível entrar. Confira sua senha.'
TOO_MANY_ATTEMPTS='Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.'
TOO_MANY_AT_ONCE='Há muitas tentativas de entrada ao mesmo tempo. Aguarde alguns segundos e tente novamente.'
AUTH_BUSY='O acesso está ocupado agora. Aguarde alguns segundos e tente novamente; nada foi alterado.'

def client_address(environ):
    """Endereço que identifica quem está tentando a senha; único ponto em que o limite de tentativas obtém essa informação.

    Hoje devolve REMOTE_ADDR, o endereço da conexão recebida pelo servidor WSGI. Atrás de um proxy da hospedagem esse
    valor pode ser o do próprio proxy: nesse caso todos os visitantes dividem a mesma contagem e cinco erros de um
    visitante bloqueiam o proprietário por 15 minutos.

    Não trocar por cabeçalhos como X-Forwarded-For, X-Real-IP ou Forwarded sem antes conferir, na hospedagem em uso,
    qual cabeçalho o proxy sobrescreve com o endereço real e que ele descarta o valor enviado pelo visitante. Um
    cabeçalho que o visitante controla permitiria escapar do limite a cada tentativa ou bloquear o endereço de outra
    pessoa. Quando isso estiver conferido, a troca é feita somente aqui.
    """
    return environ.get('REMOTE_ADDR','unknown')

class CloudAgent:
    """Apenas a API configurada na hospedagem. Não procura login ou executável local."""
    available=False
    mode='cloud'
    last_success=None
    failed=False
    def status(self):
        available=bool(os.environ.get('OPENAI_API_KEY') and os.environ.get('OPENAI_MODEL'))
        # failed: a última consulta à IA falhou (o chat respondeu só com as regras); volta ao normal na próxima resposta da IA.
        failed=bool(self.failed and available)
        return {'ai_available':available,'ai_connected':bool(self.last_success) and not failed,'ai_backend':'openai' if available else 'rules',
                'ai_status':'error' if failed else 'connected' if self.last_success else 'ready' if available else 'offline'}

class CloudAuth:
    def __init__(self,folder,credentials):
        self.credentials=credentials
        if credentials.get('iterations',0)<600000:
            raise ValueError('A senha de acesso precisa ser configurada pelo instalador.')
        if len(bytes.fromhex(credentials['salt']))<16 or len(bytes.fromhex(credentials['password_hash']))!=32:
            raise ValueError('Configuração de acesso inválida.')
        self.path=Path(folder)/'access.sqlite3'
        with self.db() as db:
            db.executescript('CREATE TABLE IF NOT EXISTS sessions(digest TEXT PRIMARY KEY,expires REAL NOT NULL); CREATE TABLE IF NOT EXISTS attempts(bucket TEXT PRIMARY KEY,count INTEGER NOT NULL,expires REAL NOT NULL); CREATE TABLE IF NOT EXISTS checking(id TEXT PRIMARY KEY,bucket TEXT NOT NULL,started REAL NOT NULL);')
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
    def _attempts(self,db,bucket):
        return db.execute('SELECT count,expires FROM attempts WHERE bucket=?',(bucket,)).fetchone()
    @staticmethod
    def _blocked(attempts,moment):
        return bool(attempts and attempts[0]>=LOGIN_ATTEMPTS and attempts[1]>moment)
    def _password_matches(self,password):
        """Cálculo caro (PBKDF2). Nunca chamar com transação de escrita aberta: seguraria o banco de sessões para todos."""
        digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(self.credentials['salt']),self.credentials['iterations']).hex()
        return hmac.compare_digest(digest,self.credentials['password_hash'])
    def login(self,password,remote,now=None):
        clock=time.time if now is None else lambda:now
        if not isinstance(password,str) or not 12<=len(password)<=512:
            raise ValueError(WRONG_PASSWORD)
        bucket=hashlib.sha256((self.credentials['salt']+str(remote)).encode()).hexdigest()
        # 1. Só leitura: quem já está bloqueado é recusado sem gastar o cálculo da senha nem disputar a gravação.
        with self.db() as db:
            if self._blocked(self._attempts(db,bucket),clock()):raise ValueError(TOO_MANY_ATTEMPTS)
        # 2. Transação curta para reservar uma vaga de cálculo. Sem ela, uma rajada do mesmo endereço passava inteira
        #    pelo passo 1 e cada pedido gastava um PBKDF2, embora só cinco fossem avaliados. A reserva fica no banco
        #    porque a hospedagem atende com mais de um processo: um limite em memória valeria só dentro de cada um.
        slot=secrets.token_hex(16)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            moment=clock()
            db.execute('DELETE FROM checking WHERE started<=?',(moment-LOGIN_CHECK_SECONDS,))
            busy=db.execute('SELECT COUNT(*) FROM checking WHERE bucket=?',(bucket,)).fetchone()[0]>=LOGIN_ATTEMPTS
            if not busy:db.execute('INSERT INTO checking VALUES(?,?,?)',(slot,bucket,moment))
        if busy:raise ValueError(TOO_MANY_AT_ONCE)
        # 3. Cálculo da senha sem nenhuma transação aberta; outras tentativas e a conferência de sessão não esperam por ele.
        try:
            valid=self._password_matches(password)
        except BaseException:
            with self.db() as db:db.execute('DELETE FROM checking WHERE id=?',(slot,))
            raise
        # 4. Transação curta para devolver a vaga e registrar o resultado. O limite é lido e conferido de novo aqui
        #    dentro: tentativas simultâneas passam juntas pelo passo 1, e sem esta conferência a sexta teria a senha
        #    avaliada ou renovaria um bloqueio iniciado enquanto ela era calculada. Nada é recusado com a transação
        #    aberta, para a devolução da vaga ser gravada em qualquer resultado.
        token=None
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM checking WHERE id=?',(slot,))
            moment=clock()
            old=self._attempts(db,bucket)
            blocked=self._blocked(old,moment)
            if blocked:pass
            elif not valid:
                # A quinta falha grava o fim do bloqueio. Quem está bloqueado não chega aqui, então esse prazo não é mais alterado.
                count=old[0]+1 if old and old[1]>moment else 1
                db.execute('INSERT INTO attempts VALUES(?,?,?) ON CONFLICT(bucket) DO UPDATE SET count=excluded.count,expires=excluded.expires',(bucket,count,moment+LOGIN_BLOCK_SECONDS))
            else:
                db.execute('DELETE FROM attempts WHERE bucket=?',(bucket,))
                db.execute('DELETE FROM sessions WHERE expires<=?',(moment,))
                token=secrets.token_urlsafe(32)
                db.execute('INSERT INTO sessions VALUES(?,?)',(hashlib.sha256(token.encode()).hexdigest(),moment+SESSION_SECONDS))
        if blocked:raise ValueError(TOO_MANY_ATTEMPTS)
        if not valid:raise ValueError(WRONG_PASSWORD)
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
        if isinstance(data,bytes) and content_type.startswith('text/html') and isinstance(self,OwnerRequest):  # a landing do visitante não usa os recursos do painel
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
        # Banco de sessões ocupado ou com erro: não dá para saber se é o dono. As páginas e arquivos públicos seguem como
        # para o visitante, mas os dados (/api/*) e os envios (exceto a própria senha) respondem 503, "tente de novo":
        # um 401 mandaria o dono já logado para a tela de senha e um envio dele pareceria recusado por falta de login.
        auth_busy=False
        try:owner=self.auth.valid(token)
        except sqlite3.Error:owner,auth_busy=False,True
        request=OwnerRequest(self.server,environ) if owner else VisitorRequest(self.public_server,environ)
        try:
            if environ.get('HTTP_HOST','').lower()!=self.host:
                request.respond({'error':'Endereço não permitido.'},403)
            elif auth_busy and (path.startswith('/api/') or (method=='POST' and path!='/entrar')):
                request.respond({'error':AUTH_BUSY},503,extra={'Retry-After':'5'})
            elif not self.insecure and environ.get('wsgi.url_scheme')!='https' and environ.get('HTTP_X_FORWARDED_PROTO')!='https':
                # O caminho chega decodificado (pode trazer \r\n de um %0d%0a): vai codificado para não abrir outro cabeçalho.
                request.respond(b'',308,extra={'Location':self.origin+quote(path.encode('latin-1','replace'),safe="/-._~!$&'()*+,;=:@%")})
            elif method in ('GET','HEAD'):
                if path=='/entrar':
                    if owner:request.respond(b'',303,extra={'Location':'/'})
                    else:request.respond(LOGIN_HTML.encode(),content_type='text/html; charset=utf-8')
                elif path=='/' and not owner:
                    request.respond(LANDING_HTML.encode(),content_type='text/html; charset=utf-8')
                elif not owner and path.startswith('/api/'):
                    request.respond({'error':'Digite sua senha para acessar seus dados.'},401)
                elif not owner and path not in VISITOR_PATHS:
                    request.respond(b'',303,extra={'Location':'/entrar'})
                elif path in PUBLIC_ASSETS:
                    name,kind=PUBLIC_ASSETS[path];request.respond((ROOT/'static'/name).read_bytes(),content_type=kind)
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
                    length=environ.get('CONTENT_LENGTH') or '0'
                    length=int(length) if length.isdigit() else 0
                    limit=8192 if path=='/entrar' else 14000000
                    if not 0<length<=limit:raise ValueError('O envio excedeu o tamanho permitido.')
                    raw=environ['wsgi.input'].read(length)
                    data=json.loads(raw)
                    if not isinstance(data,dict):raise ValueError('Envio inválido.')
                    if path=='/entrar' or (path=='/' and not owner):
                        new_token=self.auth.login(data.get('password'),client_address(environ))
                        request.respond({'ok':True},extra={'Set-Cookie':self.cookie(new_token)})
                    elif not owner:request.respond({'error':'Entre no seu painel para alterar registros.'},401)
                    elif path=='/sair':
                        self.auth.logout(token);request.respond({'ok':True},extra={'Set-Cookie':self.cookie('',True)})
                    else:request.route_post(path,data)
            else:request.respond({'error':'Método não permitido.'},405)
        except (KeyError,TypeError,json.JSONDecodeError,UnicodeError):
            request.respond({'error':'Não foi possível concluir. Confira os dados e tente novamente.'},400)
        except ValueError as error:
            # As validações do domínio são escritas para quem usa o painel: o motivo precisa chegar à tela.
            message=str(error)
            # Subclasses (base64, datas, conversões) e textos sem pontuação final são erros técnicos: mensagem genérica.
            # As validações das regras (central, metas) são escritas para a tela, como as do domínio.
            shown=(type(error) is ValueError or isinstance(error,(ActionValidationError,MonthlyGoalError,GeneralGoalError,SameJobQuestion))) and message[-1:] in ('.','?','!')
            # Pergunta "É o mesmo trabalho?" (issue #58): a tela mostra e reenvia o pedido com a resposta.
            question={'question':error.question} if isinstance(error,SameJobQuestion) else {}
            request.respond({'error':message[:300] if shown else 'Não foi possível concluir. Confira os dados e tente novamente.',**question},400)
        except sqlite3.IntegrityError:
            request.respond({'error':'O registro já existe ou foi atualizado. Recarregue antes de repetir.'},409)
        except Exception:
            request.respond({'error':'Não foi possível concluir. Seus registros anteriores foram preservados.'},500)
        headers=[(k,v) for k,v in request.response_headers if k.lower()!='cache-control']
        headers.extend([('Cache-Control','no-store, private'),('X-Robots-Tag','noindex, nofollow'),('Referrer-Policy','no-referrer')])
        if self.origin.startswith('https:'):headers.append(('Strict-Transport-Security','max-age=31536000'))
        start_response(f'{request.status} {HTTPStatus(request.status).phrase}',headers)
        return [b'' if method=='HEAD' else request.wfile.getvalue()]


def create_app(folder,origin):
    return CloudApplication(folder,origin)
