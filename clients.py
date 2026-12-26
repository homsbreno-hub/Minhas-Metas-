"""Clientes de freelance e projeto: tipo, forma de pagamento e condições de cada lançamento novo.

O cadastro de clientes é a própria tabela ``workplaces``, que já liga turnos, agenda e locais criados pelo chat.
Ela ganha a coluna ``category`` (freelance ou projeto). As condições de cada lançamento NOVO de freelance ou
projeto (cliente, forma de pagamento, valor da hora e horas) ficam em ``entry_terms``. Lançamentos anteriores
não ganham linha nessa tabela e nenhum deles é lido, recalculado ou alterado pela migração.
"""
import sqlite3
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo('America/Sao_Paulo')
CLIENT_CATEGORIES = ('freelance', 'project')
CATEGORY_COLUMN = "category TEXT NOT NULL DEFAULT 'freelance' CHECK(category IN ('freelance','project'))"
# rate_cents: valor da hora (por hora) ou valor combinado (valor fixo) no momento do lançamento.
ENTRY_TERMS = ("CREATE TABLE IF NOT EXISTS entry_terms(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),"
               "workplace_id TEXT NOT NULL REFERENCES workplaces(id),mode TEXT NOT NULL CHECK(mode IN ('hourly','fixed')),"
               "rate_cents INTEGER,minutes INTEGER CHECK(minutes IS NULL OR minutes>0),created_at TEXT NOT NULL)")
BACKUP_PREFIX = 'antes-clientes-'
SCHEMA_KEY = 'schema_clientes'


class ClientMigrationError(RuntimeError):
    """A base não foi alterada: o painel não sobe até o backup ser possível."""


def table_exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def column_names(db, table):
    return {row[1] for row in db.execute(f'PRAGMA table_info("{table}")')}


def needs_migration(db):
    return 'category' not in column_names(db, 'workplaces') or not table_exists(db, 'entry_terms')


def backup_matches(source, dest):
    """A cópia passa no ``integrity_check`` e tem, tabela por tabela, a mesma quantidade de linhas da base."""
    if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
        return False
    tables = [row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    return all(source.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone() == dest.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone() for name in tables)


def backup_database(db_path, folder, prefix=BACKUP_PREFIX, subject='o cadastro de clientes', error=None):
    """Cópia completa pela API de backup do SQLite, conferida antes de qualquer mudança.

    A cópia precisa passar no ``integrity_check`` e ter, tabela por tabela, a mesma quantidade de linhas da base.
    Quem chama mantém a transação de escrita aberta: nada muda entre a cópia e a migração.
    ``prefix``, ``subject`` e ``error`` deixam outra migração (issue #29) usar a mesma cópia com o próprio nome e aviso.
    """
    failure = error or ClientMigrationError
    backups = folder / 'backups'
    path = backups / (prefix + uuid.uuid4().hex + '.sqlite3')
    handles = []
    try:
        backups.mkdir(mode=0o700, exist_ok=True)
        source = sqlite3.connect(db_path, timeout=15)
        handles.append(source)
        dest = sqlite3.connect(path)
        handles.append(dest)
        source.backup(dest)
        if not backup_matches(source, dest):
            raise failure(f'O backup feito antes de atualizar {subject} não conferiu. Nenhum dado foi alterado.')
        path.chmod(0o600)
        return path
    except (sqlite3.Error, OSError, ClientMigrationError) as problem:
        for handle in handles:
            handle.close()
        handles = []
        try:
            path.unlink()  # uma cópia incompleta não pode passar por backup válido
        except OSError:
            pass
        if isinstance(problem, ClientMigrationError):
            raise
        raise failure(f'Não foi possível fazer o backup antes de atualizar {subject}. Nenhum dado foi alterado.') from None
    finally:
        for handle in handles:
            handle.close()


def migrate(store, existed):
    """Coluna ``category`` em ``workplaces`` e tabela ``entry_terms``, uma única vez, com backup antes.

    Idempotente e segura com vários processos subindo juntos: a conferência é refeita dentro do BEGIN IMMEDIATE,
    então só um processo faz o backup e a mudança; os outros esperam e já encontram tudo pronto. ``existed`` diz se a
    base já existia antes desta abertura: base nova, criada agora sem nenhum dado, não precisa de backup.
    Se o backup falhar, a transação é desfeita, a base fica como estava e ``ClientMigrationError`` impede a subida.
    Devolve o caminho do backup feito, ou None.
    """
    with store.connection() as db:
        if not needs_migration(db):
            return None
        db.execute('BEGIN IMMEDIATE')
        if not needs_migration(db):
            return None
        backup = backup_database(store.db_path, store.folder) if existed else None
        if 'category' not in column_names(db, 'workplaces'):
            # Todos os locais atuais viram freelance, que é o que já são hoje. Nenhuma outra tabela é tocada.
            db.execute('ALTER TABLE workplaces ADD COLUMN ' + CATEGORY_COLUMN)
        db.execute(ENTRY_TERMS)
        db.execute('INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (SCHEMA_KEY, '1'))
        return backup


def record_terms(db, entry_id, place, minutes=None, rate_cents=None):
    """Condições de um lançamento novo: cliente, forma de pagamento e, quando houver, horas.

    ``rate_cents`` é o valor da época; sem ele, vale o do cadastro agora. Mudar a forma de pagamento depois não altera esta linha.
    """
    rate = place['amount_cents'] if rate_cents is None else rate_cents
    db.execute('INSERT OR IGNORE INTO entry_terms(entry_id,workplace_id,mode,rate_cents,minutes,created_at) VALUES(?,?,?,?,?,?)',
               (entry_id, place['id'], place['mode'], rate, minutes, datetime.now(TZ).isoformat()))


def update_terms(db, entry_id, terms, minutes):
    """Lançamento novo reaproveitado pelo fechamento do contador: as condições passam a ser as do turno.

    Só atualiza uma linha que já existe. Lançamento anterior à migração não tem condições e continua sem elas.
    """
    db.execute('UPDATE entry_terms SET workplace_id=?,mode=?,rate_cents=?,minutes=? WHERE entry_id=?',
               (terms['id'], terms['mode'], terms['amount_cents'], minutes, entry_id))


def pay_label(place):
    """Forma de pagamento como a tela mostra: "Por hora: R$ 80,00/h", "Valor fixo por entrega: R$ 500,00"."""
    from domain import brl
    if place['mode'] == 'hourly':
        return f"Por hora: {brl(place['amount_cents'])}/h"
    unit = 'entrega' if place_category(place) == 'project' else 'trabalho'  # valor fixo não tem turno (#45)
    return f"Valor fixo por {unit}: " + (brl(place['amount_cents']) if place['amount_cents'] > 0 else 'varia a cada trabalho')


def place_category(place):
    """Tipo do cadastro; numa base ainda não migrada (leitura pública), todo local é freelance."""
    try:
        value = place['category']
    except (KeyError, IndexError):
        value = None
    return value if value in CLIENT_CATEGORIES else 'freelance'
