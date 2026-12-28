"""Usuários do acesso (issue #80): entrada com e-mail e senha.

As tabelas ficam em data/access.sqlite3, ao lado de sessions, attempts, checking e devices, que não mudam de esquema:
a 3.9.0 grava nelas com INSERT posicional, e uma coluna a mais quebraria o login depois de uma volta. Por isso o
vínculo de sessão e de aparelho fica em tabelas à parte (session_users e device_users).

Usado pelo login (cloud_app.CloudAuth) e pelo script que cria o usuário 1: os dois normalizam e conferem o e-mail e a
senha pelas mesmas funções. Todo SQL nomeia as colunas.

Trava provisória até a #77: os dados financeiros são um banco só, então só o usuário 1 entra, e sessão ou aparelho sem
vínculo valem como do usuário 1 enquanto ele for o único usuário. Os pontos levam o comentário "remover antes da #77".
"""
import hashlib
import hmac
import re
import time

OWNER_ID = 1
ACTIVE = 'ativo'
BLOCKED = 'bloqueado'
PREFERRED_NAME_MAX = 60

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS users("
    "id INTEGER PRIMARY KEY,"
    "email TEXT NOT NULL UNIQUE CHECK(email=lower(email) AND length(email) BETWEEN 3 AND 254 AND instr(email,'@')>1 "
    "AND email NOT GLOB '*[^!-~]*'),"
    "full_name TEXT NOT NULL DEFAULT '',"
    "preferred_name TEXT NOT NULL CHECK(length(trim(preferred_name)) BETWEEN 1 AND 60),"
    "salt TEXT NOT NULL,"
    "iterations INTEGER NOT NULL CHECK(iterations>=600000),"
    "password_hash TEXT NOT NULL,"
    "created REAL NOT NULL,"
    "status TEXT NOT NULL DEFAULT 'ativo' CHECK(status IN ('ativo','bloqueado')))",
    "CREATE TABLE IF NOT EXISTS session_users(session_digest TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id))",
    "CREATE TABLE IF NOT EXISTS device_users(device_digest TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id))",
    "CREATE INDEX IF NOT EXISTS session_users_user ON session_users(user_id)",
)

# Gramática do "valid e-mail address" do WHATWG (a do campo type=email), em minúsculas: o servidor, o script e o
# navegador aceitam exatamente os mesmos endereços. Só ASCII: acento e domínio em Unicode ficam de fora.
_LOCAL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+")
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")

_COLUMNS = 'id,email,full_name,preferred_name,salt,iterations,password_hash,created,status'
_LINKS = {'sessions': ('session_users', 'session_digest'), 'devices': ('device_users', 'device_digest')}


def ensure_schema(db):
    """Cria as tabelas novas, se faltarem. Chamar dentro de uma transação de escrita (BEGIN IMMEDIATE)."""
    for statement in SCHEMA:
        db.execute(statement)


def normalize_email(value):
    """E-mail como é gravado e procurado (sem espaços nas pontas e em minúsculas), ou None se não for válido."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    # Antes do lower: alguns caracteres fora do ASCII viram ASCII em minúsculas (o sinal de kelvin vira "k").
    if not value.isascii():
        return None
    value = value.lower()
    if not 3 <= len(value) <= 254 or value.count('@') != 1:
        return None
    local, domain = value.split('@')
    if not _LOCAL.fullmatch(local) or not domain:
        return None
    if not all(_LABEL.fullmatch(label) for label in domain.split('.')):
        return None
    return value


def _row(row):
    return dict(zip(_COLUMNS.split(','), row)) if row else None


def find_by_email(db, email):
    """Usuário do e-mail (normalizado aqui), ou None."""
    email = normalize_email(email)
    if email is None:
        return None
    return _row(db.execute('SELECT ' + _COLUMNS + ' FROM users WHERE email=?', (email,)).fetchone())


def get(db, user_id):
    if not isinstance(user_id, int):
        return None
    return _row(db.execute('SELECT ' + _COLUMNS + ' FROM users WHERE id=?', (user_id,)).fetchone())


def create_user(db, email, preferred_name, salt, iterations, password_hash, full_name='', user_id=None, now=None, status=ACTIVE):
    """Único INSERT em users. Devolve o id gravado. Recusa e-mail ou nome inválidos com ValueError."""
    normalized = normalize_email(email)
    if normalized is None:
        raise ValueError('E-mail inválido.')
    if not isinstance(preferred_name, str) or not 1 <= len(preferred_name.strip()) <= PREFERRED_NAME_MAX:
        raise ValueError('Informe como quer ser chamado, com até 60 caracteres.')
    cursor = db.execute('INSERT INTO users(' + _COLUMNS + ') VALUES(?,?,?,?,?,?,?,?,?)',
                        (user_id, normalized, full_name or '', preferred_name.strip(), salt, iterations, password_hash,
                         time.time() if now is None else now, status))
    return cursor.lastrowid


def dummy_credentials(iterations, salt_hex, hash_hex):
    """Credencial falsa, conferida quando não há usuário que possa entrar: o cálculo e o tempo são os mesmos."""
    return {'salt': salt_hex, 'iterations': iterations, 'password_hash': hash_hex}


def password_matches(user, password, dummy):
    """Confere a senha com PBKDF2, que roda SEMPRE (com a credencial falsa quando o e-mail não existe, o usuário está
    bloqueado ou não é o usuário 1): o tempo da resposta não revela se o e-mail existe. Cálculo caro: nunca chamar com
    transação de escrita aberta."""
    # Trava até a #77: só o usuário 1 entra. Remover antes da #77.
    target = user if user and user.get('id') == OWNER_ID and user.get('status') == ACTIVE else None
    credential = target or dummy
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(credential['salt']), credential['iterations']).hex()
    matches = hmac.compare_digest(digest, credential['password_hash'])
    return bool(target) and matches


def only_owner(db):
    """users tem exatamente o usuário 1, ativo."""
    return db.execute('SELECT id,status FROM users LIMIT 2').fetchall() == [(OWNER_ID, ACTIVE)]


def linked_user(db, table, digest, now):
    """user_id da sessão ou do aparelho vigente (``table`` 'sessions' ou 'devices'), ou None.

    Linha vigente sem vínculo (criada pela 3.9.0 depois da migração ou durante uma volta) vale como do usuário 1 enquanto
    ele for o único usuário, ativo. Fallback provisório: remover antes da #77."""
    links, column = _LINKS[table]
    row = db.execute('SELECT l.user_id,t.digest FROM ' + table + ' t LEFT JOIN ' + links + ' l ON l.' + column + '=t.digest '
                     'WHERE t.digest=? AND t.expires>?', (digest, now)).fetchone()
    if row is None:
        return None
    if row[0] is not None:
        return row[0]
    return OWNER_ID if only_owner(db) else None  # remover antes da #77


def has_link(db, table, digest):
    links, column = _LINKS[table]
    return db.execute('SELECT 1 FROM ' + links + ' WHERE ' + column + '=?', (digest,)).fetchone() is not None


def active(db, user_id):
    """O usuário existe e está ativo."""
    user = get(db, user_id)
    return user is not None and user['status'] == ACTIVE


def drop_orphan_links(db):
    """Vínculos de sessões e aparelhos que não existem mais (vencidos, ou apagados numa volta à 3.9.0)."""
    db.execute('DELETE FROM session_users WHERE session_digest NOT IN (SELECT digest FROM sessions)')
    db.execute('DELETE FROM device_users WHERE device_digest NOT IN (SELECT digest FROM devices)')
