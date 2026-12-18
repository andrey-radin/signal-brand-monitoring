import json
import logging
import sqlite3
import unittest
from pathlib import Path

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.telegram import _request, discover_telegram


class TelegramTest(unittest.TestCase):
    def test_free_public_search(self):
        request = _request('Orbit')
        self.assertIsNone(request.allow_paid_stars)
        self.assertEqual(request.query, 'Orbit')
        attach(logging.getLogger('telegram'), expectation='EXP-DISC-005',
               anchor='src/telegram.py#discover_telegram')
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        response = json.loads(Path('tests/telegram.json').read_text(encoding='utf8'))
        self.assertEqual(discover_telegram(db, 'Orbit', response), (1, 1))
        response['chats'][0]['username'] = 'renamed_channel'
        self.assertEqual(discover_telegram(db, 'orbit', response), (0, 0))
        self.assertEqual(db.execute('SELECT domain, url FROM mentions').fetchall(),
                         [('telegram:17', 'https://t.me/renamed_channel/1')])
        evidence.assert_ok('EXP-DISC-005', predicate=lambda r: r['proof']['new_mentions'] == 0)
