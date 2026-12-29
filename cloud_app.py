"""WSGI de hospedagem: consulta pública e editor autenticado, sem ponte local do Codex."""
from __future__ import annotations
import hashlib
import hmac
import io
import ipaddress
import json
import os
import secrets
import sqlite3
import sys
import threading
import time
import access_users
from contextlib import contextmanager
from datetime import datetime, timezone
from email.message import Message
from http import HTTPStatus
from http.cookies import SimpleCookie
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, urlsplit
from domain import EntryChanged, SameJobQuestion, Store
from general_goals import GeneralGoalError
from monthly_goals import MonthlyGoalError
from operations import ActionValidationError
from server import Handler, ROOT

SESSION_COOKIE='__Host-metas-session'
SESSION_SECONDS=12*60*60
LANDING_HTML=(ROOT/'static'/'landing.html').read_text()
LOGIN_HTML=(ROOT/'static'/'entrar.html').read_text()
CLOUD_ASSETS={'/cloud.js':'cloud.js','/cloud.css':'cloud.css'}
# Únicos arquivos de static/ que o visitante sem senha recebe, além das páginas / e /entrar (e de /health, que não é arquivo).
# Cada arquivo novo da apresentação entra aqui pelo nome; nenhum outro caminho fica público (tokens.css, app.js e
# lion-real.png, que só o painel usa, continuam bloqueados). rei.webp é o retrato pequeno do Rei para a apresentação (#94).
PUBLIC_ASSETS={'/landing.css':('landing.css','text/css; charset=utf-8'),'/landing.js':('landing.js','text/javascript; charset=utf-8'),
               '/login.js':('login.js','text/javascript; charset=utf-8'),'/lion-mark.webp':('lion-mark.webp','image/webp'),
               '/rei.webp':('rei.webp','image/webp'),
               '/demo/inicio.webp':('demo/inicio.webp','image/webp'),'/demo/agenda.webp':('demo/agenda.webp','image/webp'),
               '/demo/registros.webp':('demo/registros.webp','image/webp')}
VISITOR_PATHS=frozenset(PUBLIC_ASSETS)|{'/health'}
LOGIN_ATTEMPTS=5
LOGIN_BLOCK_SECONDS=15*60
# Vaga de cálculo deixada por um processo que morreu no meio: depois deste prazo deixa de contar.
LOGIN_CHECK_SECONDS=60
# Limites somados de todos os endereços, para quem entra sem aparelho conhecido. Protegem contra quem troca de endereço
# (ou forja o cabeçalho do proxy) a cada tentativa: 50 senhas erradas numa janela fixa de 15 minutos aberta na primeira
# falha, ou 10 cálculos de senha ao mesmo tempo. O aparelho em que o dono já entrou não depende deles (ver CloudAuth.enter).
LOGIN_GLOBAL_ATTEMPTS=50
LOGIN_GLOBAL_CHECKS=10
GLOBAL_BUCKET='todos-os-enderecos'  # os demais são sha256 em hexadecimal: não há colisão
DEVICE_COOKIE='__Host-metas-device'
DEVICE_SECONDS=400*24*60*60  # o máximo que os navegadores aceitam para um cookie
# Mesma mensagem para e-mail inexistente, senha errada, usuário bloqueado e formato inválido (issue #80).
WRONG_LOGIN='E-mail ou senha não conferem.'
WRONG_PASSWORD=WRONG_LOGIN
SIGNED_OUT='Entre com seu e-mail e sua senha para acessar seus dados.'
TOO_MANY_ATTEMPTS='Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.'
TOO_MANY_AT_ONCE='Há muitas tentativas de entrada ao mesmo tempo. Aguarde alguns segundos e tente novamente.'
AUTH_BUSY='O acesso está ocupado agora. Aguarde alguns segundos e tente novamente; nada foi alterado.'

# Redes de dentro da hospedagem: de onde vem o balanceador (REMOTE_ADDR) e os saltos internos de X-Forwarded-For.
INTERNAL_NETWORKS=tuple(ipaddress.ip_network(net) for net in (
    '10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','127.0.0.0/8','169.254.0.0/16','::1/128','fc00::/7','fe80::/10'))
