"""Limpeza dos backups automáticos de metas.

Regra: a aplicação anota em ``meta`` ('auto_backup:<arquivo>' -> data de criação em São Paulo)
cada backup que ela cria, na transação da própria operação. A limpeza só considera arquivos
anotados que existem na pasta; o que não está anotado nunca é apagado, tenha o nome que tiver.
"""
import copy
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
from general_goals import AUTOMATIC_BACKUP, KEEP_RECENT_BACKUPS, prune_backups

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

    def record(self, name, value):
        self.execute('INSERT INTO meta VALUES(?,?)', (RECORD + name, value))

    def records(self):
        return {key[len(RECORD):]: value for key, value in self.execute("SELECT key,value FROM meta WHERE key GLOB 'auto_backup:*'")}

    def files(self):
        return {path.name for path in self.backups.iterdir()}

    def plant(self, name, registered=None, modified=None, content=b'synthetic'):
        """Arquivo na pasta de backups; com ``registered``, também a anotação da aplicação."""
        path = self.backups / name
        path.write_bytes(content)
        if modified is not None:
            os.utime(path, (modified, modified))
        if registered is not None:
            self.record(name, registered.isoformat() if isinstance(registered, datetime) else registered)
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
        # Ficam os 20 de data anotada mais recente (os plantados, em 2031) e o desta operação,
        # que é o da operação em curso e o último do mês em que o teste roda.
        self.assertEqual(self.files(), {path.name for path in planted[-KEEP_RECENT_BACKUPS:]} | {last})
        self.assertEqual(set(self.records()), self.files())

    def test_cleanup_error_is_not_hidden_when_the_database_dropped_the_transaction(self):
        class LostTransaction:
            in_transaction = False

            def execute(self, *args):
                raise sqlite3.OperationalError('falha simulada')

        with self.assertRaises(sqlite3.OperationalError):
            prune_backups(LostTransaction(), self.backups, None)
        LostTransaction.in_transaction = True
        prune_backups(LostTransaction(), self.backups, None)


if __name__ == '__main__':
    unittest.main()
