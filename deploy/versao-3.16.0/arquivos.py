"""Lista explícita do pacote 3.16.0 e regras comuns aos scripts de publicação. Só biblioteca padrão (Python 3.9+).

A 3.16.0 (Rei 3: cadastro pelo Rei, nomes que o Rei conhece, salário guardado, pagamentos do dia, Visão atual, local sem
trabalho recente e o resto das decisões D1 a D13 de 30/12/2026 e D14 de 31/12/2026) parte da 3.15.0 publicada (merge dd89b60, 30/12/2026) e NÃO
muda o esquema de nenhum banco: nenhuma migração em data/metas.sqlite3 (esquema da 3.7.0, com ``entry_details``,
``client_agreements`` e a marca ``schema_trabalhos``) e nenhuma mudança em data/access.sqlite3, que já tem as tabelas da
3.10.0 e o usuário 1 (da 3.10.1 à 3.15.0 ninguém mexeu no acesso). As escritas novas são linhas na tabela ``meta`` que já
existe, autorizadas pelo dono (D1 e D13 da Rei 3) e gravadas só pelo uso do app: ``rei_payday:base:AAAA-MM-DD:HH``
(``INSERT OR IGNORE`` no /api/rei-payday ou no /api/day-open depois das 19h; depois, só o campo ``seen_at``),
``rei_alias:base:``, ``salary_source:base:``, ``rei_record:base:AAAA-MM``, ``created_workplace_card:base:`` e
``rei_place_off:base:`` (só acréscimo; remover grava ``removed_at``, nunca DELETE). As da Rei 2 (``rei_initiative:``,
``rei_missed_shown:`` e ``rei_reminders``) e a da 3.14.0 (``rei_celebrated:``) continuam; ``rei_initiative:`` ganha o campo
``place_key`` quando o lembrete é de local sem trabalho recente. Nas tabelas que já existem, só pelo uso do app: proposta do
tipo ``workplace``, linhas de ``workplaces`` e ``client_agreements`` no Confirmar do cartão de cadastro e as entidades
``workplace_new`` e ``salary_new`` em ``action_events`` (o Desfazer de 10 s do cadastro apaga a empresa e o acordo que aquele
cartão acabou de criar, se nada os usa: exceção autorizada na D1). A abertura da base nunca grava nada disso e o instalador
não grava nada. As conferências daqui exigem exatamente isso: depois da abertura pela 3.16.0, o esquema inteiro idêntico, as
tabelas financeiras idênticas, nenhum arquivo novo em ``data/backups`` e o acesso sem nenhuma diferença de esquema, de
usuário ou de vínculo.

A lista é a da 3.15.0 (57 arquivos) mais os 4 módulos novos que o servidor carrega (``NEW_FILES``): ``rei_cadastro.py``,
``rei_names.py``, ``rei_habits.py`` e ``rei_voice.py`` (importados por ``chat_rules.py``, ``domain.py`` e ``rei_messages.py``).
Nenhum arquivo novo em ``static/``. ``LEFT_BEHIND`` vazio. A reversão é só do código: devolve os 57 arquivos da 3.15.0 e
remove os 4 novos. As funções do acesso vêm da 3.10.0 sem mudança: o instalador as usa só para conferir (nada é gravado no
acesso).
``tests/test_deploy_3160.py`` exige que a lista cubra todo módulo carregado a partir de ``wsgi.py`` e todo arquivo que o
servidor entrega, e que seja exatamente a lista da 3.15.0 publicada mais ``NEW_FILES``.
"""
import hashlib
import hmac
import json
import sqlite3
from pathlib import Path, PurePosixPath

VERSION = '3.16.0'
PREVIOUS = '3.15.0'

