import io
import logging
import sqlite3
import socket
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.discovery import _fetch, _publisher_bytes, direct_news
from src.monitor import monitor


class RecoveryTest(unittest.TestCase):
    def test_google_transient_retry_is_bounded(self):
        for cause in (TimeoutError(), ConnectionResetError(), socket.gaierror(11001, 'getaddrinfo failed')):
            with self.subTest(cause=type(cause).__name__), \
                    patch('src.discovery.urlopen', side_effect=[URLError(cause), io.BytesIO(b'feed')]) as fetch, \
                    patch('src.discovery.sleep'), patch('src.discovery._next_google', 0):
                self.assertEqual(_fetch('Orbit'), b'feed')
                self.assertEqual(fetch.call_count, 2)
        with patch('src.discovery.urlopen', side_effect=URLError(socket.gaierror(11001, 'offline'))) as fetch, \
                patch('src.discovery.sleep'), patch('src.discovery._next_google', 0), self.assertRaises(URLError):
            _fetch('Orbit')
        self.assertEqual(fetch.call_count, 2)
        with patch('src.discovery.urlopen', side_effect=HTTPError('https://news.google.com', 429, 'limited', {}, None)) as fetch, \
                patch('src.discovery.sleep'), patch('src.discovery._next_google', 0), self.assertRaises(HTTPError):
            _fetch('Orbit')
        self.assertEqual(fetch.call_count, 1)

    def test_dns_retry_preserves_direct_match(self):
        rss = b'<rss><channel><item><title>Nova</title><link>https://press.example/a</link></item></channel></rss>'
        with closing(sqlite3.connect(':memory:')) as db, \
                patch('src.discovery.PUBLISHERS', {'press.example': ('Press', 'https://press.example/rss')}), \
                patch('src.discovery.sleep'), \
                patch('src.discovery.urlopen', side_effect=[URLError(socket.gaierror(11001, 'offline')), io.BytesIO(rss)]) as fetch:
            self.assertEqual(direct_news(db, 'Nova', ['Nova']), [])
            self.assertEqual(db.execute('SELECT url FROM mentions').fetchall(), [('https://press.example/a',)])
            self.assertEqual(fetch.call_count, 2)
        with patch('src.discovery._publisher_request', side_effect=[socket.gaierror(11001, 'offline'), b'feed']) as fetch, \
                patch('src.discovery.sleep'):
            self.assertEqual(_publisher_bytes('press.example', 'https://press.example/rss', 100), b'feed')
            self.assertEqual(fetch.call_count, 2)

    def test_direct_feed_timeout(self):
        rss = b'<rss><channel><item><title>Nova</title><link>https://press.example/a</link></item></channel></rss>'
        with closing(sqlite3.connect(':memory:')) as db, \
                patch('src.discovery.PUBLISHERS', {'press.example': ('Press', 'https://press.example/rss')}), \
                patch('src.discovery.urlopen', side_effect=[URLError(TimeoutError()), io.BytesIO(rss)]):
            self.assertEqual(direct_news(db, 'Nova', ['Nova']), [])
            self.assertEqual(db.execute('SELECT url FROM mentions').fetchall(), [('https://press.example/a',)])

    def test_cooldown(self):
        attach(logging.getLogger('recovery'), expectation='EXP-DISC-018', anchor='src/discovery.py#google_news')
        rss = b'<rss><channel><item><title>Orbit Nova</title><link>https://press.example/a</link></item></channel></rss>'
        limited = HTTPError('https://news.google.com', 429, 'Too Many Requests', {'Retry-After': '1200'}, None)
        with tempfile.TemporaryDirectory() as folder, patch('src.discovery.time') as clock, \
                patch('src.discovery.PUBLISHERS', {'press.example': ('Press', 'https://press.example/rss')}), \
                patch('src.discovery.urlopen', side_effect=lambda *a, **kw: io.BytesIO(rss)), \
                patch('src.discovery._fetch', side_effect=[limited, b'<rss><channel/></rss>']) as fetch:
            path = Path(folder) / 'db'
            clock.return_value = 1000
            with closing(sqlite3.connect(path)) as db:
                added, errors = monitor(db, 'Orbit', ['Orbit'], ['news'])
                self.assertEqual(added, 1)
                self.assertIn('429', errors['news'])
            with closing(sqlite3.connect(path)) as db:
                clock.return_value = 2199
                added, errors = monitor(db, 'Nova', ['Nova'], ['news'])
                self.assertEqual(added, 1)
                self.assertIn('429', errors['news'])
                self.assertEqual(fetch.call_count, 1)
                evidence.assert_ok('EXP-DISC-018', predicate=lambda r: r['proof']['state'] == 'paused'
                                   and r['proof']['retry_at'] == 2200)
                clock.return_value = 2200
                self.assertEqual(monitor(db, 'Nova', ['Nova'], ['news']), (0, {}))
                self.assertEqual(fetch.call_count, 2)

    def test_repeated_limit_backoff(self):
        attach(logging.getLogger('recovery'), expectation='EXP-DISC-018', anchor='src/discovery.py#google_news')
        def limited():
            return HTTPError('https://news.google.com', 429, 'Too Many Requests', {}, None)
        with tempfile.TemporaryDirectory() as folder, patch('src.discovery.time') as clock, \
                patch('src.discovery.PUBLISHERS', {}), \
                patch('src.discovery._fetch', side_effect=[limited(), limited(), b'<rss><channel/></rss>', limited()]):
            path = Path(folder) / 'db'
            for now, expected in ((1000, (1900, 1)), (1900, (3700, 2)), (3700, (3700, 0)), (7300, (8200, 1))):
                clock.return_value = now
                with closing(sqlite3.connect(path)) as db:
                    monitor(db, 'Orbit', ['Orbit'], ['news'])
                    self.assertEqual(db.execute('SELECT retry_at, streak FROM news_limits').fetchone(), expected)

    def test_redirect_and_timeout(self):
        home = 'https://press.example/'
        with patch('src.discovery._publisher_request', side_effect=[TimeoutError(), '/rss', b'feed']) as read:
            self.assertEqual(_publisher_bytes('press.example', home, 100), b'feed')
            self.assertEqual(read.call_args.args[1], home + 'rss')
        for location in ('https://other.example/', 'http://press.example/', '/', '//localhost/'):
            with patch('src.discovery._publisher_request', return_value=location) as read, self.assertRaises(ValueError):
                _publisher_bytes('press.example', home, 100)
            self.assertEqual(read.call_count, 1)
        with patch('src.discovery._publisher_request', side_effect=TimeoutError()) as read, self.assertRaises(TimeoutError):
            _publisher_bytes('press.example', home, 100)
        self.assertEqual(read.call_count, 2)
