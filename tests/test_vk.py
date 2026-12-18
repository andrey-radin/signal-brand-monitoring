import json
import logging
import sqlite3
import unittest
from pathlib import Path

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.vk import discover_vk


class VKTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.responses = json.loads(Path('tests/vk.json').read_text(encoding='utf-8'))

    def test_candidates_are_not_posts(self):
        attach(logging.getLogger('vk'), expectation='EXP-DISC-003', anchor='src/vk.py#discover_vk')
        self.assertEqual(discover_vk(self.db, 'Orbit', self.responses), (2, 2))
        self.assertEqual(discover_vk(self.db, 'orbit', self.responses), (0, 0))
        self.assertEqual(self.db.execute('SELECT url FROM mentions ORDER BY url').fetchall(),
                         [('https://vk.com/wall-17_8',), ('https://vk.com/wall-17_8?reply=41',)])
        self.assertEqual(self.db.execute('SELECT domain FROM sources ORDER BY domain').fetchall(),
                         [('vk:17',), ('vk:21',)])
        evidence.assert_ok('EXP-DISC-003', predicate=lambda r: r['proof']['new_mentions'] == 0
                           and r['proof']['new_comments'] == 0)

    def test_denied_group_search_keeps_posts(self):
        self.responses['groups.search'] = {'error': {'error_code': 15}}
        with self.assertRaisesRegex(ValueError, 'groups.search.*15'):
            discover_vk(self.db, 'Orbit', self.responses)
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone(), (2,))
