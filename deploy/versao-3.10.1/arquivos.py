"""Lista explícita do pacote 3.10.1 e regras comuns aos scripts de publicação. Só biblioteca padrão (Python 3.9+).

A 3.10.1 (valores em reais formatados enquanto se digita, issue #89) parte da 3.10.0 publicada (commit fc55c8e) e é só troca
de arquivos de tela (JavaScript e HTML): nenhuma migração em data/metas.sqlite3, nenhum backup automático ao abrir, e nada
muda em data/access.sqlite3 nem em data/owner-auth.json. As conferências daqui exigem exatamente isso: depois da abertura
pela 3.10.1, o esquema inteiro idêntico, as tabelas financeiras idênticas e nenhum arquivo novo em ``data/backups``.

O acesso já está no formato da 3.10.0 (o usuário 1 foi criado pelo criar_usuario_dono.py antes da 3.10.0): o instalador só
confere, sem gravar, que ele continua conforme (``owner_user``: users com só o usuário 1, ativo, com a senha de
owner-auth.json; ``access_problems``: só as tabelas e o índice da 3.10.0) e que nada disso muda na troca. Não exige recibo
novo do script do dono nem o roda de novo.

A lista é a da 3.10.0 publicada, sem arquivo novo nem deixado (``NEW_FILES`` e ``LEFT_BEHIND`` vazios). A reversão é só do
código: os bancos não mudam nem na instalação nem na volta. ``tests/test_deploy_3101.py`` exige que a lista cubra todo
módulo carregado a partir de ``wsgi.py`` e todo arquivo que o servidor entrega, e que seja exatamente a da 3.10.0.
"""
import hashlib
import hmac
import json
import sqlite3
from pathlib import Path, PurePosixPath

VERSION = '3.10.1'
PREVIOUS = '3.10.0'

# Código que a aplicação carrega na hospedagem: o mesmo da 3.10.0. Ferramentas de instalação inicial
# (setup_cloud.py, configure_ai.py), recursos privados, dados, configuração, segredos, testes e CI ficam de fora de propósito.
PYTHON_FILES = (
    'wsgi.py', 'cloud_app.py', 'server.py', 'domain.py', 'operations.py', 'calculations.py',
    'chat_rules.py', 'general_goals.py', 'monthly_goals.py', 'ai_agent.py', 'clients.py', 'earnings.py', 'xlsx.py',
    'access_users.py',
)
STATIC_FILES = tuple('static/' + name for name in (
    'analysis.js', 'app.js', 'assistant.js', 'central.js', 'cloud.css', 'cloud.js', 'display-mode.css', 'display-mode.js',
    'earnings.css', 'earnings.js', 'emotion.js', 'entrar.html', 'experience.css', 'experience.js', 'general.js', 'index.html',
    'insights.js', 'landing.css', 'landing.html', 'landing.js', 'lion-mark.webp', 'lion-real.png', 'login.js', 'monthly.js',
    'presentation.js', 'style.css', 'tokens.css', 'work.js',
    'demo/agenda.webp', 'demo/inicio.webp', 'demo/registros.webp',
))
FILES = PYTHON_FILES + STATIC_FILES
NEW_FILES = ()  # nenhum arquivo novo em relação à 3.10.0
LEFT_BEHIND = ()  # nenhum arquivo da 3.10.0 deixa de ir
# Scripts que vão no pacote (pasta scripts/ do zip) e de onde vêm no repositório: instalação e reversão. Os scripts de console
# do acesso (#80) não vão: o usuário do dono já existe, e eles continuam na pasta do pacote da 3.10.0 na hospedagem.
SCRIPT_SOURCES = {
    'arquivos.py': 'deploy/versao-3.10.1/arquivos.py',
    'instalar.py': 'deploy/versao-3.10.1/instalar.py',
    'reverter.py': 'deploy/versao-3.10.1/reverter.py',
}
SCRIPTS = tuple(SCRIPT_SOURCES)
# Os que a reversão usa (reverter.py importa os outros dois). O instalador grava uma cópia deles na pasta do backup, para a
# volta não depender da pasta onde o pacote foi extraído.
REVERT_SCRIPTS = ('arquivos.py', 'instalar.py', 'reverter.py')

# Nada disso pode entrar no pacote nem ser escrito pelo instalador.
FORBIDDEN_PREFIXES = ('data/', 'tests/', '.github/', 'deploy/', 'scripts/', 'resources/', '.git')
FORBIDDEN_NAMES = {'config.json', 'config.example.json', 'owner-auth.json', 'openai-private.json', 'deployment.json'}

