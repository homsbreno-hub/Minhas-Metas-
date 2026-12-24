import copy
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from domain import Store
from general_goals import KEEP_RECENT_BACKUPS, prune_backups

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-11': 40000})
DAY = 86400


def monthly_name(number):
    return 'antes-meta-%032x.sqlite3' % number


def general_name(number):
    return 'antes-meta-geral-%032x.sqlite3' % number


class BackupRetentionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / 'backups'
        self.folder.mkdir()
        self.now = time.time()

    def fake(self, name, age_days=0, at=None):
        path = self.folder / name
        path.write_bytes(b'synthetic')
        moment = at if at is not None else self.now - age_days * DAY
        os.utime(path, (moment, moment))
        return path

    def test_keeps_recent_ones_newest_of_each_month_and_current(self):
        recent = [self.fake(monthly_name(i), i) for i in range(KEEP_RECENT_BACKUPS)]
        old = [self.fake(general_name(1000 + i), 200 + i) for i in range(40)]
        current = old[-1]
        prune_backups(self.folder, current)
        left = set(self.folder.iterdir())
        self.assertTrue(set(recent) <= left)
        self.assertIn(current, left)
        self.assertIn(old[0], left)
        self.assertGreater(len([p for p in old if p not in left]), 30)
        self.assertLessEqual(len([p for p in old if p in left]), 4)

    def test_manual_copies_and_other_files_are_never_removed(self):
        for i in range(KEEP_RECENT_BACKUPS + 5):
            self.fake(monthly_name(i), i)
        kept = [self.fake(name, 400) for name in ('antes-meta-manual.sqlite3', 'antes-meta-geral-antes-do-deploy.sqlite3',
                                                  'antes-meta-notas.txt', 'copia-manual.sqlite3',
                                                  'antes-meta-%032X.sqlite3' % 255, 'antes-meta-abc.sqlite3')]
        old_automatic = self.fake(monthly_name(9999), 401)
        newest_of_that_month = self.fake(monthly_name(9998), 400.5)
        prune_backups(self.folder, None)
        left = set(self.folder.iterdir())
        for path in kept:
            self.assertIn(path, left, path.name)
        self.assertNotIn(old_automatic, left)
        self.assertIn(newest_of_that_month, left)

    def test_month_follows_the_application_timezone_not_the_server(self):
        stamp = lambda *parts: datetime(*parts, tzinfo=timezone.utc).timestamp()
        previous_tz = os.environ.get('TZ')
        os.environ['TZ'] = 'UTC'
        time.tzset()
        try:
            earlier_january = self.fake(monthly_name(1), at=stamp(2027, 1, 20, 12))
            last_of_january_brt = self.fake(monthly_name(2), at=stamp(2027, 2, 1, 1))  # 31/01 às 22h em São Paulo
            february = self.fake(monthly_name(3), at=stamp(2027, 2, 10, 12))
            for i in range(KEEP_RECENT_BACKUPS + 2):
                self.fake(monthly_name(100 + i), at=stamp(2027, 6, 1, 12) + i)
            prune_backups(self.folder, None)
            left = set(self.folder.iterdir())
            self.assertIn(last_of_january_brt, left)
            self.assertNotIn(earlier_january, left)
            self.assertIn(february, left)
        finally:
            if previous_tz is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = previous_tz
            time.tzset()

    def test_few_backups_are_all_kept(self):
        files = [self.fake(monthly_name(i), i * 40) for i in range(5)]
        prune_backups(self.folder, files[0])
        self.assertEqual(len(list(self.folder.iterdir())), 5)

    def test_same_modification_time_is_handled(self):
        for i in range(KEEP_RECENT_BACKUPS + 6):
            self.fake(monthly_name(i), at=self.now - 500 * DAY)
        prune_backups(self.folder, None)
        self.assertEqual(len(list(self.folder.iterdir())), KEEP_RECENT_BACKUPS)

    def test_missing_folder_is_ignored(self):
        prune_backups(Path(self.tmp.name) / 'nao-existe', None)

    def test_goal_operations_prune_after_their_own_backup(self):
        with tempfile.TemporaryDirectory() as folder, patch('domain.today', return_value='2026-11-30'):
            store = Store(folder, copy.deepcopy(CONFIG))
            backups = Path(folder) / 'backups'
            backups.mkdir()
            old = set()
            for i in range(KEEP_RECENT_BACKUPS + 15):
                path = backups / monthly_name(i)
                path.write_bytes(b'synthetic')
                os.utime(path, (self.now - (i + 1) * 3600, self.now - (i + 1) * 3600))
                old.add(path.name)
            manual = backups / 'antes-meta-manual.sqlite3'
            manual.write_bytes(b'synthetic')
            os.utime(manual, (self.now - 900 * DAY, self.now - 900 * DAY))
            store.manage_monthly_goal('create', '2026-12', '500', request_key='retention')
            names = {p.name for p in backups.iterdir()}
            self.assertEqual(len(names - old - {manual.name}), 1)
            self.assertIn(manual.name, names)
            self.assertLessEqual(len(names), KEEP_RECENT_BACKUPS + 3)
            self.assertEqual(store.snapshot()['monthly_goals']['2026-12'], 50000)


if __name__ == '__main__':
    unittest.main()
