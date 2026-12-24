"""Desfaz a mudança de esquema da issue #34 para o painel voltar a abrir com o código anterior (a main antes do cadastro de clientes).

O código anterior grava ``workplaces`` com INSERT de 5 valores, sem nomear as colunas. Depois da migração a tabela tem 6
colunas (``category``) e esse código não sobe. Restaurar o backup ``antes-clientes-*`` também resolve, mas perde tudo o que
foi lançado depois da publicação. Este script mantém todos os lançamentos e só desfaz o esquema:

- ``workplaces`` volta às 5 colunas de antes, com as mesmas linhas (id, nome, forma de pagamento, valor, comissão).
  Clientes de projeto continuam cadastrados e, no código anterior, aparecem como locais (lá todo cadastro é freelance).
  O tipo de renda de cada lançamento fica em ``meta`` e não muda.
- ``entry_terms`` (condições dos lançamentos novos: cliente, forma de pagamento, valor da hora e horas) é apagada.
  O valor de cada lançamento continua em ``ledger``; só o detalhe das horas se perde.
- Sai a marca ``schema_clientes`` de ``meta``. Nada mais é alterado.

Antes de mudar, faz uma cópia completa pela API de backup do SQLite em ``<dados>/backups/antes-reverter-clientes-<id>.sqlite3``
(permissão 600), conferida por ``integrity_check`` e pela quantidade de linhas de cada tabela. Se a cópia falhar, nada muda.
Tudo roda em uma transação ``BEGIN IMMEDIATE``; depois, confere que as tabelas financeiras ficaram idênticas.
Recusa quando há um contador aberto de cliente de projeto: o código anterior o encerraria como freelance.

Uso, com o painel desligado (PythonAnywhere: aba Web, "Disable"), ainda com o código novo ou já com o anterior, porque o
script só usa a biblioteca padrão:

    python3 scripts/reverter_clientes.py /home/Behoms/metas/data              # só mostra o que faria
    python3 scripts/reverter_clientes.py /home/Behoms/metas/data --confirmar  # faz backup e reverte

Depois, instalar o código anterior e religar (Enable/Reload). Se o código novo subir de novo sobre esta base, ele migra outra
vez, com outro backup: reverter o código antes de religar.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
import uuid
from pathlib import Path

BACKUP_PREFIX = 'antes-reverter-clientes-'
# Exatamente o esquema do código anterior (domain.Store.__init__ da main antes da issue #34).
OLD_WORKPLACES = """CREATE TABLE workplaces_antes_clientes(
              id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL,
              mode TEXT NOT NULL CHECK(mode IN ('hourly','fixed')),
              amount_cents INTEGER NOT NULL CHECK(amount_cents>=0), commission_divisor INTEGER
            )"""
OLD_COLUMNS = ('id', 'name', 'mode', 'amount_cents', 'commission_divisor')
UNTOUCHED_META = "key<>'schema_clientes'"


class RevertError(RuntimeError):
    """Nada foi alterado."""


def columns(db, table):
    return [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]


def tables(db):
    return [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def fingerprint(db):
    """Resumo de todas as tabelas que a reversão não pode mudar: tudo, menos workplaces, entry_terms e a marca da migração."""
    digest = {}
    for name in tables(db):
        if name in ('workplaces', 'entry_terms'):
            continue
        where = ' WHERE ' + UNTOUCHED_META if name == 'meta' else ''
        rows = sorted(json.dumps(list(row), ensure_ascii=False, default=str) for row in db.execute(f'SELECT * FROM "{name}"{where}'))
        digest[name] = hashlib.sha256('\n'.join(rows).encode()).hexdigest()
    places = sorted(json.dumps(list(row), default=str) for row in db.execute('SELECT ' + ','.join(OLD_COLUMNS) + ' FROM workplaces'))
    digest['workplaces (5 colunas)'] = hashlib.sha256('\n'.join(places).encode()).hexdigest()
    return digest


def report(db):
    cols = columns(db, 'workplaces')
    has_terms = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entry_terms'").fetchone())
    projects = [row[0] for row in db.execute("SELECT name FROM workplaces WHERE category='project' ORDER BY name")] if 'category' in cols else []
    terms = db.execute('SELECT COUNT(*) FROM entry_terms').fetchone()[0] if has_terms else 0
    open_project = db.execute("SELECT s.source FROM shifts s JOIN workplaces w ON w.id=s.workplace_id WHERE s.status='open' AND w.category='project'").fetchone() \
        if 'category' in cols else None
    return {'migrated': 'category' in cols or has_terms, 'category': 'category' in cols, 'entry_terms': has_terms,
            'project_clients': projects, 'terms_rows': terms, 'open_project_counter': open_project[0] if open_project else None}


def backup(db_path, folder):
    backups = folder / 'backups'
    path = backups / (BACKUP_PREFIX + uuid.uuid4().hex + '.sqlite3')
    handles = []
    try:
        backups.mkdir(mode=0o700, exist_ok=True)
        source = sqlite3.connect(db_path, timeout=15)
        handles.append(source)
        dest = sqlite3.connect(path)
        handles.append(dest)
        source.backup(dest)
        ok = dest.execute('PRAGMA integrity_check').fetchone()[0] == 'ok' and all(
            source.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone() == dest.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone() for name in tables(source))
        if not ok:
            raise RevertError('O backup feito antes de reverter não conferiu. Nada foi alterado.')
        path.chmod(0o600)
        return path
    except (sqlite3.Error, OSError, RevertError) as error:
        for handle in handles:
            handle.close()
        handles = []
        try:
            path.unlink()
        except OSError:
            pass
        if isinstance(error, RevertError):
            raise
        raise RevertError('Não foi possível fazer o backup antes de reverter. Nada foi alterado.') from None
    finally:
        for handle in handles:
            handle.close()


def revert(folder, confirm=False):
    """Reverte o esquema de clientes da base em ``folder``. Sem ``confirm``, só devolve o que faria. Idempotente."""
    folder = Path(folder)
    db_path = folder / 'metas.sqlite3'
    if not db_path.is_file():
        raise RevertError(f'Base não encontrada em {db_path}. Nada foi alterado.')
    db = sqlite3.connect(db_path, timeout=15, isolation_level=None)
    try:
        info = report(db)
        if not info['migrated']:
            return {**info, 'done': False, 'backup': None, 'message': 'Esta base não tem o cadastro de clientes. Nada a reverter.'}
        if info['open_project_counter']:
            raise RevertError(f"Há um contador aberto do projeto {info['open_project_counter']}. Encerre-o no painel antes de reverter: "
                              'o código anterior o encerraria como freelance. Nada foi alterado.')
        if not confirm:
            return {**info, 'done': False, 'backup': None, 'message': 'Nada foi alterado. Para reverter, rode de novo com --confirmar.'}
        db.execute('BEGIN IMMEDIATE')
        try:
            info = report(db)  # conferido de novo com o bloqueio: outro processo pode ter mudado a base
            if not info['migrated']:
                db.execute('ROLLBACK')
                return {**info, 'done': False, 'backup': None, 'message': 'Esta base não tem o cadastro de clientes. Nada a reverter.'}
            if info['open_project_counter']:
                raise RevertError(f"Há um contador aberto do projeto {info['open_project_counter']}. Encerre-o no painel antes de reverter. Nada foi alterado.")
            before = fingerprint(db)
            path = backup(db_path, folder)
            db.execute('DROP TABLE IF EXISTS entry_terms')
            if info['category']:
                db.execute(OLD_WORKPLACES)
                db.execute('INSERT INTO workplaces_antes_clientes(' + ','.join(OLD_COLUMNS) + ') SELECT ' + ','.join(OLD_COLUMNS) + ' FROM workplaces')
                db.execute('DROP TABLE workplaces')
                db.execute('ALTER TABLE workplaces_antes_clientes RENAME TO workplaces')
            db.execute("DELETE FROM meta WHERE key='schema_clientes'")
            # O código anterior grava os locais assim, sem nomear as colunas: tem de funcionar (e é desfeito aqui).
            db.execute('SAVEPOINT conferir_insert')
            db.execute("INSERT OR IGNORE INTO workplaces VALUES('reverter-conferencia','Conferência da reversão','hourly',100,NULL)")
            db.execute('ROLLBACK TO conferir_insert')
            db.execute('RELEASE conferir_insert')
            if columns(db, 'workplaces') != list(OLD_COLUMNS) or fingerprint(db) != before:
                raise RevertError('A conferência depois da reversão falhou. Nada foi alterado.')
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
                raise RevertError('A base não passou na conferência de integridade depois da reversão. Nada foi alterado.')
            db.execute('COMMIT')
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise
        return {**info, 'done': True, 'backup': str(path),
                'message': 'Esquema revertido. Lançamentos, turnos, comandas e agenda ficaram iguais. Instale o código anterior e religue o painel.'}
    finally:
        db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Desfaz o esquema do cadastro de clientes (issue #34) mantendo os lançamentos.')
    parser.add_argument('dados', help='pasta com metas.sqlite3 (por exemplo /home/Behoms/metas/data)')
    parser.add_argument('--confirmar', action='store_true', help='faz o backup e reverte; sem isso, só mostra o que faria')
    args = parser.parse_args(argv)
    try:
        result = revert(args.dados, args.confirmar)
    except RevertError as error:
        print(error, file=sys.stderr)
        return 1
    print(result['message'])
    if result['project_clients']:
        print('Clientes de projeto que passam a aparecer como locais no código anterior: ' + ', '.join(result['project_clients']))
    print(f"Condições de lançamento (entry_terms) {'apagadas' if result['done'] else 'a apagar'}: {result['terms_rows']}")
    if result['backup']:
        print('Backup: ' + result['backup'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
