import io
import sqlite3
import socket
import unittest
from contextlib import closing
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from anchor7.testing import evidence
from src.monitor import monitor


class NewsVariantsTest(unittest.TestCase):
    def test_failed_query_keeps_later_alias_and_replay(self):
        feed = b'<rss><channel><item><title>Nova launch</title><link>https://press.example/a</link><source url="https://press.example">Press</source></item></channel></rss>'
        for failure in (URLError(socket.gaierror(11001, 'getaddrinfo failed')),
                        ValueError('Invalid RSS response')):
            with self.subTest(failure=type(failure).__name__), closing(sqlite3.connect(':memory:')) as db, \
                    patch('src.monitor.direct_news', return_value=[]), \
                    patch('src.discovery._fetch', side_effect=[failure, feed, failure, feed]) as fetch, \
                    evidence('EXP-DISC-032', anchor='src/monitor.py#monitor',
                             proof={'event': 'monitor.completed', 'alias_saved': True,
                                    'replay_added': 0, 'failure_retained': True}) as proof:
                added, errors = monitor(db, 'Orbit', ['Orbit', 'Nova'], ['news'])
                self.assertEqual(added, 1)
                self.assertIn(str(failure), errors['news'])
                self.assertEqual(db.execute('SELECT brand,url FROM mentions').fetchall(),
                                 [('orbit', 'https://press.example/a')])
                added, errors = monitor(db, 'Orbit', ['Orbit', 'Nova'], ['news'])
                self.assertEqual(added, 0)
                self.assertIn(str(failure), errors['news'])
                self.assertEqual(fetch.call_count, 4)
            proof.assert_ok()

    def test_limit_stops_network_but_keeps_direct_match(self):
        feed = b'<rss><channel><item><title>Nova</title><link>https://press.example/a</link></item></channel></rss>'
        limited = HTTPError('https://news.google.com', 429, 'limited', {'Retry-After': '1200'}, None)
        with closing(sqlite3.connect(':memory:')) as db, \
                patch('src.discovery.time', return_value=1000), \
                patch('src.discovery.PUBLISHERS', {'press.example': ('Press', 'https://press.example/rss')}), \
                patch('src.discovery.urlopen', side_effect=lambda *a, **kw: io.BytesIO(feed)), \
                patch('src.discovery._fetch', side_effect=limited) as fetch:
            added, errors = monitor(db, 'Orbit', ['Orbit', 'Nova'], ['news'])
            self.assertEqual(added, 1)
            self.assertIn('429', errors['news'])
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(db.execute('SELECT retry_at FROM news_limits').fetchone(), (2200,))
