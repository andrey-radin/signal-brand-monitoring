import logging
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.habr import discover_habr
from src.monitor import monitor
from src.records import get_record

FIXTURE = Path(__file__).with_name('habr.xml')


class HabrTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.feed = FIXTURE.read_bytes()
        attach(logging.getLogger('habr'), expectation='EXP-DISC-057',
               anchor='src/habr.py#discover_habr')

    def test_feed_saves_matching_articles_with_metadata_and_deduplicates(self):
        self.assertEqual(discover_habr(self.db, 'Orbit', self.feed), (1, 2))
        evidence.assert_ok('EXP-DISC-057', predicate=lambda r: r['proof']['event'] == 'habr.completed'
                           and r['proof']['scanned'] == 3 and r['proof']['new_mentions'] == 2)
        first = get_record(self.db, 'Orbit', 'https://habr.com/ru/articles/1001/')
        self.assertEqual((first['kind'], first['native_id'], first['domain']),
                         ('article', '1001', 'habr:rss'))
        self.assertEqual((first['title'], first['author']),
                         ('Orbit запустил новую доставку', 'Orbit Author'))
        self.assertEqual(first['published'], '2026-12-14T11:00:00+03:00')
        self.assertEqual(first['body'], 'Разбираем Orbit: скорость доставки и качество сервиса.')
        self.assertEqual((first['source_method'], first['provenance']),
                         ('fixture', {'platform': 'habr', 'access': 'public_web',
                                      'feed': 'rss-search', 'fixture': True}))
        second = get_record(self.db, 'Orbit', 'https://habr.com/ru/post/1002/')
        self.assertEqual((second['author'], second['published']),
                         ('Reviewer', '2026-12-15T09:30:00+03:00'))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://habr.com/ru/articles/1003/'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)

        self.assertEqual(discover_habr(self.db, 'Orbit', self.feed), (0, 0))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)

    def test_exclusions_skip_matching_text_and_topic_isolation(self):
        self.assertEqual(discover_habr(self.db, 'Orbit', self.feed,
                                       exclusions=('доставки',)), (1, 1))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://habr.com/ru/articles/1001/'))
        self.assertIsNotNone(get_record(self.db, 'Orbit', 'https://habr.com/ru/post/1002/'))
        self.assertEqual(discover_habr(self.db, 'Other', self.feed), (0, 0))

    def test_live_feed_uses_encoded_query_and_provenance(self):
        requested = []

        def read(domain, url, limit):
            requested.append((domain, url))
            return self.feed

        with patch('src.discovery._publisher_bytes', side_effect=read):
            self.assertEqual(discover_habr(self.db, 'Orbit'), (1, 2))
        self.assertEqual(requested[0][0], 'habr.com')
        self.assertIn('q=Orbit', requested[0][1])
        record = get_record(self.db, 'Orbit', 'https://habr.com/ru/articles/1001/')
        self.assertEqual(record['source_method'], 'rss')
        self.assertEqual(record['provenance'],
                         {'platform': 'habr', 'access': 'public_web',
                          'feed': 'rss-search', 'query': 'Orbit'})

    def test_blocked_invalid_and_empty_feeds_fail_explicitly(self):
        with patch('src.discovery._publisher_bytes', side_effect=OSError('offline')):
            with self.assertRaisesRegex(ValueError, 'недоступен'):
                discover_habr(self.db, 'Orbit')
        with self.assertRaisesRegex(ValueError, 'не RSS'):
            discover_habr(self.db, 'Orbit', b'<html>blocked</html>')
        with self.assertRaisesRegex(ValueError, 'не вернул статьи'):
            discover_habr(self.db, 'Orbit', b'<rss><channel></channel></rss>')
        with self.assertRaisesRegex(ValueError, 'байтах'):
            discover_habr(self.db, 'Orbit', 'not-bytes')

    def test_monitor_fixture_route_and_platform_error(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['habr'],
                                fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (2, {}))
        with patch('src.discovery._publisher_bytes', side_effect=OSError('offline')):
            added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['habr'])
        self.assertEqual(added, 0)
        self.assertIn('недоступен', errors['habr'])


if __name__ == '__main__':
    unittest.main()