# Contagem única das tentativas que chegaram pelo proxy sem um endereço de visitante confiável (cabeçalho ausente,
# malformado ou contraditório). Quem forja o cabeçalho cai sempre aqui: não escapa do limite e não atinge o dono.
UNTRUSTED_FORWARD='encaminhado-sem-endereco-confiavel'

def _ip(value):
    """Um único endereço IP bem formado, ou None. Recusa listas, espaços no meio, porta, zona IPv6 e texto longo."""
    if not isinstance(value,str):return None
    value=value.strip()
    if value.startswith('[') and value.endswith(']'):value=value[1:-1]
    if not value or len(value)>45 or '%' in value or any(char.isspace() or char==',' for char in value):return None
    try:address=ipaddress.ip_address(value)
    except ValueError:return None
    if address.version==6 and address.ipv4_mapped:address=address.ipv4_mapped
    return address

def _internal(address):
    return any(address in network for network in INTERNAL_NETWORKS)

def _bucket_key(address):
    """IPv6 conta pela rede /56: uma conexão doméstica comum recebe uma /56 inteira (256 redes /64). Contar por endereço
    ou por /64 deixaria a mesma pessoa abrir contagens novas e gastar sozinha o limite global."""
    if address.version==6 and not address.is_loopback:return str(ipaddress.ip_network((address,56),strict=False))
    return str(address)

def _forwarded_client(header):
    """Endereço do visitante em X-Forwarded-For: o salto mais à direita que não é da hospedagem.

    O balanceador acrescenta ao fim da lista o endereço de onde recebeu a conexão; o que vem antes foi escrito pelo
    visitante ou por proxies dele e não é confiável. Os saltos internos do fim são pulados. Um salto malformado nesse
    trecho invalida o cabeçalho inteiro (seguir para a esquerda entregaria a escolha ao visitante). Só o fim da lista é
    examinado (no máximo 32 saltos, cada um com o limite de tamanho de _ip): o começo, que o visitante escreve, pode
    ter qualquer tamanho sem mudar o resultado.
    """
    if not isinstance(header,str):return None
    found=None
    for entry in reversed(header.rsplit(',',32)):
        address=_ip(entry)
        if address is None:return None
        found=address
        if not _internal(address):break
    return found

def client_address(environ,trust_proxy=False):
    """Endereço que identifica quem está tentando a senha; único ponto em que o limite de tentativas obtém essa informação.

    Sem proxy confiável (servidor local, ``trust_proxy`` desligado ou conexão vinda de um endereço público), vale
    REMOTE_ADDR, o endereço da conexão, como sempre foi.

    No PythonAnywhere, REMOTE_ADDR é o endereço interno do balanceador, igual para todos os visitantes. A documentação
    da hospedagem diz que o balanceador põe o endereço de onde recebeu a requisição em X-Real-IP e que, de
    X-Forwarded-For, só o último item é garantido. Por isso, só quando a conexão vem de uma rede interna
    (INTERNAL_NETWORKS) e ``trust_proxy`` está ligado:
    - X-Real-IP precisa ser um único endereço bem formado;
    - se X-Forwarded-For também veio, o salto mais à direita fora da hospedagem precisa ser o mesmo endereço;
    - sem X-Real-IP, vale esse salto de X-Forwarded-For.
    Cabeçalho ausente, malformado (lista, espaços, porta) ou os dois discordando: a tentativa vai para uma contagem
    única (UNTRUSTED_FORWARD). Assim, se algum dia o visitante conseguir escrever esses cabeçalhos, trocá-los a cada
    tentativa não abre contagens novas sem fim, e o limite global e o aparelho conhecido (CloudAuth.enter) completam a
    proteção. IPv6 conta pela rede /56.
    """
    remote=environ.get('REMOTE_ADDR','unknown')
    connection=_ip(remote)
    if connection is None:return remote
    if not (trust_proxy and _internal(connection)):return _bucket_key(connection)
    real_header,forwarded_header=environ.get('HTTP_X_REAL_IP'),environ.get('HTTP_X_FORWARDED_FOR')
    real=_ip(real_header) if real_header is not None else None
    forwarded=_forwarded_client(forwarded_header) if forwarded_header is not None else None
    if real is not None and (forwarded_header is None or (forwarded is not None and _bucket_key(forwarded)==_bucket_key(real))):
        return _bucket_key(real)
    if real_header is None and forwarded is not None:return _bucket_key(forwarded)
    return UNTRUSTED_FORWARD

