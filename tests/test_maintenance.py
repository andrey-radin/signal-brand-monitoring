import logging
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.maintenance import backup_database, restore_database, verify_database
from src.schedule import _init, _save


class MaintenanceTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.source = self.root / 'production.sqlite3'
        self.backups = self.root / 'backups'
        with closing(sqlite3.connect(self.source)) as db:
            _init(db)
            _save(db, 'Орбита', ['Orbit'], ['скидка'], 47, ['news'], manual_only=True)
            db.execute('INSERT INTO mentions(brand,url,domain,title) VALUES(?,?,?,?)',
                       ('орбита', 'https://example.org/article', 'example.org', 'Orbit новость'))
            db.commit()

    def test_backup_restore_business_rows_and_wal(self):
        attach(logging.getLogger('maintenance'), expectation='EXP-DISC-027',
               anchor='src/maintenance.py#backup_database')
        with closing(sqlite3.connect(self.source)) as live:
            live.execute('PRAGMA journal_mode=WAL')
            live.execute("UPDATE topics SET minutes=91")
            live.commit()
            # The live connection remains open; committed rows may still be in the WAL.
            snapshot = backup_database(self.source, self.backups)
            restored = restore_database(snapshot, self.root / 'rehearsal.sqlite3')
            with closing(sqlite3.connect(restored)) as db:
                for table in ('topics', 'jobs', 'schedules', 'mentions'):
                    self.assertEqual(db.execute(f'SELECT * FROM {table}').fetchall(),
                                     live.execute(f'SELECT * FROM {table}').fetchall())
                self.assertEqual(db.execute('SELECT minutes FROM topics').fetchone(), (91,))
                self.assertEqual(db.execute('SELECT title FROM mentions').fetchone(), ('Orbit новость',))
            self.assertEqual(verify_database(restored)['mentions'], 1)
            evidence.assert_ok('EXP-DISC-027', predicate=lambda r:
                               r['proof']['operation'] == 'restore'
                               and r['proof']['destination_new'] is True
                               and r['proof']['topics'] == 1 and r['proof']['mentions'] == 1)

    def test_existing_source_target_and_hardlink_protected(self):
        snapshot = backup_database(self.source, self.backups)
        before = self.source.read_bytes()
        for target in (self.source, snapshot):
            with self.assertRaises(FileExistsError):
                restore_database(snapshot, target)
        link = self.root / 'alias.sqlite3'
        link.hardlink_to(self.source)
        with self.assertRaises(FileExistsError):
            restore_database(snapshot, link)
        self.assertEqual(self.source.read_bytes(), before)

    def test_uncommitted_changes_excluded_and_successful_cli(self):
        with closing(sqlite3.connect(self.source)) as live:
            live.execute('PRAGMA journal_mode=WAL')
            live.execute('UPDATE topics SET minutes=999')
            result = subprocess.run([sys.executable, '-m', 'src.maintenance', 'backup',
                                     '--db', str(self.source), '--directory', str(self.backups)],
                                    capture_output=True, text=True, check=True)
            snapshot = Path(result.stdout.strip())
            target = self.root / 'cli-restored.sqlite3'
            subprocess.run([sys.executable, '-m', 'src.maintenance', 'restore',
                            '--backup', str(snapshot), '--destination', str(target)],
                           capture_output=True, check=True)
            with closing(sqlite3.connect(target)) as db:
                self.assertEqual(db.execute('SELECT minutes FROM topics').fetchone(), (47,))
            live.rollback()

    def test_corrupt_or_missing_source_refused(self):
        corrupt = self.root / 'corrupt.sqlite3'
        corrupt.write_bytes(b'not a sqlite database')
        target = self.root / 'new.sqlite3'
        with self.assertRaises((ValueError, sqlite3.Error)):
            restore_database(corrupt, target)
        self.assertFalse(target.exists())
        with self.assertRaises(ValueError):
            backup_database(self.root / 'missing.sqlite3', self.backups)
        self.assertFalse((self.root / 'missing.sqlite3').exists())
        self.assertFalse(self.backups.exists())

    def test_retention_only_checked_owned_snapshots(self):
        first = backup_database(self.source, self.backups)
        second = backup_database(self.source, self.backups)
        # Valid but unowned copies and partial/corrupt copies must survive rotation.
        second.with_suffix('.sqlite3.checked.json').unlink()
        third = backup_database(self.source, self.backups)
        third.write_bytes(b'corrupted after successful backup')
        foreign = self.backups / 'other.sqlite3'
        foreign.write_bytes(self.source.read_bytes())
        other_source = self.root / 'other-source.sqlite3'
        other_source.write_bytes(self.source.read_bytes())
        other_snapshot = backup_database(other_source, self.backups, keep=1)
        latest = backup_database(self.source, self.backups, keep=1)
        self.assertFalse(first.exists())
        for path in (second, third, foreign, other_snapshot, latest):
            self.assertTrue(path.exists(), path)
        self.assertEqual(verify_database(latest)['topics'], 1)

    def test_failed_copy_cleans_only_new_target(self):
        target = self.root / 'failed.sqlite3'
        before = self.source.read_bytes()
        with patch('src.maintenance._check', side_effect=[{'topics': 1}, ValueError('failed')]):
            with self.assertRaises(ValueError):
                restore_database(self.source, target)
        self.assertFalse(target.exists())
        self.assertEqual(self.source.read_bytes(), before)

    def test_invalid_keep_and_cli_error(self):
        for keep in (0, -1, True):
            with self.assertRaises(ValueError):
                backup_database(self.source, self.backups, keep)
        result = subprocess.run([sys.executable, '-m', 'src.maintenance', 'restore',
                                 '--backup', str(self.source), '--destination', str(self.source)],
                                capture_output=True)
        self.assertEqual(result.returncode, 1)


if __name__ == '__main__':
    unittest.main()
