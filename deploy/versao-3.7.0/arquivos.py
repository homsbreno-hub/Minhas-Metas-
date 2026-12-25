"""Lista explícita do pacote 3.7.0 e regras comuns aos scripts de publicação. Só biblioteca padrão (Python 3.9+).

A 3.7.0 (issue #29, Meus trabalhos e ganhos) parte da 3.6.0 publicada e traz uma migração de banco pequena: só as tabelas
novas ``entry_details`` e ``client_agreements``, a marca ``schema_trabalhos`` em ``meta`` e, antes, o backup
``data/backups/antes-trabalhos-*.sqlite3``. As conferências daqui exigem exatamente isso: todo objeto que já existia no
esquema fica idêntico, as tabelas financeiras ficam idênticas e as duas tabelas novas saem vazias da migração.

O código da 3.6.0 abre a base migrada sem erro e ignora as duas tabelas (``tests/test_deploy_370.py`` confere de verdade).
Por isso a reversão é só do código: o esquema fica, e uma nova instalação da 3.7.0 o reaproveita sem nova migração.

Para incluir um arquivo: acrescente-o em ``PYTHON_FILES`` ou ``STATIC_FILES`` e, se ele não existir na 3.6.0, também em
``NEW_FILES``. Arquivo existente que muda não precisa de nada: o pacote leva sempre a lista inteira, tirada do commit.
``tests/test_deploy_370.py`` exige que a lista cubra todo módulo carregado a partir de ``wsgi.py`` e todo arquivo que o
servidor entrega.
"""
import hashlib
import json
import sqlite3
from pathlib import PurePosixPath

VERSION = '3.7.0'
PREVIOUS = '3.6.0'

# Código que a aplicação carrega na hospedagem: o da 3.6.0 mais earnings.py, xlsx.py e a interface da área nova.
# Ferramentas de instalação inicial (setup_cloud.py, configure_ai.py), recursos privados, dados, configuração, segredos,
# testes e CI ficam de fora de propósito.
PYTHON_FILES = (
    'wsgi.py', 'cloud_app.py', 'server.py', 'public_server.py', 'domain.py', 'operations.py', 'calculations.py',
    'chat_rules.py', 'general_goals.py', 'monthly_goals.py', 'ai_agent.py', 'clients.py', 'earnings.py', 'xlsx.py',
)
STATIC_FILES = tuple('static/' + name for name in (
    'analysis.js', 'app.js', 'assistant.js', 'central.js', 'cloud.css', 'cloud.js', 'display-mode.css', 'display-mode.js',
    'earnings.css', 'earnings.js', 'emotion.js', 'entrar.html', 'experience.css', 'experience.js', 'general.js', 'index.html',
    'insights.js', 'landing.css', 'landing.html', 'landing.js', 'lion-mark.webp', 'lion-real.png', 'login.js', 'monthly.js',
    'presentation.js', 'public.css', 'public.js', 'style.css', 'tokens.css', 'work.js',
    'demo/agenda.webp', 'demo/inicio.webp', 'demo/registros.webp',
))
FILES = PYTHON_FILES + STATIC_FILES
NEW_FILES = ('earnings.py', 'xlsx.py', 'static/earnings.css', 'static/earnings.js')  # não existem na 3.6.0: a reversão os remove
# Scripts que vão no pacote (pasta scripts/ do zip) e de onde vêm no repositório. A reversão é só do código: o código da
# 3.6.0 abre a base migrada, então não há script de reversão do esquema. backup_antes_370.py (backup manual extra) e
# conferir_depois_370.py (conferência só leitura depois do Reload) são os do plano aprovado (PLANO-MIGRACAO.md). O
# instalador recusa um pacote com qualquer script fora desta lista.
SCRIPT_SOURCES = {
    'arquivos.py': 'deploy/versao-3.7.0/arquivos.py',
    'instalar.py': 'deploy/versao-3.7.0/instalar.py',
    'reverter.py': 'deploy/versao-3.7.0/reverter.py',
    'backup_antes_370.py': 'deploy/versao-3.7.0/backup_antes_370.py',
    'conferir_depois_370.py': 'deploy/versao-3.7.0/conferir_depois_370.py',
}
SCRIPTS = tuple(SCRIPT_SOURCES)
# Os que a reversão usa (reverter.py importa os outros dois). O instalador grava uma cópia deles na pasta do backup, para a
# volta não depender da pasta onde o pacote foi extraído.
REVERT_SCRIPTS = ('arquivos.py', 'instalar.py', 'reverter.py')

# Nada disso pode entrar no pacote nem ser escrito pelo instalador.
FORBIDDEN_PREFIXES = ('data/', 'tests/', '.github/', 'deploy/', 'scripts/', 'resources/', '.git')
FORBIDDEN_NAMES = {'config.json', 'config.example.json', 'owner-auth.json', 'openai-private.json', 'deployment.json'}

# Tabelas que guardam dinheiro ou o que o sustenta, comparadas por todas as colunas. As duas últimas são as da migração da
# 3.7.0 (colunas exatamente as de earnings.py): ausente conta como vazia, então a migração (que as cria vazias) não muda o
# resumo, e qualquer linha nelas, sim.
NEW_TABLES = {
    'entry_details': ('entry_id', 'service', 'minutes', 'request_key', 'created_at', 'previous'),
    'client_agreements': ('workplace_id', 'payment_days', 'notes', 'updated_at'),
}
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'job_dates', 'payment_checks', 'shifts', 'tickets', 'shift_settlements',
                    'ticket_cancellations', 'workplaces', 'entry_terms') + tuple(NEW_TABLES)
