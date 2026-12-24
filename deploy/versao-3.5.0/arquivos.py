"""Lista explícita do pacote 3.5.0 e regras comuns aos scripts de publicação. Só biblioteca padrão (Python 3.9+).

A 3.5.0 (issue #34, pagamento por cliente) parte da 3.4.0 publicada e traz uma migração de banco: a coluna
``workplaces.category`` e a tabela ``entry_terms``, com o backup ``data/backups/antes-clientes-*.sqlite3`` antes. As
conferências daqui tratam essas duas mudanças de forma explícita; todo o resto das tabelas financeiras precisa ficar idêntico.
"""
import hashlib
import json
import sqlite3
from pathlib import PurePosixPath

VERSION = '3.5.0'
PREVIOUS = '3.4.0'

# Código que a aplicação carrega na hospedagem: o da 3.4.0 mais clients.py (cadastro de clientes e migração).
# Ferramentas de instalação inicial (setup_cloud.py, configure_ai.py), recursos privados, dados, configuração, segredos,
# testes e CI ficam de fora de propósito.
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
NEW_FILES = ('clients.py',)  # não existem na 3.4.0: a reversão os remove
# Scripts que vão no pacote (pasta scripts/ do zip) e de onde vêm no repositório. reverter_clientes.py desfaz o esquema
# de clientes numa reversão, mantendo os lançamentos: sem ele, o código da 3.4.0 não abre a base migrada.
SCRIPT_SOURCES = {
    'arquivos.py': 'deploy/versao-3.5.0/arquivos.py',
    'instalar.py': 'deploy/versao-3.5.0/instalar.py',
    'reverter.py': 'deploy/versao-3.5.0/reverter.py',
    'reverter_clientes.py': 'scripts/reverter_clientes.py',
}
SCRIPTS = tuple(SCRIPT_SOURCES)

# Nada disso pode entrar no pacote nem ser escrito pelo instalador.
FORBIDDEN_PREFIXES = ('data/', 'tests/', '.github/', 'deploy/', 'scripts/', 'resources/', '.git')
FORBIDDEN_NAMES = {'config.json', 'config.example.json', 'owner-auth.json', 'openai-private.json', 'deployment.json'}

# Tabelas que guardam dinheiro ou o que o sustenta. ``workplaces`` é comparada só pelas colunas que já existiam na 3.4.0;
# ``entry_terms`` é nova (condições dos lançamentos novos) e precisa sair vazia da migração.
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'job_dates', 'payment_checks', 'shifts', 'tickets', 'shift_settlements',
                    'ticket_cancellations', 'workplaces', 'entry_terms')
WORKPLACE_COLUMNS_340 = ('id', 'name', 'mode', 'amount_cents', 'commission_divisor')
MIGRATION_BACKUP_PREFIX = 'antes-clientes-'
SCHEMA_KEY = 'schema_clientes'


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
    """Contagens, somas e um hash do conteúdo das tabelas financeiras, lidos só para conferência (modo somente leitura).

    Tabela ausente conta como vazia: a migração cria ``entry_terms`` vazia sem mudar nenhum valor. Em ``workplaces``, só as
    colunas da 3.4.0 entram no hash; a coluna nova ``category`` é conferida à parte, em ``schema_summary``.
    """
    db = _read_only(path)
    try:
        names = table_names(db)
        result = {}
        for table in FINANCIAL_TABLES:
            if table not in names:
                result[table] = {'linhas': 0, 'hash': sha256(b'')}
                continue
            existing = [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]
            columns = [c for c in WORKPLACE_COLUMNS_340 if c in existing] if table == 'workplaces' else existing
            listed = ', '.join('"' + c + '"' for c in columns)
            digest = hashlib.sha256()
            for row in db.execute(f'SELECT {listed} FROM "{table}" ORDER BY {listed}'):
                digest.update(json.dumps(list(row), ensure_ascii=False, default=str).encode())
                digest.update(b'\n')
            item = {'linhas': db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0], 'hash': digest.hexdigest()}
            for column in ('amount_cents', 'total_cents'):
                if column in columns and item['linhas']:  # vazia fica igual a ausente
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
    """Estado do esquema de clientes: coluna ``workplaces.category`` (e a contagem por tipo), ``entry_terms`` e a marca em ``meta``."""
    db = _read_only(path)
    try:
        names = table_names(db)
        columns = {row[1] for row in db.execute('PRAGMA table_info("workplaces")')} if 'workplaces' in names else set()
        categories = dict(db.execute('SELECT category,COUNT(*) FROM workplaces GROUP BY category ORDER BY category').fetchall()) if 'category' in columns else None
        terms = db.execute('SELECT COUNT(*) FROM entry_terms').fetchone()[0] if 'entry_terms' in names else None
        mark = db.execute('SELECT value FROM meta WHERE key=?', (SCHEMA_KEY,)).fetchone() if 'meta' in names else None
        places = db.execute('SELECT COUNT(*) FROM workplaces').fetchone()[0] if 'workplaces' in names else 0
        return {'workplaces_category': categories, 'clientes': places, 'entry_terms': terms, 'schema_clientes': mark[0] if mark else None}
    finally:
        db.close()


def migrated(schema):
    return schema['workplaces_category'] is not None or schema['entry_terms'] is not None


def migration_problems(before, after, schema_before, schema_after):
    """O que a migração não podia ter feito. Lista vazia quando está tudo certo.

    - tabelas financeiras idênticas, com ``workplaces`` pelas colunas da 3.4.0 e ``entry_terms`` ausente contando como vazia;
    - ``workplaces.category`` criada, com todo cliente que já existia como freelance (ou com o tipo que já tinha);
    - ``entry_terms`` criada e vazia (ou igual à de antes, numa base já migrada);
    - a marca ``schema_clientes`` em ``meta``.
    """
    problems = []
    changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
    if changed:
        problems.append('tabelas financeiras mudaram: ' + ', '.join(changed))
    categories = schema_after['workplaces_category']
    if categories is None:
        problems.append('a coluna workplaces.category não foi criada')
    elif schema_before['workplaces_category'] is None:
        if categories != ({'freelance': schema_after['clientes']} if schema_after['clientes'] else {}):
            problems.append('clientes existentes não ficaram todos como freelance: ' + json.dumps(categories, ensure_ascii=False))
    elif categories != schema_before['workplaces_category']:
        problems.append('o tipo dos clientes mudou: ' + json.dumps(categories, ensure_ascii=False))
    if schema_after['entry_terms'] is None:
        problems.append('a tabela entry_terms não foi criada')
    elif schema_after['entry_terms'] != (schema_before['entry_terms'] or 0):
        problems.append(f"entry_terms ganhou {schema_after['entry_terms'] - (schema_before['entry_terms'] or 0)} linha(s) na migração")
    if schema_after['schema_clientes'] != '1':
        problems.append('a marca schema_clientes não foi gravada em meta')
    return problems


def auxiliary_counts(path):
    """Linhas das tabelas auxiliares, que a migração pode mudar (agenda reconciliada, histórico de ações, meta)."""
    db = _read_only(path)
    try:
        names = table_names(db)
        return {table: db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in ('agenda', 'action_events', 'meta', 'messages', 'proposals') if table in names}
    finally:
        db.close()
