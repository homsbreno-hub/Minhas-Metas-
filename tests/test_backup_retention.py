"""Limpeza dos backups automáticos de metas.

Regra: a aplicação anota em ``meta`` ('auto_backup:<arquivo>' -> data de criação em São Paulo,
ordem de criação, tamanho e sha256) cada backup que ela cria, na transação da própria operação.
A limpeza só considera arquivos anotados que existem na pasta e ainda conferem com a anotação;
o que não está anotado nunca é apagado, tenha o nome que tiver.
"""
import copy
import hashlib
import json
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from domain import Store
from general_goals import AUTOMATIC_BACKUP, BACKUP_REMOVED_LOG, KEEP_RECENT_BACKUPS, prune_backups

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-11': 40000})
SAO_PAULO = ZoneInfo('America/Sao_Paulo')
RECORD = 'auto_backup:'
DAY = 86400


def monthly_name(number):
    return 'antes-meta-%032x.sqlite3' % number


def general_name(number):
    return 'antes-meta-geral-%032x.sqlite3' % number


def sao_paulo(*parts):
    return datetime(*parts, tzinfo=SAO_PAULO)


def frozen_clock(instant):
    """``datetime`` cujo ``now`` devolve sempre o mesmo instante, convertido ao fuso pedido."""
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)
    return Frozen


class BackupRetentionCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        day = patch('domain.today', return_value='2026-11-30')
        day.start()
        self.addCleanup(day.stop)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.backups = Path(self.tmp.name) / 'backups'
        self.backups.mkdir()
        self.operations = 0

    def execute(self, sql, parameters=()):
        with closing(sqlite3.connect(self.store.db_path)) as db, db:
            return db.execute(sql, parameters).fetchall()

    def record(self, name, created, content=b'synthetic', order=None):
        """Anotação como a aplicação grava. Sem ``order``, vale a da data: backups plantados são
        anteriores a qualquer operação real do teste e foram criados na ordem das datas."""
        if isinstance(created, datetime):
            created = created.isoformat()
        if order is None:
            try:
                order = int(datetime.fromisoformat(created).timestamp()) - 10 ** 11
            except ValueError:
                order = -10 ** 11
        value = {'created': created, 'order': order, 'size': len(content), 'sha256': hashlib.sha256(content).hexdigest()}
        self.execute('INSERT INTO meta VALUES(?,?)', (RECORD + name, json.dumps(value)))

    def raw_records(self):
        return {key[len(RECORD):]: json.loads(value) for key, value in self.execute("SELECT key,value FROM meta WHERE key GLOB 'auto_backup:*'")}

    def records(self):
        """Nome do arquivo -> data anotada."""
        return {name: value['created'] for name, value in self.raw_records().items()}

    def files(self):
        return {path.name for path in self.backups.iterdir() if path.name != BACKUP_REMOVED_LOG}

    def removed_log(self):
        log = self.backups / BACKUP_REMOVED_LOG
        return log.read_text(encoding='utf-8').split() if log.exists() else []

    def registered(self):
        return {row[0][len(RECORD):] for row in self.execute("SELECT key FROM meta WHERE key GLOB 'auto_backup:*'")}

    def plant(self, name, registered=None, modified=None, content=b'synthetic'):
        """Arquivo na pasta de backups; com ``registered``, também a anotação da aplicação."""
        path = self.backups / name
        path.write_bytes(content)
        if modified is not None:
            os.utime(path, (modified, modified))
        if registered is not None:
            self.record(name, registered, content)
        return path

    def plant_recent(self, count=KEEP_RECENT_BACKUPS, start=1000):
        """Backups anotados, todos mais novos que os demais de cada teste (mesmo mês, 2031-06)."""
        return [self.plant(monthly_name(start + i), sao_paulo(2031, 6, 1, 12) + timedelta(minutes=i)) for i in range(count)]

    def operate(self):
        """Uma operação real de meta (ajuste da meta mensal); devolve o nome do backup criado."""
        self.operations += 1
        before = self.files()
        current = self.store.snapshot()['monthly_goals']['2026-11']
        result = self.store.manage_monthly_goal('update', '2026-11', str(100 + self.operations),
                                                request_key='operacao-%d' % self.operations, expected=current)
        self.assertEqual(result, {'repeated': False})
        self.assertEqual(self.store.snapshot()['monthly_goals']['2026-11'], (100 + self.operations) * 100)
        created = self.files() - before
        self.assertEqual(len(created), 1)
        return created.pop()

    def prune(self, keep=None):
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            prune_backups(db, self.backups, keep)


