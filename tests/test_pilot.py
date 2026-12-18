import logging
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.pilot import pilot_report


class PilotTest(unittest.TestCase):
    def test_read_only_reliability_report(self):
        attach(logging.getLogger('pilot'), expectation='EXP-DISC-028', anchor='src/pilot.py#pilot_report')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'pilot.sqlite3'
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript('CREATE TABLE runs(platform,started,finished,error); CREATE TABLE mentions(title);')
                db.executemany('INSERT INTO runs VALUES(?,?,?,?)', [
                    ('news', 10, 11, None), ('news', 12, 13, 'getaddrinfo failed'),
                    ('news', 14, 15, 'HTTP 429'), ('news', 16, None, None),
                    ('vk', 17, 18, None), ('news', 1, 2, 'old failure'),
                ])
                db.execute("INSERT INTO mentions VALUES('known')")
            before = path.read_bytes()
            report = pilot_report(path, since=10)
            self.assertEqual(path.read_bytes(), before)
            totals = report['totals']
            self.assertEqual((totals['attempts'], totals['finished'], totals['ok'], totals['unfinished']), (5, 4, 2, 1))
            self.assertEqual((totals['dns_errors'], totals['limited_429'], totals['success_rate']), (1, 1, .4))
            self.assertFalse(totals['target_met'])
            self.assertTrue(report['platforms']['vk']['target_met'])
            self.assertEqual(report['search_coverage'], 'not_measured')
            self.assertEqual(report['precision'], 'not_measured')
            self.assertEqual(report['archive_mentions'], 1)
            evidence.assert_ok('EXP-DISC-028', predicate=lambda r: r['proof']['read_only'] and r['proof']['attempts'] == 5)
            empty = pilot_report(path, since=100)
            self.assertIsNone(empty['totals']['success_rate'])
            self.assertIsNone(empty['totals']['target_met'])
            self.assertEqual(empty['platforms'], {})

    def test_missing_database_is_not_created(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'missing.sqlite3'
            with self.assertRaises(sqlite3.OperationalError):
                pilot_report(path)
            self.assertFalse(path.exists())
