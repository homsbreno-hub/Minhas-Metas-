"""Lista explícita do pacote 3.4.0 e regras comuns aos scripts de publicação. Só biblioteca padrão (Python 3.9+)."""
import hashlib
import json
import sqlite3
from pathlib import PurePosixPath

VERSION = '3.4.0'

# Código que a aplicação carrega na hospedagem. Ferramentas de instalação inicial (setup_cloud.py, configure_ai.py),
# recursos privados, dados, configuração, segredos, testes e CI ficam de fora de propósito.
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
SCRIPTS = ('arquivos.py', 'instalar.py', 'reverter.py')

# Nada disso pode entrar no pacote nem ser escrito pelo instalador.
FORBIDDEN_PREFIXES = ('data/', 'tests/', '.github/', 'deploy/', 'scripts/', 'resources/', '.git')
FORBIDDEN_NAMES = {'config.json', 'config.example.json', 'owner-auth.json', 'openai-private.json', 'deployment.json'}

# Tabelas que guardam dinheiro ou o que o sustenta. A instalação não pode mudar nenhuma delas.
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'job_dates', 'payment_checks', 'shifts', 'tickets', 'shift_settlements',
                    'ticket_cancellations', 'workplaces')


def safe_path(name):
    """Caminho relativo de código, sem subir pastas e fora de dados, configuração, testes e segredos."""
    path = PurePosixPath(name)
    if not name or path.is_absolute() or '..' in path.parts or '\\' in name or name != str(path):
        return False
    if name.startswith(FORBIDDEN_PREFIXES) or path.name in FORBIDDEN_NAMES or path.name.startswith('.'):
        return False
    return (len(path.parts) == 1 and path.suffix == '.py') or path.parts[0] == 'static'


assert all(safe_path(name) for name in FILES) and len(set(FILES)) == len(FILES)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def table_names(db):
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def financial_summary(path):
    """Contagens, somas e um hash do conteúdo das tabelas financeiras, lidos só para conferência (modo somente leitura).

    Tabela ausente conta como vazia: numa base antiga, a migração pode criá-la vazia sem mudar nenhum valor.
    """
    db = sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True)  # fechada no finally
    try:
        names = table_names(db)
        result = {}
        for table in FINANCIAL_TABLES:
            if table not in names:
                result[table] = {'linhas': 0, 'hash': sha256(b'')}
                continue
            columns = [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]
            digest = hashlib.sha256()
            for row in db.execute(f'SELECT * FROM "{table}" ORDER BY {", ".join(chr(34) + c + chr(34) for c in columns)}'):
                digest.update(json.dumps(list(row), ensure_ascii=False, default=str).encode())
                digest.update(b'\n')
            item = {'linhas': db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0], 'hash': digest.hexdigest()}
            for column in ('amount_cents', 'total_cents'):
                if column in columns and item['linhas']:  # vazia fica igual a ausente: a migração pode criá-la vazia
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


def auxiliary_counts(path):
    """Linhas das tabelas auxiliares, que a migração pode mudar (agenda reconciliada, histórico de ações)."""
    db = sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True)
    try:
        names = table_names(db)
        return {table: db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in ('agenda', 'action_events', 'meta', 'messages', 'proposals') if table in names}
    finally:
        db.close()