class RegistrationTest(BackupRetentionCase):
    def test_each_operation_registers_only_the_backup_it_created(self):
        started = datetime.now(SAO_PAULO)
        monthly = self.operate()
        self.store.manage_general_goal('create', amount='60000', start='2027-01-01', months=12, request_key='meta-2027')
        general = (self.files() - {monthly}).pop()
        self.assertTrue(monthly.startswith('antes-meta-') and general.startswith('antes-meta-geral-'))
        records = self.records()
        self.assertEqual(set(records), {monthly, general})
        for value in records.values():
            created = datetime.fromisoformat(value)
            self.assertEqual(created.utcoffset(), started.utcoffset())
            self.assertLessEqual(started, created)
            self.assertLessEqual(created, datetime.now(SAO_PAULO))

    def test_record_holds_creation_order_and_the_identity_of_the_file(self):
        names = [self.operate() for _ in range(3)]
        records = self.raw_records()
        self.assertEqual([records[name]['order'] for name in names], [1, 2, 3])
        for name in names:
            content = (self.backups / name).read_bytes()
            self.assertEqual((records[name]['size'], records[name]['sha256']), (len(content), hashlib.sha256(content).hexdigest()))
        self.assertEqual(self.removed_log(), [])

    def test_record_in_the_previous_format_never_removes_a_file(self):
        old = [self.plant(monthly_name(i)) for i in range(3)]
        for i, path in enumerate(old):
            self.execute('INSERT INTO meta VALUES(?,?)', (RECORD + path.name, (sao_paulo(2026, 1, 1, 8) + timedelta(days=i)).isoformat()))
        created = [self.operate() for _ in range(KEEP_RECENT_BACKUPS + 4)]
        left = self.files()
        for path in old:
            self.assertIn(path.name, left)
        self.assertEqual(left, {path.name for path in old} | set(created[-KEEP_RECENT_BACKUPS:]))

    def test_backup_copy_is_taken_before_its_own_record(self):
        first = self.operate()
        second = self.operate()
        with closing(sqlite3.connect(self.backups / second)) as db:
            inside = {row[0] for row in db.execute("SELECT key FROM meta WHERE key GLOB 'auto_backup:*'")}
        self.assertEqual(inside, {RECORD + first})

    def test_repeated_and_refused_requests_register_nothing(self):
        name = self.operate()
        repeated = self.store.manage_monthly_goal('update', '2026-11', '101', request_key='operacao-1', expected=40000)
        self.assertEqual(repeated, {'repeated': True})
        with self.assertRaises(ValueError):
            self.store.manage_monthly_goal('update', '2026-11', '900', request_key='desatualizada', expected=1)
        self.assertEqual(self.files(), {name})
        self.assertEqual(set(self.records()), {name})

    def test_record_uses_sao_paulo_time_at_month_turnover(self):
        previous_tz = os.environ.get('TZ')
        os.environ['TZ'] = 'UTC'
        time.tzset()
        try:
            # 01/02 à 1h em UTC ainda é 31/01 às 22h em São Paulo.
            with patch('general_goals.datetime', frozen_clock(datetime(2027, 2, 1, 1, 0, tzinfo=timezone.utc))):
                last_of_january = self.operate()
            with patch('general_goals.datetime', frozen_clock(datetime(2027, 2, 1, 3, 30, tzinfo=timezone.utc))):
                first_of_february = self.operate()
            self.assertEqual(self.records(), {last_of_january: '2027-01-31T22:00:00-03:00',
                                              first_of_february: '2027-02-01T00:30:00-03:00'})
            earlier_january = self.plant(monthly_name(1), sao_paulo(2027, 1, 15, 9))
            self.plant_recent()
            self.prune()
            left = self.files()
            self.assertIn(last_of_january, left)
            self.assertIn(first_of_february, left)
            self.assertNotIn(earlier_january.name, left)
        finally:
            if previous_tz is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = previous_tz
            time.tzset()


