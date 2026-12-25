"""Lista explícita do pacote 3.6.0 e regras comuns aos scripts de publicação. Só biblioteca padrão (Python 3.9+).

A 3.6.0 (issue #30, Início no computador) parte da 3.5.0 publicada e não tem migração de banco: a base (metas.sqlite3) precisa
continuar exatamente no esquema da 3.5.0 (clientes já migrados) e as tabelas financeiras, idênticas. Com a correção da issue
#11, só o banco de acesso (access.sqlite3: sessões e tentativas de senha, fora destas conferências) ganha a tabela
``devices``, com o sha256 dos aparelhos conhecidos e da sessão que gravou cada um; a 3.5.0 a ignora numa reversão. As conferências daqui tratam
qualquer mudança de esquema, ou backup novo feito pela aplicação ao abrir a base, como sinal de migração inesperada.

Para incluir um arquivo (por exemplo, um ajuste da issue #11): acrescente-o em ``PYTHON_FILES`` ou ``STATIC_FILES`` e, se
ele não existir na 3.5.0, também em ``NEW_FILES``. Arquivo existente que muda não precisa de nada: o pacote leva sempre a
lista inteira, tirada do commit. ``tests/test_deploy_360.py`` exige que a lista cubra todo módulo carregado a partir de
``wsgi.py`` e todo arquivo que o servidor entrega.
"""
import hashlib
import json
import sqlite3
from pathlib import PurePosixPath

VERSION = '3.6.0'
PREVIOUS = '3.5.0'

# Código que a aplicação carrega na hospedagem: o mesmo da 3.5.0. Ferramentas de instalação inicial (setup_cloud.py,
# configure_ai.py), recursos privados, dados, configuração, segredos, testes e CI ficam de fora de propósito.
PYTHON_FILES = (
    'wsgi.py', 'cloud_app.py', 'server.py', 'public_server.py', 'domain.py', 'operations.py', 'calculations.py',
    'chat_rules.py', 'general_goals.py', 'monthly_goals.py', 'ai_agent.py', 'clients.py',
)
STATIC_FILES = tuple('static/' + name for name in (
    'analysis.js', 'app.js', 'assistant.js', 'central.js', 'cloud.css', 'cloud.js', 'display-mode.css', 'display-mode.js',
    'emotion.js', 'entrar.html', 'experience.css', 'experience.js', 'general.js', 'index.html', 'insights.js', 'landing.css',
    'landing.html', 'landing.js', 'lion-mark.webp', 'lion-real.png', 'login.js', 'monthly.js', 'presentation.js',
    'public.css', 'public.js', 'style.css', 'tokens.css', 'work.js',
    'demo/agenda.webp', 'demo/inicio.webp', 'demo/registros.webp',
))
FILES = PYTHON_FILES + STATIC_FILES
NEW_FILES = ()  # não existem na 3.5.0: a reversão os remove
# Scripts que vão no pacote (pasta scripts/ do zip) e de onde vêm no repositório. Sem migração, a reversão é só do código.
SCRIPT_SOURCES = {
    'arquivos.py': 'deploy/versao-3.6.0/arquivos.py',
    'instalar.py': 'deploy/versao-3.6.0/instalar.py',
    'reverter.py': 'deploy/versao-3.6.0/reverter.py',
}
SCRIPTS = tuple(SCRIPT_SOURCES)

# Nada disso pode entrar no pacote nem ser escrito pelo instalador.
FORBIDDEN_PREFIXES = ('data/', 'tests/', '.github/', 'deploy/', 'scripts/', 'resources/', '.git')
FORBIDDEN_NAMES = {'config.json', 'config.example.json', 'owner-auth.json', 'openai-private.json', 'deployment.json'}

# Tabelas que guardam dinheiro ou o que o sustenta, comparadas por todas as colunas (inclusive workplaces.category e
# entry_terms, que a 3.5.0 criou).
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'job_dates', 'payment_checks', 'shifts', 'tickets', 'shift_settlements',
                    'ticket_cancellations', 'workplaces', 'entry_terms')
SCHEMA_KEY = 'schema_clientes'  # marca da migração da 3.5.0, que a base no ar já tem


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
    """Esquema inteiro do banco (tabelas, índices e gatilhos, pelo SQL de criação) e a marca da migração da 3.5.0."""
    db = _read_only(path)
    try:
        rows = db.execute("SELECT type,name,tbl_name,COALESCE(sql,'') FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' "
                          'ORDER BY type,name').fetchall()
        names = {row[1] for row in rows if row[0] == 'table'}
        columns = {row[1] for row in db.execute('PRAGMA table_info("workplaces")')} if 'workplaces' in names else set()
        mark = db.execute('SELECT value FROM meta WHERE key=?', (SCHEMA_KEY,)).fetchone() if 'meta' in names else None
        return {'hash': sha256(json.dumps(rows, ensure_ascii=False).encode()), 'tabelas': sorted(names),
                'indices': sum(1 for row in rows if row[0] == 'index'),
                'workplaces_category': 'category' in columns, 'entry_terms': 'entry_terms' in names,
                SCHEMA_KEY: mark[0] if mark else None}
    finally:
        db.close()


def schema_350_problems(schema):
    """O que falta para a base estar no esquema da 3.5.0 publicada (clientes migrados). Lista vazia quando está certo."""
    problems = []
    if not schema['workplaces_category']:
        problems.append('falta a coluna workplaces.category')
    if not schema['entry_terms']:
        problems.append('falta a tabela entry_terms')
    if schema[SCHEMA_KEY] != '1':
        problems.append('falta a marca schema_clientes em meta')
    return problems


def opening_problems(before, after, schema_before, schema_after, new_backups):
    """O que a abertura da base pela 3.6.0 não podia ter feito. Lista vazia quando está tudo certo.

    - tabelas financeiras idênticas (todas as colunas);
    - esquema idêntico (mesmas tabelas, colunas, índices e gatilhos): a 3.6.0 não tem migração;
    - nenhum backup novo em ``data/backups``: só uma migração faria backup ao abrir a base.
    """
    problems = []
    changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
    if changed:
        problems.append('tabelas financeiras mudaram: ' + ', '.join(changed))
    if schema_after['hash'] != schema_before['hash']:
        added = sorted(set(schema_after['tabelas']) - set(schema_before['tabelas']))
        removed = sorted(set(schema_before['tabelas']) - set(schema_after['tabelas']))
        detail = '; '.join(part for part in (('tabelas novas: ' + ', '.join(added)) if added else '',
                                             ('tabelas removidas: ' + ', '.join(removed)) if removed else '') if part)
        problems.append('o esquema do banco mudou' + (' (' + detail + ')' if detail else ' (colunas, índices ou gatilhos)'))
    if new_backups:
        problems.append('a abertura da base fez backup (sinal de migração): ' + ', '.join(sorted(new_backups)))
    return problems


def auxiliary_counts(path):
    """Linhas das tabelas auxiliares, que a abertura pode mudar (agenda reconciliada, histórico de ações, meta)."""
    db = _read_only(path)
    try:
        names = table_names(db)
        return {table: db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in ('agenda', 'action_events', 'meta', 'messages', 'proposals') if table in names}
    finally:
        db.close()