def address_report(environ,trust_proxy):
    """Para o dono conferir, na hospedagem, de onde vem o endereço usado no limite de senha. Só o próprio endereço dele."""
    connection=_ip(environ.get('REMOTE_ADDR'))
    real_header,forwarded_header=environ.get('HTTP_X_REAL_IP'),environ.get('HTTP_X_FORWARDED_FOR')
    state=lambda header,parsed:'ausente' if header is None else 'valido' if parsed is not None else 'malformado'
    return {'conexao':'sem endereco' if connection is None else 'interna (balanceador)' if _internal(connection) else 'publica',
            'confia_no_proxy':bool(trust_proxy and connection is not None and _internal(connection)),
            'x_real_ip':state(real_header,_ip(real_header) if real_header is not None else None),
            'x_forwarded_for':state(forwarded_header,_forwarded_client(forwarded_header) if forwarded_header is not None else None),
            'saltos_x_forwarded_for':0 if forwarded_header is None else sum(1 for entry in forwarded_header.split(',') if entry.strip()),
            'endereco_da_contagem':client_address(environ,trust_proxy)}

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
            db.executescript('CREATE TABLE IF NOT EXISTS sessions(digest TEXT PRIMARY KEY,expires REAL NOT NULL); CREATE TABLE IF NOT EXISTS attempts(bucket TEXT PRIMARY KEY,count INTEGER NOT NULL,expires REAL NOT NULL); CREATE TABLE IF NOT EXISTS checking(id TEXT PRIMARY KEY,bucket TEXT NOT NULL,started REAL NOT NULL); CREATE TABLE IF NOT EXISTS devices(digest TEXT PRIMARY KEY,expires REAL NOT NULL,session TEXT);')
            # devices.session: sha256 da sessão que gravou o aparelho, para "Sair e esquecer" apagar também o que outra aba
            # gravou para a mesma sessão. Base de antes dessa coluna (só testes e cópias locais; nada publicado): acrescenta.
            # Conferência e acréscimo na mesma transação de escrita: vários processos da hospedagem abrem a base juntos, e
            # sem a trava dois deles viam a coluna faltando e o segundo ALTER falhava com "duplicate column name".
            db.execute('BEGIN IMMEDIATE')
            if 'session' not in {row[1] for row in db.execute('PRAGMA table_info(devices)')}:
                db.execute('ALTER TABLE devices ADD COLUMN session TEXT')
            # Usuários (issue #80): só tabelas novas, criadas na mesma transação; as quatro acima não mudam de esquema.
            access_users.ensure_schema(db)
            db.commit()
        self.path.chmod(0o600)
        # owner-auth.json passa a servir só de sal das contagens. A credencial falsa (conferida quando o e-mail não pode
        # entrar) é gerada uma vez por processo, com as iterações da senha do dono: o cálculo custa o mesmo.
        self.dummy=access_users.dummy_credentials(credentials['iterations'],secrets.token_hex(16),secrets.token_hex(32))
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
    def _blocked(attempts,moment,limit=LOGIN_ATTEMPTS):
        return bool(attempts and attempts[0]>=limit and attempts[1]>moment)
    def _refused(self,db,buckets,moment):
        """Algum bucket aplicável bloqueado: o do endereço ou do aparelho conhecido e, para quem não tem aparelho
        conhecido, o global. ``buckets``: lista de (bucket, limite)."""
        return any(self._blocked(self._attempts(db,bucket),moment,limit) for bucket,limit in buckets)
    def _count_failure(self,db,bucket,moment):
        # A falha que completa o limite grava o fim do bloqueio. Quem está bloqueado não chega aqui, então esse prazo não é mais alterado.
        old=self._attempts(db,bucket)
        count=old[0]+1 if old and old[1]>moment else 1
        expires=moment+LOGIN_BLOCK_SECONDS
        # Contagem global: janela FIXA de 15 minutos aberta na primeira falha; só a 50ª (que inicia o bloqueio) muda o prazo.
        # Se cada falha renovasse o prazo, duas redes errando defasadas manteriam a soma viva até chegar a 50.
        if bucket==GLOBAL_BUCKET and count>1 and count<LOGIN_GLOBAL_ATTEMPTS:expires=old[1]
        db.execute('INSERT INTO attempts(bucket,count,expires) VALUES(?,?,?) ON CONFLICT(bucket) DO UPDATE SET count=excluded.count,expires=excluded.expires',(bucket,count,expires))
    @staticmethod
    def _device_digest(device):
        if not device or not isinstance(device,str) or len(device)>128:return None
        return hashlib.sha256(device.encode()).hexdigest()
    def _bucket(self,kind):
        return hashlib.sha256((self.credentials['salt']+kind).encode()).hexdigest()
    def _password_matches(self,user,password):
        """Cálculo caro (PBKDF2), feito sempre, também sem usuário. Nunca chamar com transação de escrita aberta:
        seguraria o banco de sessões para todos."""
        return access_users.password_matches(user,password,self.dummy)
    def login(self,email,password,remote,now=None):
        """Entrada sem aparelho conhecido. Devolve só a sessão."""
        return self.enter(email,password,remote,now=now)[0]
    def enter(self,email,password,remote,device=None,now=None):
        """Confere e-mail e senha e devolve (sessão, aparelho).

        Contagem das falhas: por endereço (``remote``, vindo de client_address), cinco em sequência bloqueiam 15 minutos;
        somadas de todos os endereços,
        LOGIN_GLOBAL_ATTEMPTS bloqueiam quem não tem aparelho conhecido. O limite global cobre quem troca de endereço a
        cada tentativa (rede grande, ou cabeçalho do proxy forjado). Para ele não virar outro jeito de trancar o dono
        para fora, o navegador em que o dono já entrou guarda um cookie de aparelho (DEVICE_COOKIE, só um número
        aleatório, sem dar acesso a nada): aparelho vigente ligado a um usuário ativo é "conhecido", QUALQUER que seja o
        e-mail digitado (um erro de digitação no aparelho de sempre não tira a isenção). Nele a contagem é a do próprio
        aparelho, que só quem tem o cookie consegue gastar, e o global não se aplica. A sessão válida também nunca passa
        por aqui.

        Sem limite por e-mail na 3.10.0 (decisão do dono de 28/12/2026): com ele, um terceiro que soubesse o e-mail do
        dono, de um único endereço, o manteria fora de qualquer aparelho novo enquanto insistisse. Ele volta na #79, com o
        cadastro aberto.

        Mensagem única (WRONG_LOGIN) para e-mail inexistente, senha errada, usuário bloqueado e formato inválido; o
        PBKDF2 roda sempre (credencial falsa sem usuário), para o tempo não revelar se o e-mail existe.
        """
        clock=time.time if now is None else lambda:now
        # 0. Formato: recusado sem cálculo e sem contar (depende só do texto digitado).
        email=access_users.normalize_email(email)
        if email is None or not isinstance(password,str) or not 12<=len(password)<=512:
            raise ValueError(WRONG_LOGIN)
        device_digest=self._device_digest(device)
        # 1. Só leitura: quem já está bloqueado é recusado sem gastar o cálculo da senha nem disputar a gravação.
        with self.db() as db:
            moment=clock()
            user=access_users.find_by_email(db,email)
            device_user=access_users.linked_user(db,'devices',device_digest,moment) if device_digest else None
            known=device_user is not None and access_users.active(db,device_user)
            bucket=self._bucket('aparelho:'+device_digest if known else str(remote))
            buckets=[(bucket,LOGIN_ATTEMPTS)]+([] if known else [(GLOBAL_BUCKET,LOGIN_GLOBAL_ATTEMPTS)])
            if self._refused(db,buckets,moment):raise ValueError(TOO_MANY_ATTEMPTS)
        # 2. Transação curta para reservar uma vaga de cálculo. Sem ela, uma rajada do mesmo endereço passava inteira
        #    pelo passo 1 e cada pedido gastava um PBKDF2, embora só cinco fossem avaliados. A reserva fica no banco
        #    porque a hospedagem atende com mais de um processo: um limite em memória valeria só dentro de cada um.
        #    Sem aparelho conhecido, vale também um teto somado de cálculos simultâneos (endereços trocados a cada pedido).
        slot=secrets.token_hex(16)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            moment=clock()
            db.execute('DELETE FROM checking WHERE started<=?',(moment-LOGIN_CHECK_SECONDS,))
            busy=db.execute('SELECT COUNT(*) FROM checking WHERE bucket=?',(bucket,)).fetchone()[0]>=LOGIN_ATTEMPTS
            if not busy and not known:busy=db.execute('SELECT COUNT(*) FROM checking').fetchone()[0]>=LOGIN_GLOBAL_CHECKS
            if not busy:db.execute('INSERT INTO checking(id,bucket,started) VALUES(?,?,?)',(slot,bucket,moment))
        if busy:raise ValueError(TOO_MANY_AT_ONCE)
        # 3. Cálculo da senha sem nenhuma transação aberta; outras tentativas e a conferência de sessão não esperam por ele.
        try:
            valid=self._password_matches(user,password)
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
            # Contagens vencidas não servem mais para nada: sem esta limpeza, cada endereço que já errou ficava para sempre.
            db.execute('DELETE FROM attempts WHERE expires<=?',(moment,))
            blocked=self._refused(db,buckets,moment)
            if blocked:pass
            elif not valid:
                for counted,_ in buckets:self._count_failure(db,counted,moment)
            else:
                db.execute('DELETE FROM attempts WHERE bucket=?',(bucket,))
                db.execute('DELETE FROM sessions WHERE expires<=?',(moment,))
                token=secrets.token_urlsafe(32)
                session_digest=hashlib.sha256(token.encode()).hexdigest()
                db.execute('INSERT INTO sessions(digest,expires) VALUES(?,?)',(session_digest,moment+SESSION_SECONDS))
                db.execute('INSERT INTO session_users(session_digest,user_id) VALUES(?,?)',(session_digest,user['id']))
                # Aparelho conhecido: renova o prazo do cookie. Senão (primeira entrada, cookie vencido ou inválido), cria outro.
                db.execute('DELETE FROM devices WHERE expires<=?',(moment,))
                # Se o registro venceu enquanto a senha era calculada, o UPDATE não acha nada e um aparelho novo é criado.
                if known and db.execute('UPDATE devices SET expires=?,session=? WHERE digest=?',(moment+DEVICE_SECONDS,session_digest,device_digest)).rowcount:
                    # Grava também o vínculo que faltava (aparelho criado pela 3.9.0) ou o troca para quem entrou.
                    db.execute('INSERT OR REPLACE INTO device_users(device_digest,user_id) VALUES(?,?)',(device_digest,user['id']))
                else:
                    device=secrets.token_urlsafe(32)
                    new_digest=hashlib.sha256(device.encode()).hexdigest()
                    db.execute('INSERT INTO devices(digest,expires,session) VALUES(?,?,?)',(new_digest,moment+DEVICE_SECONDS,session_digest))
                    db.execute('INSERT OR REPLACE INTO device_users(device_digest,user_id) VALUES(?,?)',(new_digest,user['id']))
                access_users.drop_orphan_links(db)
        if blocked:raise ValueError(TOO_MANY_ATTEMPTS)
        if not valid:raise ValueError(WRONG_LOGIN)
        return token,device
    def session_user(self,token,now=None):
        """Usuário da sessão vigente ({'id', 'preferred_name'}) ou None.

        Sessão sem vínculo (aberta pela 3.9.0) vale como do usuário 1 enquanto ele for o único usuário, e o vínculo é
        gravado aqui. Sessão de usuário bloqueado deixa de valer na próxima requisição. Trava até a #77: só o usuário 1
        tem acesso (remover antes da #77)."""
        if not token or not isinstance(token,str) or len(token)>128:return None
        now=time.time() if now is None else now
        digest=hashlib.sha256(token.encode()).hexdigest()
        with self.db() as db:
            user_id=access_users.linked_user(db,'sessions',digest,now)
            if user_id!=access_users.OWNER_ID:return None  # remover antes da #77
            user=access_users.get(db,user_id)
            if user is None or user['status']!=access_users.ACTIVE:return None
            if not access_users.has_link(db,'sessions',digest):
                db.execute('INSERT OR IGNORE INTO session_users(session_digest,user_id) SELECT ?,? WHERE EXISTS(SELECT 1 FROM sessions WHERE digest=?)',
                           (digest,user_id,digest))
            return {'id':user['id'],'preferred_name':user['preferred_name']}
    def user_for(self,token,now=None):
        user=self.session_user(token,now)
        return user['id'] if user else None
    def valid(self,token,now=None):
        return self.user_for(token,now) is not None
    def ensure_device(self,device,token,now=None):
        """Dono com sessão válida e sem aparelho conhecido (por exemplo, sessão aberta antes desta versão): devolve um
        cookie de aparelho novo, ligado ao usuário da sessão. Aparelho já conhecido: None, e o vínculo que faltar
        (aparelho criado pela 3.9.0) é gravado com o usuário da sessão. Sessão que deixou de existir: None, nada é gravado.

        A sessão é conferida de novo na própria gravação: outra aba pode ter usado "Sair e esquecer este aparelho" depois
        de esta requisição passar por valid(); sem isso, o aparelho esquecido voltava a ser conhecido."""
        moment=time.time() if now is None else now
        digest=self._device_digest(device)
        if not token or not isinstance(token,str) or len(token)>128:return None
        session_digest=hashlib.sha256(token.encode()).hexdigest()
        with self.db() as db:
            user_id=access_users.linked_user(db,'sessions',session_digest,moment)
            if user_id is None:return None
            if digest and db.execute('SELECT 1 FROM devices WHERE digest=? AND expires>?',(digest,moment)).fetchone():
                db.execute('INSERT OR IGNORE INTO device_users(device_digest,user_id) SELECT ?,? WHERE EXISTS(SELECT 1 FROM sessions WHERE digest=? AND expires>?)',
                           (digest,user_id,session_digest,moment))
                return None
            db.execute('DELETE FROM devices WHERE expires<=?',(moment,))
            device=secrets.token_urlsafe(32)
            new_digest=hashlib.sha256(device.encode()).hexdigest()
            written=db.execute('INSERT INTO devices(digest,expires,session) SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM sessions WHERE digest=? AND expires>?)',
                               (new_digest,moment+DEVICE_SECONDS,session_digest,session_digest,moment)).rowcount
            if written:db.execute('INSERT OR REPLACE INTO device_users(device_digest,user_id) VALUES(?,?)',(new_digest,user_id))
        return device if written else None
    def logout(self,token,device=None,forget=False):
        """Encerra a sessão. O aparelho continua conhecido, a não ser em "Sair e esquecer este aparelho" (``forget``),
        para computador emprestado: aí sai o aparelho do cookie e qualquer outro gravado para esta sessão (por exemplo,
        por outra aba que carregava o painel no mesmo instante), com os vínculos, na mesma transação que apaga a sessão."""
        device_digest=self._device_digest(device) if forget else None
        session_digest=hashlib.sha256(token.encode()).hexdigest() if token else None
        if session_digest or device_digest:
            with self.db() as db:
                if session_digest:
                    db.execute('DELETE FROM sessions WHERE digest=?',(session_digest,))
                    db.execute('DELETE FROM session_users WHERE session_digest=?',(session_digest,))
                if device_digest:
                    db.execute('DELETE FROM devices WHERE digest=?',(device_digest,))
                    db.execute('DELETE FROM device_users WHERE device_digest=?',(device_digest,))
                if forget and session_digest:
                    db.execute('DELETE FROM device_users WHERE device_digest IN (SELECT digest FROM devices WHERE session=?)',(session_digest,))
                    db.execute('DELETE FROM devices WHERE session=?',(session_digest,))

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
        # Saudação do painel (issue #80): "como quer ser chamado" do usuário da sessão, no estado de /api/state e em toda
        # resposta que traz 'state' (as ações, metas, acordos, locais e o chat devolvem o estado, e a tela o troca
        # inteiro). config.json['owner'] continua como reserva e segue no texto do chat e na planilha.
        name=getattr(self,'user_name',None)
        if name and isinstance(data,dict) and isinstance(self,OwnerRequest):
            if self.path=='/api/state':data={**data,'owner':name}
            if isinstance(data.get('state'),dict):data={**data,'state':{**data['state'],'owner':name}}
        extra={'X-Robots-Tag':'noindex, nofollow, noarchive',**(extra or {})}
        return Handler.respond(self,data,status,content_type,extra)