class UnregisteredFilesTest(BackupRetentionCase):
    def test_manual_copy_with_automatic_name_is_preserved(self):
        registered = [self.plant(monthly_name(i), sao_paulo(2026, 11, 1, 8) + timedelta(minutes=i)) for i in range(KEEP_RECENT_BACKUPS + 10)]
        # Cópia que o proprietário guardou com o nome original de um backup automático, mais antiga que tudo.
        manual = self.plant(monthly_name(0xabc), modified=time.time() - 900 * DAY, content=b'copia manual')
        manual_general = self.plant(general_name(0xdef), modified=time.time() - 900 * DAY, content=b'copia manual')
        self.assertTrue(AUTOMATIC_BACKUP.fullmatch(manual.name) and AUTOMATIC_BACKUP.fullmatch(manual_general.name))
        current = self.operate()
        left = self.files()
        self.assertIn(manual.name, left)
        self.assertIn(manual_general.name, left)
        self.assertEqual(manual.read_bytes(), b'copia manual')
        self.assertIn(current, left)
        removed = [path.name for path in registered if path.name not in left]
        self.assertEqual(len(removed), 11)
        self.assertEqual(set(self.records()), left - {manual.name, manual_general.name})

    def test_old_automatic_backups_without_record_are_preserved(self):
        now = time.time()
        legacy = [self.plant(monthly_name(i), modified=now - (400 + i) * DAY) for i in range(KEEP_RECENT_BACKUPS + 15)]
        legacy += [self.plant(general_name(500 + i), modified=now - (400 + i) * DAY) for i in range(5)]
        created = [self.operate() for _ in range(3)]
        left = self.files()
        for path in legacy:
            self.assertIn(path.name, left)
        self.assertEqual(left, {path.name for path in legacy} | set(created))
        self.assertEqual(set(self.records()), set(created))

    def test_other_files_in_the_folder_are_never_removed(self):
        others = [self.plant(name, modified=time.time() - 900 * DAY) for name in (
            'antes-meta-manual.sqlite3', 'antes-meta-geral-antes-do-deploy.sqlite3', 'antes-meta-notas.txt',
            'copia-manual.sqlite3', 'antes-meta-%032X.sqlite3' % 255, 'antes-meta-abc.sqlite3')]
        self.plant_recent(KEEP_RECENT_BACKUPS + 5)
        self.operate()
        left = self.files()
        for path in others:
            self.assertIn(path.name, left)

    def test_record_with_unexpected_name_or_date_never_removes_a_file(self):
        outside = Path(self.tmp.name) / 'copia-fora-da-pasta.sqlite3'
        outside.write_bytes(b'synthetic')
        self.record('../copia-fora-da-pasta.sqlite3', sao_paulo(2020, 1, 1).isoformat())
        self.record('../metas.sqlite3', sao_paulo(2020, 1, 1).isoformat())
        odd = self.plant('antes-meta-manual.sqlite3', sao_paulo(2020, 1, 2))
        undated = [self.plant(monthly_name(1), 'sem data'), self.plant(monthly_name(2), '')]
        self.plant_recent(KEEP_RECENT_BACKUPS + 3)
        self.operate()
        self.assertTrue(outside.is_file())
        self.assertTrue(self.store.db_path.is_file())
        left = self.files()
        for path in [odd] + undated:
            self.assertIn(path.name, left)
        self.assertEqual(self.store.snapshot()['monthly_goals']['2026-11'], 10100)

    def test_rolled_back_operation_leaves_its_backup_unregistered_and_protected(self):
        # Falha real do banco depois do backup: a gravação da chave da solicitação é abortada.
        self.execute("CREATE TRIGGER falha_simulada BEFORE INSERT ON meta WHEN NEW.key LIKE 'monthly_request:%' "
                     "BEGIN SELECT RAISE(ABORT, 'falha simulada'); END")
        with self.assertRaises(sqlite3.Error):
            self.store.manage_monthly_goal('update', '2026-11', '900', request_key='desfeita', expected=40000)
        self.execute('DROP TRIGGER falha_simulada')
        orphan = self.files()
        self.assertEqual(len(orphan), 1)
        self.assertEqual(self.records(), {})
        self.assertEqual(self.store.snapshot()['monthly_goals']['2026-11'], 40000)
        created = [self.operate() for _ in range(KEEP_RECENT_BACKUPS + 8)]
        left = self.files()
        self.assertTrue(orphan <= left)
        self.assertEqual(len(left), 1 + KEEP_RECENT_BACKUPS)
        self.assertEqual(set(self.records()), left - orphan)
        self.assertTrue(set(created[-KEEP_RECENT_BACKUPS:]) <= left)

    def test_failed_commit_of_general_goal_leaves_its_backup_unregistered(self):
        real = Store.connection

        @contextmanager
        def failing_before_commit(store):
            with real(store) as db:
                yield db
                raise RuntimeError('falha simulada antes da confirmação')

        with patch.object(Store, 'connection', failing_before_commit):
            with self.assertRaisesRegex(RuntimeError, 'falha simulada'):
                self.store.manage_general_goal('create', amount='60000', start='2027-01-01', months=12, request_key='desfeita')
        orphan = self.files()
        self.assertEqual(len(orphan), 1)
        self.assertTrue(orphan.copy().pop().startswith('antes-meta-geral-'))
        self.assertEqual(self.records(), {})
        self.assertEqual(len(self.store.snapshot()['general_goals']), 1)
        self.plant_recent(KEEP_RECENT_BACKUPS + 5)
        self.operate()
        self.assertTrue(orphan <= self.files())