# Código que a aplicação carrega na hospedagem: o da 3.15.0 mais os quatro módulos da Rei 3. Ferramentas de instalação inicial
# (setup_cloud.py, configure_ai.py), recursos privados, dados, configuração, segredos, testes e CI ficam de fora de propósito.
PYTHON_FILES = (
    'wsgi.py', 'cloud_app.py', 'server.py', 'domain.py', 'operations.py', 'calculations.py',
    'chat_rules.py', 'general_goals.py', 'monthly_goals.py', 'ai_agent.py', 'clients.py', 'earnings.py', 'xlsx.py',
    'access_users.py', 'rei_events.py', 'rei_state.py', 'rei_messages.py', 'rei_initiatives.py', 'rei_language.py',
    'rei_cadastro.py', 'rei_names.py', 'rei_habits.py', 'rei_voice.py',
)
STATIC_FILES = tuple('static/' + name for name in (
    'analysis.js', 'app.js', 'assistant.js', 'central.js', 'cloud.css', 'cloud.js', 'display-mode.css', 'display-mode.js',
    'earnings.css', 'earnings.js', 'emotion.js', 'entrar.html', 'experience.css', 'experience.js', 'general.js', 'index.html',
    'insights.js', 'landing.css', 'landing.html', 'landing.js', 'lion-mark.webp', 'lion-real.png', 'login.js', 'monthly.js',
    'presentation.js', 'rei.webp', 'style.css', 'tokens.css', 'work.js',
    'demo/agenda.webp', 'demo/inicio.webp', 'demo/registros.webp',
    'celebration.js', 'vendor/canvas-confetti-1.9.4.js', 'vendor/canvas-confetti-LICENSE.txt',
    'rei-sync.js', 'rei-screens.js', 'rei-screens.css',
))
FILES = PYTHON_FILES + STATIC_FILES
# Novos em relação à 3.15.0 (Rei 3): a reversão os remove.
NEW_FILES = ('rei_cadastro.py', 'rei_names.py', 'rei_habits.py', 'rei_voice.py')
LEFT_BEHIND = ()  # nenhum arquivo da 3.15.0 fica de fora
# Scripts que vão no pacote (pasta scripts/ do zip) e de onde vêm no repositório: só instalação e reversão. Sem migração e
# sem mudança no acesso, não há script de console. O instalador recusa um pacote com qualquer script fora desta lista.
SCRIPT_SOURCES = {
    'arquivos.py': 'deploy/versao-3.16.0/arquivos.py',
    'instalar.py': 'deploy/versao-3.16.0/instalar.py',
    'reverter.py': 'deploy/versao-3.16.0/reverter.py',
}
SCRIPTS = tuple(SCRIPT_SOURCES)
# Os que a reversão usa (reverter.py importa os outros dois). O instalador grava uma cópia deles na pasta do backup, para a
# volta não depender da pasta onde o pacote foi extraído.
REVERT_SCRIPTS = ('arquivos.py', 'instalar.py', 'reverter.py')

# Nada disso pode entrar no pacote nem ser escrito pelo instalador.
FORBIDDEN_PREFIXES = ('data/', 'tests/', '.github/', 'deploy/', 'scripts/', 'resources/', '.git')
FORBIDDEN_NAMES = {'config.json', 'config.example.json', 'owner-auth.json', 'openai-private.json', 'deployment.json'}

# Tabelas que guardam dinheiro ou o que o sustenta, comparadas por todas as colunas: as da 3.7.0, inclusive as duas que a
# migração dela criou (colunas exatamente as de earnings.py). Da 3.8.0 à 3.16.0 elas já existem e não podem mudar.
PREVIOUS_TABLES = {
    'entry_details': ('entry_id', 'service', 'minutes', 'request_key', 'created_at', 'previous'),
    'client_agreements': ('workplace_id', 'payment_days', 'notes', 'updated_at'),
}
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'job_dates', 'payment_checks', 'shifts', 'tickets', 'shift_settlements',
                    'ticket_cancellations', 'workplaces', 'entry_terms') + tuple(PREVIOUS_TABLES)
# Marcas das migrações que a base no ar (3.15.0, no esquema da 3.7.0) já tem: a da 3.5.0 e a da 3.7.0.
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
    """O que impede instalar sobre esta base: ela precisa estar no esquema da 3.7.0, que é o da 3.15.0 publicada (nem a 3.8.0,
    nem a 3.9.0, nem a 3.10.0, nem a 3.10.1, nem a 3.11.0, nem a 3.12.0, nem a 3.13.0, nem a 3.13.1, nem a 3.14.0, nem a 3.15.0 tiveram migração): o da 3.5.0, com clientes migrados, mais as tabelas e a marca da migração da 3.7.0. Lista vazia quando está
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
    """O que a abertura da base pela 3.16.0 não podia ter feito. Lista vazia quando está tudo certo.

    - tabelas financeiras idênticas (todas as colunas), inclusive entry_details e client_agreements;
    - esquema idêntico (mesmas tabelas, colunas, índices, gatilhos e visões, pelo SQL): a 3.16.0 não tem migração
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

