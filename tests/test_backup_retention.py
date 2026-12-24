import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from domain import Store
from general_goals import KEEP_RECENT_BACKUPS, prune_backups

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-11': 40000})
DAY = 86400


class BackupRetentionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / 'backups'
        self.folder.mkdir()
        self.now = time.time()

    def fake(self, name, age_days):
        path = self.folder / name
        path.write_bytes(b'synthetic')
        os.utime(path, (self.now - age_days * DAY, self.now - age_days * DAY))
        return path

    def test_keeps_recent_ones_newest_of_each_month_and_current(self):
        recent = [self.fake(f'antes-meta-{i:02}.sqlite3', i) for i in range(KEEP_RECENT_BACKUPS)]
        old = [self.fake(f'antes-meta-geral-old{i:02}.sqlite3', 200 + i) for i in range(40)]
        current = old[-1]
        manual = self.fake('copia-manual.sqlite3', 400)
        other = self.fake('antes-meta-notas.txt', 400)
        prune_backups(self.folder, current)
        left = set(self.folder.iterdir())
        self.assertTrue(set(recent) <= left)
        self.assertIn(current, left)
        self.assertIn(manual, left)
        self.assertIn(other, left)
        self.assertIn(old[0], left)
        removed = [p for p in old if p not in left]
        self.assertGreater(len(removed), 30)
        months = {time.strftime('%Y-%m', time.localtime(p.stat().st_mtime)) for p in left if p.name.startswith('antes-meta-geral-old')}
        self.assertGreaterEqual(len(months), 1)
        self.assertLessEqual(len([p for p in left if p.name.startswith('antes-meta-geral-old')]), 4)

    def test_few_backups_are_all_kept(self):
        files = [self.fake(f'antes-meta-{i}.sqlite3', i * 40) for i in range(5)]
        prune_backups(self.folder, files[0])
        self.assertEqual(len(list(self.folder.iterdir())), 5)

    def test_missing_folder_is_ignored(self):
        prune_backups(Path(self.tmp.name) / 'nao-existe', None)

    def test_goal_operations_prune_after_their_own_backup(self):
        with tempfile.TemporaryDirectory() as folder, patch('domain.today', return_value='2026-11-30'):
            store = Store(folder, copy.deepcopy(CONFIG))
            backups = Path(folder) / 'backups'
            backups.mkdir()
            for i in range(KEEP_RECENT_BACKUPS + 15):
                path = backups / f'antes-meta-antigo{i:02}.sqlite3'
                path.write_bytes(b'synthetic')
                os.utime(path, (self.now - (i + 1) * 3600, self.now - (i + 1) * 3600))
            store.manage_monthly_goal('create', '2026-12', '500', request_key='retention')
            names = sorted(p.name for p in backups.iterdir())
            real = [n for n in names if 'antigo' not in n]
            self.assertEqual(len(real), 1)
            self.assertLessEqual(len(names), KEEP_RECENT_BACKUPS + 2)
            self.assertEqual(store.snapshot()['monthly_goals']['2026-12'], 50000)


if __name__ == '__main__':
    unittest.main()