class PruneRulesTest(BackupRetentionCase):
    def test_keeps_recent_ones_and_last_of_each_month_by_registered_date(self):
        now = time.time()
        # A data de modificação diz o contrário da data anotada: quem decide é a anotação.
        recent = self.plant_recent()
        for path in recent:
            os.utime(path, (now - 900 * DAY, now - 900 * DAY))
        kept = [self.plant(general_name(1), sao_paulo(2027, 3, 28, 10), now - 800 * DAY),
                self.plant(general_name(2), sao_paulo(2027, 2, 27, 10), now - 800 * DAY),
                self.plant(general_name(3), sao_paulo(2026, 12, 9, 10), now - 800 * DAY)]
        removed = [self.plant(monthly_name(4), sao_paulo(2027, 3, 5, 10), now),
                   self.plant(monthly_name(5), sao_paulo(2027, 3, 10, 10), now),
                   self.plant(monthly_name(6), sao_paulo(2027, 2, 1, 10), now)]
        self.prune()
        expected = {path.name for path in recent + kept}
        self.assertEqual(self.files(), expected)
        self.assertEqual(set(self.records()), expected)
        for path in removed:
            self.assertFalse(path.exists())

    def test_month_is_counted_in_sao_paulo_even_for_dates_written_in_another_offset(self):
        earlier_january = self.plant(monthly_name(1), '2027-01-20T12:00:00-03:00')
        evening_of_the_31st = self.plant(monthly_name(2), '2027-01-31T22:00:00-03:00')
        # 01/02 às 2h30 em UTC é 31/01 às 23h30 em São Paulo: o último de janeiro.
        last_of_january = self.plant(monthly_name(3), '2027-02-01T02:30:00+00:00')
        just_after_midnight = self.plant(monthly_name(4), '2027-02-01T00:10:00-03:00')
        last_of_february = self.plant(monthly_name(5), '2027-02-10T12:00:00-03:00')
        recent = self.plant_recent()
        self.prune()
        self.assertEqual(self.files(), {path.name for path in recent + [last_of_january, last_of_february]})
        for path in (earlier_january, evening_of_the_31st, just_after_midnight):
            self.assertNotIn(path.name, self.records())

    def test_record_of_missing_file_is_cleaned_without_error(self):
        for i in range(KEEP_RECENT_BACKUPS + 12):
            self.record(monthly_name(i), (sao_paulo(2026, 5, 1, 8) + timedelta(days=i)).isoformat())
        present = self.plant(monthly_name(900), sao_paulo(2026, 4, 1, 8))
        (self.backups / monthly_name(0)).mkdir()  # Uma pasta com o nome anotado não é o backup.
        current = self.operate()
        self.assertEqual(set(self.records()), {present.name, current})
        self.assertEqual(self.files(), {present.name, current, monthly_name(0)})
        self.assertEqual(self.store.snapshot()['monthly_goals']['2026-11'], 10100)

    def test_missing_folder_only_clears_the_records(self):
        self.record(monthly_name(1), sao_paulo(2026, 5, 1, 8).isoformat())
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            prune_backups(db, Path(self.tmp.name) / 'nao-existe', None)
        self.assertEqual(self.records(), {})

    def test_backup_of_the_current_operation_is_never_removed(self):
        # Relógio do servidor atrasado: o backup da operação em curso tem a data anotada mais antiga.
        current = self.plant(monthly_name(1), sao_paulo(2031, 6, 1, 8))
        same_month = self.plant(monthly_name(2), sao_paulo(2031, 6, 1, 9))
        recent = self.plant_recent()
        self.prune(keep=current)
        self.assertEqual(self.files(), {path.name for path in recent + [current]})
        self.assertIn(current.name, self.records())
        self.assertFalse(same_month.exists())

    def test_few_backups_are_all_kept(self):
        files = [self.plant(monthly_name(i), sao_paulo(2026, 1, 1, 8) + timedelta(days=40 * i)) for i in range(5)]
        self.prune(keep=files[0])
        self.assertEqual(self.files(), {path.name for path in files})
        self.assertEqual(len(self.records()), 5)

    def test_same_registered_date_is_handled(self):
        for i in range(KEEP_RECENT_BACKUPS + 6):
            self.plant(monthly_name(i), sao_paulo(2026, 3, 3, 8))
        self.prune()
        self.assertEqual(len(self.files()), KEEP_RECENT_BACKUPS)
        self.assertEqual(set(self.records()), self.files())

    def test_cleanup_failure_does_not_block_the_operation(self):
        planted = self.plant_recent(KEEP_RECENT_BACKUPS + 4)
        with patch.object(Path, 'unlink', side_effect=PermissionError('falha simulada')):
            current = self.operate()
        expected = {path.name for path in planted} | {current}
        self.assertEqual(self.files(), expected)
        self.assertEqual(set(self.records()), expected)
        with patch('general_goals.KEEP_RECENT_BACKUPS', 'valor inesperado'):
            later = self.operate()
        self.assertEqual(self.files(), expected | {later})
        # Passada a falha, a limpeza seguinte resolve o acumulado.
        last = self.operate()
        # Ficam os 20 criados por último: as três operações reais e os plantados mais novos. A data
        # anotada dos plantados (2031) é posterior, mas quem decide é a ordem de criação.
        self.assertEqual(self.files(), {path.name for path in planted[-(KEEP_RECENT_BACKUPS - 3):]} | {current, later, last})
        self.assertEqual(set(self.records()), self.files())
        self.assertEqual(len(self.removed_log()), 7)

    def test_cleanup_error_is_not_hidden_when_the_database_dropped_the_transaction(self):
        class LostTransaction:
            in_transaction = False

            def execute(self, *args):
                raise sqlite3.OperationalError('falha simulada')

        with self.assertRaises(sqlite3.OperationalError):
            prune_backups(LostTransaction(), self.backups, None)
        LostTransaction.in_transaction = True
        prune_backups(LostTransaction(), self.backups, None)


