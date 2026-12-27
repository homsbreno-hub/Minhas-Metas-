"""Lista explícita do pacote 3.9.0 e regras comuns aos scripts de publicação. Só biblioteca padrão (Python 3.9+).

A 3.9.0 (limpeza da issue #16) parte da 3.8.0 publicada e NÃO muda o banco: nenhuma migração, nenhuma tabela, coluna,
índice, gatilho ou marca nova, nenhum backup automático ao abrir. A 3.8.0 também não tinha migração, então a base no ar
continua no esquema da 3.7.0 (com as tabelas ``entry_details`` e ``client_agreements`` e a marca ``schema_trabalhos``). As
conferências daqui exigem exatamente isso e, depois da abertura pela 3.9.0, o esquema inteiro idêntico, as tabelas
financeiras idênticas e nenhum arquivo novo em ``data/backups``.

A reversão é só do código, como na 3.8.0: o banco não muda nem na instalação nem na volta.

Diferença desta versão: a lista é MENOR que a da 3.8.0. A consulta pública avulsa saiu (decisão do dono de 27/12/2026):
``public_server.py``, ``static/public.js`` e ``static/public.css`` não estão mais no repositório nem no pacote
(``LEFT_BEHIND``). O instalador não apaga nada na hospedagem: os três ficam na pasta, como estavam, sem ninguém que os
importe ou sirva na 3.9.0 (ver ROTEIRO.md, decisão 1). A reversão confere e, se preciso, devolve também esses três ao
conteúdo da 3.8.0, a partir do backup do código, para o código no ar voltar a ser exatamente o da 3.8.0.

Para incluir um arquivo: acrescente-o em ``PYTHON_FILES`` ou ``STATIC_FILES`` e, se ele não existir na 3.8.0, também em
``NEW_FILES``. Para tirar um arquivo da lista publicada: tire-o daqui e ponha-o em ``LEFT_BEHIND``. Arquivo existente que
muda não precisa de nada: o pacote leva sempre a lista inteira, tirada do commit. ``tests/test_deploy_390.py`` exige que a
lista cubra todo módulo carregado a partir de ``wsgi.py`` e todo arquivo que o servidor entrega, e que lista mais
``LEFT_BEHIND`` seja exatamente a lista da 3.8.0 publicada.
"""
import hashlib
import json
import sqlite3
from pathlib import PurePosixPath

VERSION = '3.9.0'
PREVIOUS = '3.8.0'

# Código que a aplicação carrega na hospedagem: o da 3.8.0 sem a consulta pública. Ferramentas de instalação inicial
# (setup_cloud.py, configure_ai.py), recursos privados, dados, configuração, segredos, testes e CI ficam de fora de propósito.
PYTHON_FILES = (
    'wsgi.py', 'cloud_app.py', 'server.py', 'domain.py', 'operations.py', 'calculations.py',
    'chat_rules.py', 'general_goals.py', 'monthly_goals.py', 'ai_agent.py', 'clients.py', 'earnings.py', 'xlsx.py',
)
STATIC_FILES = tuple('static/' + name for name in (
    'analysis.js', 'app.js', 'assistant.js', 'central.js', 'cloud.css', 'cloud.js', 'display-mode.css', 'display-mode.js',
    'earnings.css', 'earnings.js', 'emotion.js', 'entrar.html', 'experience.css', 'experience.js', 'general.js', 'index.html',
    'insights.js', 'landing.css', 'landing.html', 'landing.js', 'lion-mark.webp', 'lion-real.png', 'login.js', 'monthly.js',
    'presentation.js', 'style.css', 'tokens.css', 'work.js',
    'demo/agenda.webp', 'demo/inicio.webp', 'demo/registros.webp',
))
FILES = PYTHON_FILES + STATIC_FILES
NEW_FILES = ()  # nenhum arquivo novo em relação à 3.8.0: a reversão não remove nada
# Arquivos do pacote 3.8.0 publicado que a 3.9.0 não leva (consulta pública, limpeza da #16). A instalação não os toca: ficam na
# hospedagem com o conteúdo da 3.8.0, sem uso. A reversão os confere (e devolve, se faltarem) pelo backup do código.
LEFT_BEHIND = ('public_server.py', 'static/public.css', 'static/public.js')
# Scripts que vão no pacote (pasta scripts/ do zip) e de onde vêm no repositório. Sem migração, não há backup manual nem
# conferência de migração próprios. O instalador recusa um pacote com qualquer script fora desta lista.
SCRIPT_SOURCES = {
    'arquivos.py': 'deploy/versao-3.9.0/arquivos.py',
    'instalar.py': 'deploy/versao-3.9.0/instalar.py',
    'reverter.py': 'deploy/versao-3.9.0/reverter.py',
}
SCRIPTS = tuple(SCRIPT_SOURCES)
# Os que a reversão usa (reverter.py importa os outros dois). O instalador grava uma cópia deles na pasta do backup, para a
# volta não depender da pasta onde o pacote foi extraído.
REVERT_SCRIPTS = ('arquivos.py', 'instalar.py', 'reverter.py')

# Nada disso pode entrar no pacote nem ser escrito pelo instalador.
FORBIDDEN_PREFIXES = ('data/', 'tests/', '.github/', 'deploy/', 'scripts/', 'resources/', '.git')
FORBIDDEN_NAMES = {'config.json', 'config.example.json', 'owner-auth.json', 'openai-private.json', 'deployment.json'}

# Tabelas que guardam dinheiro ou o que o sustenta, comparadas por todas as colunas: as da 3.7.0, inclusive as duas que a
# migração dela criou (colunas exatamente as de earnings.py). Na 3.8.0 e na 3.9.0 elas já existem e não podem mudar.
PREVIOUS_TABLES = {
    'entry_details': ('entry_id', 'service', 'minutes', 'request_key', 'created_at', 'previous'),
    'client_agreements': ('workplace_id', 'payment_days', 'notes', 'updated_at'),
}
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'job_dates', 'payment_checks', 'shifts', 'tickets', 'shift_settlements',
                    'ticket_cancellations', 'workplaces', 'entry_terms') + tuple(PREVIOUS_TABLES)
# Marcas das migrações que a base no ar (3.8.0, no esquema da 3.7.0) já tem: a da 3.5.0 e a da 3.7.0.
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
    """O que impede instalar sobre esta base: ela precisa estar no esquema da 3.7.0, que é o da 3.8.0 publicada (a 3.8.0 não
    teve migração): o da 3.5.0, com clientes migrados, mais as tabelas e a marca da migração da 3.7.0. Lista vazia quando está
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
    """O que a abertura da base pela 3.9.0 não podia ter feito. Lista vazia quando está tudo certo.

    - tabelas financeiras idênticas (todas as colunas), inclusive entry_details e client_agreements;
    - esquema idêntico (mesmas tabelas, colunas, índices, gatilhos e visões, pelo SQL): a 3.9.0 não tem migração;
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
