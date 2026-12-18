import json
import logging
import os
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.twogis import collect_twogis

QEGG = '70000001046043777'
OTHER = '70000001046043778'


class TwoGisTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(Path('tests/twogis.json').read_text(encoding='utf-8'))
        attach(logging.getLogger('twogis'), expectation='EXP-DISC-036',
               anchor='src/twogis.py#collect_twogis')

    def fresh(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        return db

    def test_fixture_saves_reviews_once(self):
        self.assertEqual(collect_twogis(self.db, 'qegg', ['Qegg'], fixture=self.fixture), '')
        self.assertEqual(collect_twogis(self.db, 'qegg', ['Qegg'], fixture=self.fixture), '')
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone(), (1,))
        self.assertEqual(self.db.execute('SELECT domain, name FROM sources').fetchall(),
                         [(f'2gis:{QEGG}', 'Qegg')])
        evidence.assert_ok('EXP-DISC-036', predicate=lambda r: r['proof']['new_mentions'] == 0)

    def test_unrelated_organization_is_ignored(self):
        collect_twogis(self.db, 'qegg', ['Qegg'], fixture=self.fixture, pages=2)
        self.assertEqual(self.db.execute('SELECT domain FROM sources').fetchall(),
                         [(f'2gis:{QEGG}',)])
        self.assertEqual(
            self.db.execute('SELECT count(*) FROM mentions WHERE domain=?', (f'2gis:{OTHER}',)).fetchone(),
            (0,))

    def test_pagination_is_bounded(self):
        collect_twogis(self.db, 'qegg', ['Qegg'], fixture=self.fixture)
        self.assertEqual(self.db.execute('SELECT title FROM mentions').fetchall(),
                         [('Отличная перепелка',)])
        more = self.fresh()
        collect_twogis(more, 'qegg', ['Qegg'], fixture=self.fixture, pages=2)
        self.assertEqual(more.execute('SELECT count(*) FROM mentions').fetchone(), (2,))

    def test_missing_api_key(self):
        with patch.dict(os.environ, {'TWOGIS_KEY': ''}):
            with self.assertRaisesRegex(ValueError, 'TWOGIS_KEY'):
                collect_twogis(self.db, 'qegg', ['Qegg'])

    def test_blocked_response_fails(self):
        blocked = {'meta': {'code': 403, 'error': {'message': 'Доступ ограничен'}}}
        with self.assertLogs('twogis', level='INFO') as records:
            message = collect_twogis(self.db, 'qegg', ['Qegg'], fixture=blocked)
        self.assertIn('403', message)
        self.assertTrue(records.records[-1].failed)
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone(), (0,))

    def test_exclusions_are_skipped(self):
        collect_twogis(self.db, 'qegg', ['Qegg'], exclusions=('перепелк',),
                       fixture=self.fixture, pages=2)
        self.assertEqual(self.db.execute('SELECT title FROM mentions').fetchall(),
                         [('Свежие яйца',)])

    def test_url_and_date_are_saved(self):
        collect_twogis(self.db, 'qegg', ['Qegg'], fixture=self.fixture)
        self.assertEqual(self.db.execute('SELECT url, published FROM mentions').fetchall(),
                         [(f'https://2gis.ru/{QEGG}/reviews/r1', '2026-12-01')])


if __name__ == '__main__':
    unittest.main()