class ClockAnomalyTest(BackupRetentionCase):
    """Os 20 mais recentes são os últimos criados, mesmo que o relógio do servidor tenha andado para trás."""

    def operate_at(self, instant, count):
        with patch('general_goals.datetime', frozen_clock(instant)):
            return [self.operate() for _ in range(count)]

    def test_clock_set_back_keeps_the_backups_really_created_last(self):
        old = self.operate_at(sao_paulo(2026, 11, 30, 10), KEEP_RECENT_BACKUPS + 2)
        new = self.operate_at(sao_paulo(2025, 3, 10, 10), 4)
        left = self.files()
        self.assertTrue(set(new) <= left, 'os backups criados por último precisam ficar')
        self.assertEqual(left, set(old[-(KEEP_RECENT_BACKUPS - 4):]) | set(new))
        self.assertEqual(self.registered(), left)

    def test_clock_ahead_and_then_corrected_keeps_the_backups_really_created_last(self):
        old = self.operate_at(sao_paulo(2030, 5, 10, 10), KEEP_RECENT_BACKUPS + 1)
        new = self.operate_at(sao_paulo(2026, 11, 30, 10), 6)
        left = self.files()
        self.assertTrue(set(new) <= left, 'os backups criados por último precisam ficar')
        # Ficam os 20 criados por último; o último de 05/2030 já está entre eles.
        self.assertEqual(left, set(old[-(KEEP_RECENT_BACKUPS - 6):]) | set(new))
        self.assertEqual(self.registered(), left)

    def test_last_backup_of_a_month_is_the_last_one_created_with_that_month(self):
        first_month = self.operate_at(sao_paulo(2026, 10, 5, 10), 3)
        second_month = self.operate_at(sao_paulo(2026, 11, 5, 10), KEEP_RECENT_BACKUPS + 2)
        left = self.files()
        self.assertEqual(left, {first_month[-1]} | set(second_month[-KEEP_RECENT_BACKUPS:]))


