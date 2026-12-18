import logging
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.discovery import discover


class DiscoveryTest(unittest.TestCase):
    def test_find_publishers_and_replay(self):
        attach(logging.getLogger('discovery'), expectation='EXP-DISC-001',
               anchor='src/discovery.py#discover')
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        feed = Path('tests/news.xml').read_bytes()
        with patch('src.discovery._fetch', return_value=feed):
            self.assertEqual(discover(db, 'Orbit'), (1, 2))
            self.assertEqual(discover(db, 'orbit'), (0, 0))
        self.assertEqual(db.execute('SELECT domain FROM sources').fetchall(), [('press.example',)])
        self.assertEqual(db.execute('SELECT count(*) FROM mentions').fetchone(), (2,))
        evidence.assert_ok('EXP-DISC-001', predicate=lambda r: (
            r['proof']['event'] == 'discovery.completed' and r['proof']['new_mentions'] == 0))

    def test_failure_is_not_empty_search(self):
        with self.assertRaisesRegex(ValueError, 'RSS'):
            discover(None, 'Orbit', b'<html/>')