# Tabelas que guardam dinheiro ou o que o sustenta, comparadas por todas as colunas: as da 3.7.0, inclusive as duas que a
# migração dela criou (colunas exatamente as de earnings.py). Da 3.8.0 à 3.10.1 elas já existem e não podem mudar.
PREVIOUS_TABLES = {
    'entry_details': ('entry_id', 'service', 'minutes', 'request_key', 'created_at', 'previous'),
    'client_agreements': ('workplace_id', 'payment_days', 'notes', 'updated_at'),
}
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'job_dates', 'payment_checks', 'shifts', 'tickets', 'shift_settlements',
                    'ticket_cancellations', 'workplaces', 'entry_terms') + tuple(PREVIOUS_TABLES)
# Marcas das migrações que a base no ar (3.10.0, no esquema da 3.7.0) já tem: a da 3.5.0 e a da 3.7.0.
SCHEMA_MARKS = ('schema_clientes', 'schema_trabalhos')


def safe_path(name):
    """Caminho relativo de código, sem subir pastas e fora de dados, configuração, testes e segredos."""
    path = PurePosixPath(name)
    if not name or path.is_absolute() or '..' in path.parts or '\\' in name or name != str(path):
        return False
    if name.startswith(FORBIDDEN_PREFIXES) or path.name in FORBIDDEN_NAMES or path.name.startswith('.'):
        return False
    return (len(path.parts) == 1 and path.suffix == '.py') or path.parts[0] == 'static'


assert all(safe_path(name) for name in FILES) and len(set(FILES)) == len(FILES)
assert set(NEW_FILES) <= set(FILES)
assert all(safe_path(name) for name in LEFT_BEHIND) and not set(LEFT_BEHIND) & set(FILES)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def table_names(db):
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _read_only(path):
    return sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True)


def financial_summary(path):
    """Contagens, somas e um hash do conteúdo das tabelas financeiras, lidos só para conferência (modo somente leitura)."""
    db = _read_only(path)
    try:
        names = table_names(db)
        result = {}
        for table in FINANCIAL_TABLES:
            if table not in names:
                result[table] = {'ausente': True}
                continue
            columns = [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]
            listed = ', '.join('"' + c + '"' for c in columns)
            digest = hashlib.sha256()
            for row in db.execute(f'SELECT {listed} FROM "{table}" ORDER BY {listed}'):
                digest.update(json.dumps(list(row), ensure_ascii=False, default=str).encode())
                digest.update(b'\n')
            item = {'linhas': db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0], 'hash': digest.hexdigest()}
            for column in ('amount_cents', 'total_cents'):
                if column in columns:
                    item['soma_' + column] = db.execute(f'SELECT COALESCE(SUM("{column}"),0) FROM "{table}"').fetchone()[0]
            result[table] = item
        if 'ledger' in names:
            override = "COALESCE(v.status_override,l.status)" if 'entry_versions' in names else 'l.status'
            joined = 'ledger l LEFT JOIN entry_versions v ON v.entry_id=l.id' if 'entry_versions' in names else 'ledger l'
            result['ledger_por_situacao'] = {status: {'linhas': count, 'soma_amount_cents': total} for status, count, total in
                                             db.execute(f'SELECT {override} AS s,COUNT(*),SUM(l.amount_cents) FROM {joined} GROUP BY s ORDER BY s')}
        return result
    finally:
        db.close()