class ReplacedFilesTest(BackupRetentionCase):
    """A anotação vale para o arquivo que a aplicação gravou, não para qualquer arquivo com aquele nome."""

    def test_copy_put_back_with_the_original_name_survives_a_restored_database(self):
        first = self.operate()
        kept_outside = (self.backups / first).read_bytes()
        second = self.operate()  # este backup carrega a anotação do primeiro
        restore_point = (self.backups / second).read_bytes()
        for _ in range(KEEP_RECENT_BACKUPS + 2):
            self.operate()
        self.assertNotIn(first, self.files())
        self.assertNotIn(first, self.registered())
        (self.backups / first).write_bytes(kept_outside)  # o dono recoloca a cópia com o nome original
        self.operate()
        self.assertIn(first, self.files())
        self.store.db_path.write_bytes(restore_point)  # restauração manual do banco
        self.assertIn(first, self.registered())
        self.operations = 1
        for _ in range(KEEP_RECENT_BACKUPS + 5):
            self.operate()
        self.assertIn(first, self.files())
        self.assertEqual((self.backups / first).read_bytes(), kept_outside)
        self.assertNotIn(first, self.registered())
        self.assertEqual(self.removed_log().count(first), 1)

    def test_file_whose_content_was_replaced_under_a_registered_name_is_preserved(self):
        first = self.operate()
        (self.backups / first).write_bytes(b'outro conteudo com o mesmo nome')
        for _ in range(KEEP_RECENT_BACKUPS + 3):
            self.operate()
        self.assertIn(first, self.files())
        self.assertEqual((self.backups / first).read_bytes(), b'outro conteudo com o mesmo nome')
        self.assertNotIn(first, self.registered())
        self.assertEqual(len(self.registered()), KEEP_RECENT_BACKUPS)