MIGRATION_BACKUP_PREFIX = 'antes-trabalhos-'
SCHEMA_KEY = 'schema_trabalhos'  # marca da migração da 3.7.0
PREVIOUS_SCHEMA_KEY = 'schema_clientes'  # marca da migração da 3.5.0, que a base no ar (3.6.0) já tem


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
                # Tabela nova da 3.7.0 ainda não criada: o mesmo resumo de uma tabela vazia.
                result[table] = {'linhas': 0, 'hash': sha256(b'')} if table in NEW_TABLES else {'ausente': True}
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
    """Esquema inteiro do banco (tabelas, índices e gatilhos, pelo SQL de criação), o estado das tabelas da 3.7.0 e as marcas
    das migrações da 3.5.0 e da 3.7.0."""
    db = _read_only(path)
    try:
        rows = db.execute("SELECT type,name,tbl_name,COALESCE(sql,'') FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' "
                          'ORDER BY type,name').fetchall()
        names = {row[1] for row in rows if row[0] == 'table'}
        columns = {row[1] for row in db.execute('PRAGMA table_info("workplaces")')} if 'workplaces' in names else set()
        marks = dict(db.execute('SELECT key,value FROM meta WHERE key IN (?,?)', (PREVIOUS_SCHEMA_KEY, SCHEMA_KEY)).fetchall()) if 'meta' in names else {}
        new_tables = {table: [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')] if table in names else None for table in NEW_TABLES}
        return {'hash': sha256(json.dumps(rows, ensure_ascii=False).encode()), 'tabelas': sorted(names),
                'objetos': {row[1]: [row[0], row[2], row[3]] for row in rows},
                'indices': sum(1 for row in rows if row[0] == 'index'),
                'workplaces_category': 'category' in columns, 'entry_terms': 'entry_terms' in names,
                PREVIOUS_SCHEMA_KEY: marks.get(PREVIOUS_SCHEMA_KEY), 'tabelas_novas': new_tables, SCHEMA_KEY: marks.get(SCHEMA_KEY)}
    finally:
        db.close()


def migrated(schema):
    """A base já tem as tabelas da 3.7.0 (instalada antes e revertida só no código, por exemplo)."""
    return all(columns is not None for columns in schema['tabelas_novas'].values())


def schema_360_problems(schema):
    """O que impede instalar sobre esta base: ela precisa estar no esquema da 3.6.0 publicada (o da 3.5.0, com clientes
    migrados) e, se já tiver as tabelas da 3.7.0, tê-las inteiras e com a marca. Lista vazia quando está certo."""
    problems = []
    if not schema['workplaces_category']:
        problems.append('falta a coluna workplaces.category')
    if not schema['entry_terms']:
        problems.append('falta a tabela entry_terms')
    if schema[PREVIOUS_SCHEMA_KEY] != '1':
        problems.append('falta a marca schema_clientes em meta')
    present = [table for table, columns in schema['tabelas_novas'].items() if columns is not None]
    if present and (not migrated(schema) or schema[SCHEMA_KEY] != '1'):
        problems.append('migração da 3.7.0 pela metade (tabelas: ' + (', '.join(present)) + f'; marca {SCHEMA_KEY}: '
                        + (schema[SCHEMA_KEY] or 'ausente') + ')')
    elif not present and schema[SCHEMA_KEY] is not None:
        problems.append(f'a marca {SCHEMA_KEY} está em meta sem as tabelas da 3.7.0')
    for table, columns in schema['tabelas_novas'].items():
        if columns is not None and list(columns) != list(NEW_TABLES[table]):
            problems.append(f'a tabela {table} tem colunas inesperadas: ' + ', '.join(columns))
    return problems


def migration_problems(before, after, schema_before, schema_after):
    """O que a abertura da base pela 3.7.0 não podia ter feito. Lista vazia quando está tudo certo.

    - tabelas financeiras idênticas (todas as colunas), com as duas tabelas novas vazias (ausente conta como vazia);
    - todo objeto que já existia no esquema (tabela, índice, gatilho) com o mesmo SQL, nenhum removido;
    - objetos novos só as duas tabelas da 3.7.0, com as colunas esperadas, numa base ainda não migrada; numa base já migrada,
      esquema inteiro idêntico;
    - as marcas ``schema_clientes`` e ``schema_trabalhos`` em ``meta``.
    A conferência do backup da migração (um ``antes-trabalhos-*`` numa base não migrada, nenhum numa já migrada) é do instalador.
    """
    problems = []
    changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
    if changed:
        problems.append('tabelas financeiras mudaram: ' + ', '.join(changed))
    old, new = schema_before['objetos'], schema_after['objetos']
    removed = sorted(set(old) - set(new))
    if removed:
        problems.append('objetos removidos do esquema: ' + ', '.join(removed))
    altered = sorted(name for name in set(old) & set(new) if old[name] != new[name])
    if altered:
        problems.append('objetos do esquema alterados: ' + ', '.join(altered))
    expected = set() if migrated(schema_before) else set(NEW_TABLES)
    unexpected = sorted(set(new) - set(old) - expected)
    if unexpected:
        problems.append('objetos novos inesperados no esquema: ' + ', '.join(unexpected))
    for table, columns in NEW_TABLES.items():
        found = schema_after['tabelas_novas'][table]
        if found is None:
            problems.append(f'a tabela {table} não foi criada')
        elif list(found) != list(columns):
            problems.append(f'a tabela {table} tem colunas inesperadas: ' + ', '.join(found))
    if schema_after[SCHEMA_KEY] != '1':
        problems.append(f'a marca {SCHEMA_KEY} não foi gravada em meta')
    if schema_after[PREVIOUS_SCHEMA_KEY] != '1':
        problems.append(f'a marca {PREVIOUS_SCHEMA_KEY} sumiu de meta')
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