class OwnerRequest(WSGIResponse,Handler):pass
class VisitorRequest(WSGIResponse,Handler):
    """Segunda barreira para quem não entrou: o despacho de CloudApplication já responde à apresentação, à senha, aos arquivos
    públicos e aos dados (401) antes de chegar aqui. Se um caminho novo escapar dessa conferência, nada do painel é servido:
    os dados e os envios respondem 401 e o resto vai para a senha. Não há store: o visitante não lê nem grava o banco."""
    def do_GET(self):
        if self.path.startswith('/api/'):self.respond({'error':SIGNED_OUT},401)
        else:self.respond(b'',303,extra={'Location':'/entrar'})
    def route_post(self,path,data):self.respond({'error':'Entre no seu painel para alterar registros.'},401)
    def do_POST(self):self.route_post(self.path,None)
    do_HEAD=do_GET
    do_PUT=do_PATCH=do_DELETE=do_OPTIONS=do_POST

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
        # Endereço do visitante pelo cabeçalho do balanceador (client_address): ligado por padrão na hospedagem, sempre
        # desligado no servidor local. "trust_proxy_headers": false em data/deployment.json volta a usar só REMOTE_ADDR.
        deployment=self.folder/'deployment.json'
        # Valor diferente de true/false (um "false" entre aspas, por exemplo) desliga os cabeçalhos em vez de derrubar o site.
        trust=json.loads(deployment.read_text()).get('trust_proxy_headers',True) if deployment.is_file() else True
        if not isinstance(trust,bool):
            print('Aviso: trust_proxy_headers em deployment.json não é true nem false; usando só REMOTE_ADDR.',file=sys.stderr)
            trust=False
        self.trust_proxy=trust and not local
        credentials=json.loads(Path(auth_file or self.folder/'owner-auth.json').read_text())
        self.auth=CloudAuth(self.folder,credentials)
        self.server=SimpleNamespace(store=Store(self.folder,config),agent=CloudAgent(),chat_lock=threading.Lock())
        self.visitor_server=SimpleNamespace(store=None)
    def cookie(self,token,clear=False):
        return f'{SESSION_COOKIE}={token}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age={0 if clear else SESSION_SECONDS}'
    def device_cookie(self,device):
        return f'{DEVICE_COOKIE}={device}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age={DEVICE_SECONDS}'
    def __call__(self,environ,start_response):
        path=environ.get('PATH_INFO','/');method=environ.get('REQUEST_METHOD','GET').upper()
        try:
            cookies=SimpleCookie();cookies.load(environ.get('HTTP_COOKIE',''))
            token=cookies[SESSION_COOKIE].value if SESSION_COOKIE in cookies else ''
            device=cookies[DEVICE_COOKIE].value if DEVICE_COOKIE in cookies else ''
        except Exception:token=device=''
        # Banco de sessões ocupado ou com erro: não dá para saber se é o dono. As páginas e arquivos públicos seguem como
        # para o visitante, mas os dados (/api/*) e os envios (exceto a própria senha) respondem 503, "tente de novo":
        # um 401 mandaria o dono já logado para a tela de senha e um envio dele pareceria recusado por falta de login.
        auth_busy=False
        try:user=self.auth.session_user(token)
        except sqlite3.Error:user,auth_busy=None,True
        owner=user is not None
        request=OwnerRequest(self.server,environ) if owner else VisitorRequest(self.visitor_server,environ)
        if owner:request.user_name=user['preferred_name']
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
                    request.respond({'error':SIGNED_OUT},401)
                elif not owner and path not in VISITOR_PATHS:
                    request.respond(b'',303,extra={'Location':'/entrar'})
                elif path in PUBLIC_ASSETS:
                    name,kind=PUBLIC_ASSETS[path];request.respond((ROOT/'static'/name).read_bytes(),content_type=kind)
                elif path in CLOUD_ASSETS:
                    name=CLOUD_ASSETS[path];request.respond((ROOT/'static'/name).read_bytes(),content_type='text/css; charset=utf-8' if name.endswith('.css') else 'text/javascript; charset=utf-8')
                elif path=='/health':request.respond({'status':'ok','mode':'cloud','owner_authenticated':owner})
                elif path=='/api/acesso/endereco':request.respond(address_report(environ,self.trust_proxy))  # só o dono chega aqui
                else:
                    # Sessão aberta sem aparelho conhecido (por exemplo, antes desta versão): o painel e o estado gravam um.
                    # Banco de acesso ocupado: o painel abre do mesmo jeito e o aparelho fica para o próximo carregamento.
                    if owner and path in ('/','/api/state'):
                        try:new_device=self.auth.ensure_device(device,token)
                        except sqlite3.Error:new_device=None
                        if new_device:request.send_header('Set-Cookie',self.device_cookie(new_device))
                    request.do_GET()
            elif method=='POST':
                # Sair com a sessão já vencida também é sair: segue para a conferência de origem e limpa o cookie.
                if path not in ('/entrar','/sair','/sair-e-esquecer') and not owner:
                    request.respond({'error':'Entre no seu painel para alterar registros.'},401)
                elif environ.get('HTTP_ORIGIN')!=self.origin or environ.get('HTTP_X_META_REQUEST')!='1' or not environ.get('CONTENT_TYPE','').startswith('application/json'):
                    request.respond({'error':'Origem ou formato do envio não permitido.'},403)
                else:
                    length=environ.get('CONTENT_LENGTH') or '0'
                    length=int(length) if length.isdigit() else 0
                    # Sem sessão (a senha e o sair), só envios pequenos: o teto de 14 MB é para as fotos do dono.
                    limit=8192 if path=='/entrar' or not owner else 14000000
                    if not 0<length<=limit:raise ValueError('O envio excedeu o tamanho permitido.')
                    raw=environ['wsgi.input'].read(length)
                    data=json.loads(raw)
                    if not isinstance(data,dict):raise ValueError('Envio inválido.')
                    if path=='/entrar':
                        new_token,new_device=self.auth.enter(data.get('email'),data.get('password'),client_address(environ,self.trust_proxy),device)
                        # O cookie do aparelho vai antes: o da sessão fica por último, como era a única resposta antes.
                        request.send_header('Set-Cookie',self.device_cookie(new_device))
                        request.respond({'ok':True},extra={'Set-Cookie':self.cookie(new_token)})
                    elif path in ('/sair','/sair-e-esquecer'):
                        # Com a sessão já vencida (ou apagada), não há o que encerrar: o cookie é limpo e o painel vai para a senha.
                        # "Sair" mantém o aparelho conhecido; "Sair e esquecer este aparelho" apaga o registro e o cookie.
                        forget=path=='/sair-e-esquecer'
                        self.auth.logout(token,device,forget)
                        if forget:request.send_header('Set-Cookie',f'{DEVICE_COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0')
                        request.respond({'ok':True} if owner else {'ok':True,'next':'/entrar'},extra={'Set-Cookie':self.cookie('',True)})
                    elif not owner:request.respond({'error':'Entre no seu painel para alterar registros.'},401)
                    else:request.route_post(path,data)
            else:request.respond({'error':'Método não permitido.'},405)
        except (KeyError,TypeError,json.JSONDecodeError,UnicodeError):
            request.respond({'error':'Não foi possível concluir. Confira os dados e tente novamente.'},400)
        except EntryChanged as error:
            # Rei 2 (P7): o lançamento do cartão mudou depois do cartão (outra ação ou outro aparelho). Nada foi gravado.
            request.respond({'error':str(error)},409)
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