class _FailingSource:
    """Conexão de origem do backup que grava só o começo da cópia e falha (disco cheio no meio)."""

    def __init__(self, db):
        self._db = db

    def backup(self, dest, *args, **kwargs):
        dest.execute('CREATE TABLE copia_parcial(x)')
        dest.commit()
        raise sqlite3.OperationalError('database or disk is full')

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self._db.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self._db, name)


class FailedBackupTest(BackupRetentionCase):
    """#59: backup que falha no meio não deixa arquivo parcial com nome de backup automático, e a meta não muda."""

    def failing_backup(self, how):
        real = sqlite3.connect
        store_path = str(self.store.db_path)

        def connect(path, *args, **kwargs):
            db = real(path, *args, **kwargs)
            # Só a conexão de origem do backup: a do Store passa ``timeout`` e a do destino abre outro arquivo.
            if str(path) == store_path and 'timeout' not in kwargs and how == 'disk':
                return _FailingSource(db)
            return db
        if how == 'integrity':
            original = sqlite3.Connection

            class Corrupted(original):
                def execute(self, sql, *args):
                    if sql.strip().upper() == 'PRAGMA INTEGRITY_CHECK':
                        return original.execute(self, "SELECT 'page 2: corrompida'")
                    return original.execute(self, sql, *args)

            def connect(path, *args, **kwargs):  # noqa: F811 - o destino do backup responde que está corrompido
                factory = Corrupted if str(path) != store_path else original
                return real(path, *args, factory=factory, **kwargs)
        if how == 'rename':
            return patch('general_goals.os.replace', side_effect=OSError(28, 'No space left on device'))
        return patch('sqlite3.connect', connect)

    def test_failed_backup_leaves_no_file_and_changes_nothing(self):
        for how in ('disk', 'integrity', 'rename'):
            for kind in ('mensal', 'geral'):
                with self.subTest(falha=how, meta=kind):
                    before_files, before = self.files(), self.store.export()['tables']
                    if kind == 'mensal':
                        current = self.store.snapshot()['monthly_goals']['2026-11']
                        call = lambda: self.store.manage_monthly_goal('update', '2026-11', '777', request_key='falha-' + how, expected=current)
                    else:
                        call = lambda: self.store.manage_general_goal('create', amount='60000', start='2027-01-01', months=12, request_key='falha-' + how)
                    with self.failing_backup(how):
                        with self.assertRaisesRegex(ValueError, 'backup'):
                            call()
                    self.assertEqual(self.files(), before_files, 'nenhum arquivo, nem parcial nem temporário, pode sobrar')
                    self.assertEqual(self.store.export()['tables'], before, 'a alteração que dependia do backup não pode ser aplicada')
        self.assertEqual(self.store.snapshot()['monthly_goals']['2026-11'], 40000)
        self.assertEqual(len(self.store.snapshot()['general_goals']), 1)
        # Depois da falha, a próxima operação funciona e deixa um único backup, completo e anotado.
        created = self.operate()
        self.assertTrue(AUTOMATIC_BACKUP.fullmatch(created))
        self.assertEqual(self.registered(), {created})
        with closing(sqlite3.connect(self.backups / created)) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(oct((self.backups / created).stat().st_mode & 0o777), oct(0o600))

    def test_partial_copy_left_by_a_killed_process_is_removed_by_the_next_backup(self):
        # Servidor reiniciado no meio de um backup de meta: a cópia temporária (dados privados) ficava para sempre.
        for name in ('.antes-meta-%032x.sqlite3.parcial' % 7, '.antes-meta-geral-%032x.sqlite3.parcial-journal' % 8):
            (self.backups / name).write_bytes(b'copia parcial ficticia')
        manual = self.plant('copia-manual.sqlite3')
        created = self.operate()
        self.assertEqual(self.files(), {created, manual.name})


if __name__ == '__main__':
    unittest.main()
