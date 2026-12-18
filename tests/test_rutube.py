import json
import logging
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from tests.support import attach
from src.monitor import monitor
from src.records import get_record
from src.rutube import discover_rutube

FIXTURE = Path(__file__).with_name('rutube.json')


class RutubeTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        attach(logging.getLogger('rutube'), expectation='EXP-DISC-052',
               anchor='src/rutube.py#discover_rutube')

    def test_fixture_saves_video_and_comment_with_provenance_and_deduplicates(self):
        with self.assertLogs('rutube', level='INFO') as captured:
            self.assertEqual(discover_rutube(self.db, 'Orbit', self.fixture), (1, 2))
        log = captured.records[-1]
        self.assertEqual(log.getMessage(), 'rutube.completed')
        self.assertEqual((log.scanned, log.new_sources, log.new_videos, log.new_comments,
                          log.new_mentions, log.failed), (4, 1, 1, 1, 2, False))
        video = get_record(self.db, 'Orbit', 'https://rutube.ru/video/orbitvideo01/')
        self.assertEqual((video['kind'], video['native_id'], video['domain']),
                         ('video', 'orbitvideo01', 'rutube:100'))
        self.assertEqual((video['author'], video['author_url'], video['source_method']),
                         ('Orbit Channel', 'https://rutube.ru/video/person/100/', 'public_web'))
        self.assertEqual((video['title'], video['body']),
                         ('Orbit — обзор доставки',
                          'Разбираем Orbit: качество, скорость и цены.'))
        self.assertEqual(video['published'], '2026-12-10T09:00:00')
        self.assertEqual(video['metrics'], {'views': 1234, 'duration': 185})
        self.assertEqual(video['provenance'], {'platform': 'rutube', 'access': 'public_web'})
        comment = get_record(
            self.db, 'Orbit', 'https://rutube.ru/video/orbitvideo01/?comment_id=orbitcomment01')
        self.assertEqual((comment['kind'], comment['native_id'], comment['domain']),
                         ('comment', 'orbitcomment01', 'rutube:100'))
        self.assertEqual((comment['author'], comment['body']),
                         ('Анна', 'Orbit отлично доставил заказ, рекомендую!'))
        self.assertEqual(comment['metrics'], {'likes': 7, 'dislikes': 0, 'replies': 1})
        self.assertEqual(comment['provenance']['video_id'], 'orbitvideo01')
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://rutube.ru/video/foreignvideo02/'))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://rutube.ru/video/hiddenvideo03/'))

        self.assertEqual(discover_rutube(self.db, 'Orbit', self.fixture), (0, 0))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)

    def test_exclusions_skip_matching_text_and_topic_isolation(self):
        count, added = discover_rutube(self.db, 'Orbit', self.fixture,
                                       exclusions=('доставил',))
        self.assertEqual((count, added), (1, 1))
        self.assertIsNotNone(get_record(self.db, 'Orbit', 'https://rutube.ru/video/orbitvideo01/'))
        self.assertIsNone(get_record(
            self.db, 'Orbit', 'https://rutube.ru/video/orbitvideo01/?comment_id=orbitcomment01'))
        self.assertEqual(discover_rutube(self.db, 'Other', self.fixture), (0, 0))

    def test_live_pagination_is_bounded_and_follows_next_links(self):
        calls = []

        def fake_json(url):
            calls.append(url)
            if '/api/search/video' in url:
                if 'page=1' in url:
                    return {'results': [self.fixture['videos'][0]],
                            'next': 'https://rutube.ru/api/search/video?query=x&page=2'}
                return {'results': [], 'next': None}
            if '/api/v3/comments/video' in url:
                if 'comment_id=' not in url:
                    return {'results': [self.fixture['comments']['orbitvideo01'][1]],
                            'next': 'https://rutube.ru/api/v3/comments/video/orbitvideo01/'
                                    '?client=wdp&comment_id=orbitcomment01'}
                return {'results': [self.fixture['comments']['orbitvideo01'][0]], 'next': None}
            raise AssertionError(url)

        with patch('src.rutube._get_json', side_effect=fake_json):
            self.assertEqual(discover_rutube(self.db, 'Orbit', None, pages=1,
                                             comment_pages=0), (1, 1))
        self.assertEqual(len(calls), 1)

        self.db.execute('DELETE FROM mentions')
        self.db.execute('DELETE FROM sources')
        self.db.commit()
        calls.clear()
        with patch('src.rutube._get_json', side_effect=fake_json):
            self.assertEqual(discover_rutube(self.db, 'Orbit', None, pages=2,
                                             comment_pages=2), (1, 2))
        self.assertEqual(sum('/api/search/video' in url for url in calls), 2)
        self.assertEqual(sum('/api/v3/comments/video' in url for url in calls), 2)
        self.assertIsNotNone(get_record(
            self.db, 'Orbit', 'https://rutube.ru/video/orbitvideo01/?comment_id=orbitcomment01'))

    def test_live_blocked_response_fails_explicitly(self):
        error = HTTPError('https://rutube.ru/api/search/video/', 429, 'Too Many', {}, None)
        with patch('src.rutube.urlopen', side_effect=error):
            with self.assertRaises(ValueError) as caught:
                discover_rutube(self.db, 'Orbit', None)
        self.assertIn('429', str(caught.exception))
        self.assertIn('ограничил', str(caught.exception))

    def test_live_404_is_an_empty_result(self):
        error = HTTPError('https://rutube.ru/api/search/video/', 404, 'Not Found', {}, None)
        with patch('src.rutube.urlopen', side_effect=error):
            self.assertEqual(discover_rutube(self.db, 'Orbit', None), (0, 0))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 0)

    def test_monitor_fixture_routes_rutube(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['rutube'], fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (2, {}))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)


if __name__ == '__main__':
    unittest.main()
