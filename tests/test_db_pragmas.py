import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from src.api import _connection


class PragmasTest(unittest.TestCase):
    def test_connection_enables_wal_and_foreign_keys(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'db.sqlite3')):
            with closing(_connection()) as db:
                self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
                self.assertEqual(db.execute('PRAGMA foreign_keys').fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
