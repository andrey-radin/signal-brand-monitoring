import sqlite3
import unittest

from src.compare import compare_topics
from src.discovery import _normalize


class CompareTest(unittest.TestCase):
    def setUp(self):
        from anchor7.runtime import attach
        import logging
        attach(logging.getLogger('compare'), expectation='EXP-DISC-042', anchor='src/compare.py#compare_topics')
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('''
            CREATE TABLE topics (
                brand TEXT PRIMARY KEY, name TEXT NOT NULL,
                aliases TEXT NOT NULL DEFAULT '[]', exclusions TEXT NOT NULL DEFAULT '[]',
                minutes INTEGER NOT NULL DEFAULT 30, enabled INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE mentions (
                brand TEXT, url TEXT, domain TEXT, title TEXT, published TEXT,
                found_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(brand, url));
        ''')

    def _topic(self, name):
        brand = _normalize(name)
        self.db.execute('INSERT INTO topics(brand, name) VALUES(?,?)', (brand, name))
        return brand

    def _mention(self, brand, url, domain, title='Orbit', offset='-1 days'):
        self.db.execute('''INSERT INTO mentions(brand,url,domain,title,found_at)
                           VALUES(?,?,?, ?,datetime('now',?))''',
                        (brand, url, domain, title, offset))

    def test_totals_shares_platforms_and_log(self):
        orbit = self._topic('Orbit')
        other = self._topic('Other')
        self._mention(orbit, 'https://example.org/a', 'example.org', offset='-1 days')
        self._mention(orbit, 'https://example.org/b', 'example.org', offset='-2 days')
        self._mention(orbit, 'https://vk.com/wall1_1', 'vk:1', offset='-1 days')
        self._mention(other, 'https://example.org/d', 'example.org', offset='-1 days')

        with self.assertLogs('compare', level='INFO') as captured:
            result = compare_topics(self.db, ['Orbit', 'Other'], days=30)

        self.assertEqual((result['days'], result['total']), (30, 4))
        self.assertEqual([topic['brand'] for topic in result['topics']], ['orbit', 'other'])
        self.assertEqual([topic['name'] for topic in result['topics']], ['Orbit', 'Other'])
        self.assertEqual([topic['total'] for topic in result['topics']], [3, 1])
        self.assertAlmostEqual(result['topics'][0]['share'], 0.75)
        self.assertAlmostEqual(result['topics'][1]['share'], 0.25)
        self.assertAlmostEqual(sum(topic['share'] for topic in result['topics']), 1.0)
        self.assertEqual(result['topics'][0]['by_platform'], {'news': 2, 'vk': 1})
        self.assertEqual(result['topics'][1]['by_platform'], {'news': 1})
        record = captured.records[-1]
        self.assertEqual(record.getMessage(), 'compare.completed')
        self.assertEqual((record.topics, record.total, record.days), (2, 4, 30))

    def test_old_mention_outside_period_is_excluded(self):
        orbit = self._topic('Orbit')
        self._mention(orbit, 'https://example.org/new', 'example.org', offset='-1 days')
        self._mention(orbit, 'https://example.org/old', 'example.org', offset='-60 days')

        result = compare_topics(self.db, ['orbit'], days=30)
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['topics'][0]['total'], 1)
        self.assertEqual(result['topics'][0]['by_platform'], {'news': 1})

        wider = compare_topics(self.db, ['orbit'], days=90)
        self.assertEqual(wider['total'], 2)

    def test_sentiment_counts_positive_and_negative(self):
        orbit = self._topic('Orbit')
        self._mention(orbit, 'https://example.org/good', 'example.org',
                      title='Отличный сервис, всё сделали быстро')
        self._mention(orbit, 'https://example.org/bad', 'example.org',
                      title='Ужасный сервис, всё плохо')
        self._mention(orbit, 'https://example.org/plain', 'example.org',
                      title='Orbit update')

        result = compare_topics(self.db, ['orbit'], days=30)
        self.assertEqual(result['topics'][0]['sentiment'],
                         {'positive': 1, 'neutral': 1, 'negative': 1})

    def test_unknown_brand_ignored_and_empty_selection(self):
        orbit = self._topic('Orbit')
        self._mention(orbit, 'https://example.org/a', 'example.org')

        result = compare_topics(self.db, ['missing', 'Orbit', 'also-missing'], days=30)
        self.assertEqual([topic['brand'] for topic in result['topics']], ['orbit'])
        self.assertEqual(result['total'], 1)

        with self.assertLogs('compare', level='INFO') as captured:
            empty = compare_topics(self.db, [], days=30)
        self.assertEqual(empty, {'days': 30, 'total': 0, 'topics': []})
        record = captured.records[-1]
        self.assertEqual(record.getMessage(), 'compare.completed')
        self.assertEqual((record.topics, record.total, record.days), (0, 0, 30))

        quiet = self._topic('Quiet')
        zero = compare_topics(self.db, [quiet], days=30)
        self.assertEqual(zero['total'], 0)
        self.assertEqual(zero['topics'][0]['share'], 0.0)
        self.assertEqual(zero['topics'][0]['by_platform'], {})
        self.assertEqual(zero['topics'][0]['sentiment'],
                         {'positive': 0, 'neutral': 0, 'negative': 0})

    def test_archive_backlog_does_not_turn_recent_sentiment_neutral(self):
        orbit = self._topic('Orbit')
        for index in range(501):
            self._mention(orbit, f'https://example.org/old/{index}', 'example.org',
                          title='Плохой сервис', offset='-60 days')
        self._mention(orbit, 'https://example.org/recent', 'example.org',
                      title='Отличный сервис')

        for _ in range(2):
            result = compare_topics(self.db, [orbit], days=30)
            self.assertEqual(result['total'], 1)
            self.assertEqual(result['topics'][0]['sentiment'],
                             {'positive': 1, 'neutral': 0, 'negative': 0})

    def test_order_preserved_and_duplicates_not_doubled(self):
        other = self._topic('Other')
        orbit = self._topic('Orbit')
        self._mention(orbit, 'https://example.org/a', 'example.org')
        self._mention(orbit, 'https://example.org/b', 'example.org')
        self._mention(other, 'https://example.org/d', 'example.org')

        result = compare_topics(self.db, ['Orbit', 'Other', 'ORBIT', ' orbit '], days=30)
        self.assertEqual([topic['brand'] for topic in result['topics']], ['orbit', 'other'])
        self.assertEqual([topic['total'] for topic in result['topics']], [2, 1])
        self.assertEqual(result['total'], 3)
        self.assertAlmostEqual(sum(topic['share'] for topic in result['topics']), 1.0)

    def test_days_are_clamped(self):
        self.assertEqual(compare_topics(self.db, [], days=0)['days'], 1)
        self.assertEqual(compare_topics(self.db, [], days=-5)['days'], 1)
        self.assertEqual(compare_topics(self.db, [], days=99999)['days'], 3650)


if __name__ == '__main__':
    unittest.main()
