import json
import logging
import sqlite3
import unittest
from io import BytesIO
from urllib.error import HTTPError
from pathlib import Path
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.youtube import discover_youtube


class YouTubeTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.responses = json.loads(Path('tests/youtube.json').read_text(encoding='utf-8'))

    def test_replay_and_comment_only_match(self):
        attach(logging.getLogger('youtube'), expectation='EXP-DISC-002',
               anchor='src/youtube.py#discover_youtube')
        first = discover_youtube(self.db, 'Orbit', self.responses)
        self.assertEqual((first.channels, first.videos, first.comments, first.disabled), (2, 1, 1, 1))
        repeat = discover_youtube(self.db, ' ORBIT ', self.responses)
        self.assertEqual((repeat.channels, repeat.videos, repeat.comments), (0, 0, 0))
        self.assertEqual(self.db.execute('SELECT domain, url FROM mentions ORDER BY domain').fetchall(), [
            ('youtube:UC1', 'https://www.youtube.com/watch?v=video1'),
            ('youtube:UC2', 'https://www.youtube.com/watch?v=video2&lc=c2'),
        ])
        evidence.assert_ok('EXP-DISC-002', predicate=lambda r: (
            r['proof']['event'] == 'youtube.completed' and r['proof']['new_mentions'] == 0))

    def test_quota_preserves_video(self):
        self.responses['commentThreads/video1'] = {'error': {'errors': [{'reason': 'quotaExceeded'}]}}
        with self.assertRaisesRegex(ValueError, 'quotaExceeded'):
            discover_youtube(self.db, 'Orbit', self.responses)
        self.assertEqual(self.db.execute('SELECT title FROM mentions').fetchall(), [('Обзор Orbit',)])

    def test_http_quota_is_not_an_empty_result(self):
        body = BytesIO(b'{"error":{"errors":[{"reason":"quotaExceeded"}]}}')
        failure = HTTPError('https://www.googleapis.com', 403, 'Forbidden', {}, body)
        with patch.dict('os.environ', {'YOUTUBE_API_KEY': 'test-only'}), \
                patch('src.youtube.urlopen', side_effect=failure) as send:
            with self.assertRaisesRegex(ValueError, 'quotaExceeded'):
                discover_youtube(self.db, 'Пицца')
        self.assertNotIn('test-only', send.call_args.args[0].full_url)
        self.assertEqual(send.call_count, 1)

    def test_page_budget(self):
        stats = discover_youtube(self.db, 'Orbit', self.responses, comment_pages=1)
        self.assertEqual((stats.truncated, stats.comments), (1, 0))

    def test_missing_key(self):
        with patch.dict('os.environ', {'YOUTUBE_API_KEY': ''}):
            with self.assertRaisesRegex(ValueError, 'YOUTUBE_API_KEY'):
                discover_youtube(self.db, 'Orbit')