def schema_summary(path):
    """Esquema inteiro do banco (tabelas, índices, gatilhos e visões, pelo SQL de criação), as colunas das tabelas da 3.7.0 e
    as marcas das migrações da 3.5.0 e da 3.7.0."""
    db = _read_only(path)
    try:
        rows = db.execute("SELECT type,name,tbl_name,COALESCE(sql,'') FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' "
                          'ORDER BY type,name').fetchall()
        names = {row[1] for row in rows if row[0] == 'table'}
        columns = {row[1] for row in db.execute('PRAGMA table_info("workplaces")')} if 'workplaces' in names else set()
        marks = dict(db.execute(f'SELECT key,value FROM meta WHERE key IN ({",".join("?" * len(SCHEMA_MARKS))})', SCHEMA_MARKS).fetchall()) if 'meta' in names else {}
        previous = {table: [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')] if table in names else None for table in PREVIOUS_TABLES}
        return {'hash': sha256(json.dumps(rows, ensure_ascii=False).encode()), 'tabelas': sorted(names),
                'objetos': {row[1]: [row[0], row[2], row[3]] for row in rows},
                'indices': sum(1 for row in rows if row[0] == 'index'),
                'workplaces_category': 'category' in columns, 'entry_terms': 'entry_terms' in names,
                'tabelas_da_370': previous, **{mark: marks.get(mark) for mark in SCHEMA_MARKS}}
    finally:
        db.close()


def schema_370_problems(schema):
    """O que impede instalar sobre esta base: ela precisa estar no esquema da 3.7.0, que é o da 3.10.0 publicada (da 3.8.0 à
    3.10.0 não houve migração): o da 3.5.0, com clientes migrados, mais as tabelas e a marca da migração da 3.7.0. Lista vazia quando está
    certo."""
    problems = []
    if not schema['workplaces_category']:
        problems.append('falta a coluna workplaces.category')
    if not schema['entry_terms']:
        problems.append('falta a tabela entry_terms')
    for mark in SCHEMA_MARKS:
        if schema[mark] != '1':
            problems.append(f'falta a marca {mark} em meta')
    for table, expected in PREVIOUS_TABLES.items():
        found = schema['tabelas_da_370'][table]
        if found is None:
            problems.append(f'falta a tabela {table} (migração da 3.7.0)')
        elif list(found) != list(expected):
            problems.append(f'a tabela {table} tem colunas inesperadas: ' + ', '.join(found))
    return problems


def opening_problems(before, after, schema_before, schema_after, new_backups):
    """O que a abertura da base pela 3.10.1 não podia ter feito. Lista vazia quando está tudo certo.

    - tabelas financeiras idênticas (todas as colunas), inclusive entry_details e client_agreements;
    - esquema idêntico (mesmas tabelas, colunas, índices, gatilhos e visões, pelo SQL): a 3.10.1 não tem migração
      em metas.sqlite3;
    - as marcas schema_clientes e schema_trabalhos iguais;
    - nenhum backup novo em ``data/backups``: só uma migração faria backup ao abrir a base.
    """
    problems = []
    changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
    if changed:
        problems.append('tabelas financeiras mudaram: ' + ', '.join(changed))
    old, new = schema_before['objetos'], schema_after['objetos']
    if schema_after['hash'] != schema_before['hash'] or old != new:
        parts = (('objetos novos: ' + ', '.join(sorted(set(new) - set(old)))) if set(new) - set(old) else '',
                 ('objetos removidos: ' + ', '.join(sorted(set(old) - set(new)))) if set(old) - set(new) else '',
                 ('objetos alterados: ' + ', '.join(sorted(n for n in set(old) & set(new) if old[n] != new[n])))
                 if any(old[n] != new[n] for n in set(old) & set(new)) else '')
        detail = '; '.join(part for part in parts if part)
        problems.append('o esquema do banco mudou' + (' (' + detail + ')' if detail else ''))
    for mark in SCHEMA_MARKS:
        if schema_after[mark] != schema_before[mark]:
            problems.append(f'a marca {mark} mudou em meta')
    if new_backups:
        problems.append('a abertura da base fez backup (sinal de migração): ' + ', '.join(sorted(new_backups)))
    return problems


def content_summary(path):
    """Linhas e um hash do conteúdo (todas as colunas) de TODAS as tabelas do banco, inclusive metas, agenda, histórico,
    chat e as internas do SQLite (``sqlite_sequence``). Serve para conferir que uma cópia é igual ao original."""
    db = _read_only(path)
    try:
        result = {}
        for table in sorted(table_names(db)):
            columns = [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]
            listed = ', '.join('"' + c + '"' for c in columns)
            digest, count = hashlib.sha256(), 0
            for row in db.execute(f'SELECT {listed} FROM "{table}" ORDER BY {listed}'):
                digest.update(json.dumps(list(row), ensure_ascii=False, default=repr).encode())
                digest.update(b'\n')
                count += 1
            result[table] = {'linhas': count, 'hash': digest.hexdigest()}
        return result
    finally:
        db.close()


def auxiliary_counts(path):
    """Linhas das tabelas auxiliares, que a abertura pode mudar (agenda reconciliada, histórico de ações, meta)."""
    db = _read_only(path)
    try:
        names = table_names(db)
        return {table: db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in ('agenda', 'action_events', 'meta', 'messages', 'proposals') if table in names}
    finally:
        db.close()


# --- Banco de acesso (data/access.sqlite3, issue #80) -----------------------------------------------------------------

# Tabelas do acesso da 3.10.0 publicada: as quatro da 3.9.0 e as três e o índice que o criar_usuario_dono.py acrescentou
# antes da 3.10.0. A 3.10.1 não cria nem muda nenhuma.
ACCESS_OLD_TABLES = ('sessions', 'attempts', 'checking', 'devices')
ACCESS_NEW_TABLES = ('users', 'session_users', 'device_users')
ACCESS_NEW_INDEXES = ('session_users_user',)
LINKS = {'sessions': ('session_users', 'session_digest'), 'devices': ('device_users', 'device_digest')}
OWNER_ID = 1
ACTIVE = 'ativo'


def access_objects(path):
    """Objetos do banco de acesso pelo SQL de criação: {nome: [tipo, tabela, sql]}, sem os internos do SQLite."""
    db = _read_only(path)
    try:
        return {name: [kind, table, sql] for kind, name, table, sql in db.execute(
            "SELECT type,name,tbl_name,COALESCE(sql,'') FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name")}
    finally:
        db.close()


def access_problems(before, after):
    """O que mudou no esquema do acesso entre ``before`` e ``after`` (de ``access_objects``) e não podia mudar. Lista vazia
    quando está certo: nada do que existia some ou muda, e o acesso tem exatamente as tabelas e o índice da 3.10.0."""
    problems = []
    removed = sorted(set(before) - set(after))
    changed = sorted(name for name in set(before) & set(after) if before[name] != after[name])
    allowed = set(ACCESS_OLD_TABLES) | set(ACCESS_NEW_TABLES) | set(ACCESS_NEW_INDEXES)
    extra = sorted(set(after) - allowed)
    missing = sorted(name for name in allowed if name not in after)
    if removed:
        problems.append('objetos removidos do acesso: ' + ', '.join(removed))
    if changed:
        problems.append('objetos alterados no acesso: ' + ', '.join(changed))
    if extra:
        problems.append('objetos não declarados no acesso: ' + ', '.join(extra))
    if missing:
        problems.append('faltam no acesso: ' + ', '.join(missing))
    return problems


def owner_credentials(data):
    """(credencial de owner-auth.json, sha256 do arquivo), ou (None, None) quando falta ou é ilegível."""
    try:
        raw = (Path(data) / 'owner-auth.json').read_bytes()
        found = json.loads(raw)
        return {key: found[key] for key in ('salt', 'iterations', 'password_hash')}, sha256(raw)
    except (OSError, ValueError, KeyError, TypeError):
        return None, None


def _same_credentials(row, credentials):
    salt, iterations, password_hash = row
    return (credentials is not None and hmac.compare_digest(str(salt), str(credentials['salt']))
            and iterations == credentials['iterations'] and hmac.compare_digest(str(password_hash), str(credentials['password_hash'])))


def owner_user(db, credentials):
    """(problemas, linha de users) do usuário 1 numa conexão aberta: users com exatamente uma linha, o id 1, ativo e com o
    sal, as iterações e o hash de owner-auth.json. A linha só serve para comparar depois; nunca é impressa nem gravada."""
    names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = [name for name in ACCESS_NEW_TABLES if name not in names]
    if missing:
        return ['o acesso não tem as tabelas da ' + PREVIOUS + ' (' + ', '.join(missing) + ')'], None
    rows = db.execute('SELECT id,email,full_name,preferred_name,salt,iterations,password_hash,created,status FROM users ORDER BY id').fetchall()
    if len(rows) != 1:
        return ['users tem %d linha(s), e precisa ter só o usuário 1' % len(rows)], None
    row = rows[0]
    if row[0] != OWNER_ID:
        return ['a única linha de users não é o usuário 1'], None
    if row[8] != ACTIVE:
        return ['o usuário 1 não está ativo'], None
    if not _same_credentials(row[4:7], credentials):
        return ['a senha do usuário 1 não é a de owner-auth.json'], None
    return [], row


def wrong_links(db):
    """Vínculos que não apontam para o usuário 1 (a trava até a #77)."""
    return sum(db.execute(f'SELECT COUNT(*) FROM {links} WHERE user_id!=?', (OWNER_ID,)).fetchone()[0] for links, _ in LINKS.values())


def users_digest(row):
    """sha256 da linha do usuário 1, para comparar sem guardar e-mail nem hash no marcador da instalação."""
    return sha256(json.dumps(list(row), ensure_ascii=False, default=repr).encode())