# Tabelas da 3.9.0: o esquema delas não muda (INSERT posicional na 3.9.0).
ACCESS_OLD_TABLES = ('sessions', 'attempts', 'checking', 'devices')
# Acréscimos declarados em mudancas_aprovadas.json (acesso.tabela_nova, acesso.indice_novo), criados por
# criar_usuario_dono.py antes do instalador. Os índices automáticos do SQLite (UNIQUE e PRIMARY KEY) vêm com as tabelas.
ACCESS_NEW_TABLES = ('users', 'session_users', 'device_users')
ACCESS_NEW_INDEXES = ('session_users_user',)
LINKS = {'sessions': ('session_users', 'session_digest'), 'devices': ('device_users', 'device_digest')}
OWNER_ID = 1
ACTIVE = 'ativo'
# Arquivos que os scripts de console gravam em data/backups.
USER_BACKUP_PREFIX = 'antes-usuarios-'
USER_RECEIPT_PREFIXES = ('recibo-usuarios-', 'recibo-correcao-email-')
SUMS = 'SHA256SUMS'
END_TO_END_OK = 'ok'
PENDING = 'pendente'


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
    quando está certo: nada do que existia some ou muda, as quatro tabelas da 3.9.0 com o mesmo SQL, e só os acréscimos
    declarados (as três tabelas e o índice) existem além delas."""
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


def mask(email):
    """Máscara do e-mail (primeira letra, *** e o domínio), a mesma do recibo dos scripts de console."""
    local, domain = str(email).split('@', 1)
    return local[:1] + '***@' + domain


def email_fingerprint(salt, email):
    """Impressão do e-mail, a mesma do recibo dos scripts de console (``impressao_email``): HMAC-SHA256 do e-mail com o sal de
    owner-auth.json (hex) como chave. Compara o recibo com users.email sem que o recibo revele o e-mail."""
    return hmac.new(bytes.fromhex(str(salt)), str(email).encode('ascii'), hashlib.sha256).hexdigest()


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
        return ['o acesso não tem as tabelas da ' + VERSION + ' (' + ', '.join(missing) + ')'], None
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


def unlinked(db, now):
    """Sessões e aparelhos vigentes sem vínculo: {'sessions': n, 'devices': m}."""
    return {table: db.execute(f'SELECT COUNT(*) FROM {table} t LEFT JOIN {links} v ON v.{column}=t.digest '
                              f'WHERE t.expires>? AND v.{column} IS NULL', (now,)).fetchone()[0]
            for table, (links, column) in LINKS.items()}


def wrong_links(db):
    """Vínculos que não apontam para o usuário 1 (a trava até a #77)."""
    return sum(db.execute(f'SELECT COUNT(*) FROM {links} WHERE user_id!=?', (OWNER_ID,)).fetchone()[0] for links, _ in LINKS.values())


def users_digest(row):
    """sha256 da linha do usuário 1, para comparar sem guardar e-mail nem hash no marcador da instalação."""
    return sha256(json.dumps(list(row), ensure_ascii=False, default=repr).encode())


def _registered(path):
    """sha256 de ``path`` registrado no SHA256SUMS da pasta dele, ou None."""
    try:
        lines = (path.parent / SUMS).read_text().splitlines()
    except OSError:
        return None
    found = [line.split('  ', 1)[0] for line in lines if line.endswith('  ' + path.name)]
    return found[-1] if found else None


def _intact(path):
    try:
        db = _read_only(path)
        try:
            return db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        finally:
            db.close()
    except sqlite3.Error:
        return False


def owner_receipt_problems(data, root, email):
    """O que falta do criar_usuario_dono.py em ``data/backups``. Devolve (problemas, {'backup': nome, 'recibo': nome}).

    - pelo menos um ``antes-usuarios-*.sqlite3`` com o sha256 registrado em SHA256SUMS e PRAGMA integrity_check ok;
    - o recibo MAIS RECENTE dos scripts de console (``recibo-usuarios-*`` ou ``recibo-correcao-email-*``) da 3.10.0, desta
      pasta da aplicação, com a conferência estrutural e a de ponta a ponta ok, owner-auth.json inalterado, a máscara do
      e-mail igual à do usuário 1 gravado agora e a impressão do e-mail (HMAC-SHA256 com o sal de owner-auth.json) igual à
      do users.email gravado agora (a máscara sozinha não distingue pessoa@ de pesoa@). Uma execução mais nova reprovada ou
      pendente (interrompida entre o COMMIT e a conferência de ponta a ponta) invalida uma antiga aprovada. Recibo sem a
      impressão (dos scripts de antes dela) é recusado: basta rodar o script de novo."""
    folder = Path(data) / 'backups'
    problems, info = [], {'backup': None, 'recibo': None}
    backups = sorted(folder.glob(USER_BACKUP_PREFIX + '*.sqlite3')) if folder.is_dir() else []
    sound = [path for path in backups if path.is_file() and not path.is_symlink() and _registered(path) == sha256(path.read_bytes())
             and _intact(path)]
    if sound:
        info['backup'] = sound[-1].name
    else:
        problems.append('falta o backup ' + USER_BACKUP_PREFIX + '*.sqlite3 íntegro (com o sha256 em ' + SUMS + ')')
    receipts = []
    for prefix in USER_RECEIPT_PREFIXES:
        for path in (folder.glob(prefix + '*.json') if folder.is_dir() else []):
            try:
                content = json.loads(path.read_text())
                stamp = str(content['data_utc'])
            except (OSError, ValueError, KeyError, TypeError):
                problems.append('recibo ilegível: ' + path.name)
                continue
            receipts.append((stamp, path.name, content))
    if not receipts:
        problems.append('nenhum recibo de criar_usuario_dono.py')
        return problems, info
    stamp, name, latest = max(receipts, key=lambda item: (item[0], item[1]))
    info['recibo'] = name
    try:
        same_root = Path(str(latest.get('raiz'))).resolve() == Path(root).resolve()
    except (OSError, RuntimeError):
        same_root = False
    pending = PENDING in (latest.get('conferencia_estrutural'), latest.get('conferencia_ponta_a_ponta'))
    if pending:
        problems.append('o recibo mais recente está pendente: a última execução do script parou depois de gravar e antes da '
                        'conferência de ponta a ponta')
    fingerprint = latest.get('email_impressao')
    credentials, _ = owner_credentials(data)
    if not isinstance(fingerprint, str) or len(fingerprint) != 64:
        problems.append('o recibo mais recente não tem a impressão do e-mail (é de uma versão anterior do script): rode o script '
                        'de novo para gravar um recibo novo')
        same_email = None
    else:
        try:
            same_email = (email is not None and credentials is not None
                          and hmac.compare_digest(fingerprint, email_fingerprint(credentials['salt'], email)))
        except (ValueError, TypeError, UnicodeError):
            same_email = False
    checks = (
        (latest.get('versao') == VERSION, 'o recibo mais recente não é da ' + VERSION),
        (same_root, 'o recibo mais recente é de outra pasta da aplicação'),
        (pending or latest.get('conferencia_estrutural') == END_TO_END_OK, 'o recibo mais recente não tem a conferência estrutural ok'),
        (pending or latest.get('conferencia_ponta_a_ponta') == END_TO_END_OK,
         'o recibo mais recente não tem a conferência de ponta a ponta ok'),
        (pending or latest.get('owner_auth_inalterado') is True, 'o recibo mais recente não confirma owner-auth.json inalterado'),
        (email is not None and latest.get('email_mascara') == mask(email), 'o e-mail do recibo mais recente não é o do usuário 1 gravado'),
        (same_email is not False, 'a impressão do e-mail do recibo mais recente não é a do e-mail do usuário 1 gravado'),
    )
    problems += [message for ok, message in checks if not ok]
    return problems, info
