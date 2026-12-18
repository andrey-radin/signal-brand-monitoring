import json
import logging
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.schedule import _init, _save, run_due


class ScheduleTest(unittest.TestCase):
    def test_restart_and_revisit(self):
        attach(logging.getLogger('schedule'), expectation='EXP-DISC-007', anchor='src/schedule.py#run_due')
        with tempfile.TemporaryDirectory() as folder, patch('src.schedule.time') as clock:
            root = Path(folder)
            path = root / 'topics.db'
            (root / 'news.xml').write_bytes(Path('tests/news.xml').read_bytes())
            clock.return_value = 1800000000
            with closing(sqlite3.connect(path)) as db:
                _init(db)
                _save(db, 'Mars', ['Orbit'], ['ЦЕНЫ'], 2, ['vk', 'news'])
                self.assertEqual(run_due(db, root), (2, 1, 1))
                self.assertEqual(db.execute('SELECT brand,url FROM mentions').fetchall(),
                                 [('mars', 'https://example.org/a')])
            with closing(sqlite3.connect(path)) as db:
                _init(db)
                clock.return_value += 119
                self.assertEqual(run_due(db, root), (0, 0, 0))
                clock.return_value += 1
                vk = json.loads(Path('tests/vk.json').read_text(encoding='utf8'))
                vk_file = root / 'vk.json'
                vk_file.write_text(json.dumps(vk), encoding='utf8')
                self.assertEqual(run_due(db, root), (2, 2, 0))
                vk['wall.search'] = vk['newsfeed.search']
                vk['wall.search']['response']['items'][0]['id'] = 99
                vk['newsfeed.search'] = {'response': {'items': []}}
                vk_file.write_text(json.dumps(vk), encoding='utf8')
                clock.return_value += 120
                self.assertEqual(run_due(db, root), (2, 2, 0))
                self.assertIn(('https://vk.com/wall-17_99',), db.execute('SELECT url FROM mentions').fetchall())
                clock.return_value += 120
                self.assertEqual(run_due(db, root), (2, 0, 0))
                self.assertEqual(db.execute('''SELECT source, added, error IS NOT NULL FROM runs
                                               WHERE platform='vk' ORDER BY id''').fetchall(),
                                 [(None, 0, 1), (None, 2, 0), ('vk:17', 2, 0), ('vk:21', 0, 0)])
                evidence.assert_ok('EXP-DISC-007', predicate=lambda r: r['proof']['checked'] == 2)
