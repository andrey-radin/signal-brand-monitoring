import json
import logging
import sqlite3
import unittest
from pathlib import Path

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.discovery import discover, history
from src.telegram import discover_telegram
from src.vk import discover_vk
from src.youtube import discover_youtube


class ArchiveTest(unittest.TestCase):
    def test_shared_archive(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        discover(db, 'Orbit', Path('tests/news.xml').read_bytes())
        discover_telegram(db, 'Orbit', json.loads(Path('tests/telegram.json').read_text(encoding='utf8')))
        discover_vk(db, 'Orbit', json.loads(Path('tests/vk.json').read_text(encoding='utf8')))
        discover_youtube(db, 'Orbit', json.loads(Path('tests/youtube.json').read_text(encoding='utf8')))
        attach(logging.getLogger('history'), expectation='EXP-DISC-004', anchor='src/discovery.py#history')
        self.assertEqual(history(db, 'Venus', 'vk'), [])
        self.assertEqual([r[1] for r in history(db, 'Orbit', 'telegram')], ['telegram:17'])
        for platform, expected in [('news', ['press.example', 'press.example']),
                                   ('vk', ['vk:17', 'vk:17', 'vk:21']), ('youtube', ['youtube:UC1', 'youtube:UC2'])]:
            self.assertCountEqual([r[1] for r in history(db, 'ORBIT', platform)], expected)
        evidence.assert_ok('EXP-DISC-004', predicate=lambda r: r['proof']['rows'] == 2)
