import io
import logging
import os
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from anchor7.runtime import attach
from src.avito import discover_avito

FIXTURE = Path(__file__).with_name('avito.html').read_text(encoding='utf-8')
NO_NETWORK = AssertionError('Сеть запрещена в тестах')


class AvitoTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        attach(logging.getLogger('avito'), expectation='EXP-DISC-037',
               anchor='src/avito.py#discover_avito')

    def discover(self, *args, **kwargs):
        with patch('src.avito.urlopen', side_effect=NO_NETWORK):
            return discover_avito(self.db, *args, **kwargs)

    def test_fixture_saves_each_matching_listing_once(self):
        self.assertEqual(self.discover('Orbit', FIXTURE), (2, 3))
        self.assertEqual(self.discover('orbit', FIXTURE), (0, 0))
        rows = self.db.execute('SELECT url, domain, title, published FROM mentions ORDER BY url').fetchall()
        self.assertEqual([row[0] for row in rows], [
            'https://www.avito.ru/moskva/telefony/orbit_chehol_1000000003',
            'https://www.avito.ru/moskva/telefony/orbit_kabel_1000000002',
            'https://www.avito.ru/moskva/telefony/orbit_pro_1000000001',
        ])
        self.assertEqual({row[1] for row in rows}, {'avito:101', 'avito:202'})
        self.assertTrue(all(row[2] and row[3] for row in rows))

    def test_exclusions_skip_listings(self):
        other = sqlite3.connect(':memory:')
        self.addCleanup(other.close)
        with patch('src.avito.urlopen', side_effect=NO_NETWORK):
            self.assertEqual(discover_avito(other, 'Orbit', FIXTURE, exclusions=('доставка',)), (1, 2))
        self.assertEqual(other.execute('SELECT title FROM mentions ORDER BY url').fetchall(),
                         [('Orbit кабель USB-C',), ('Orbit Pro повербанк 20000 mAh',)])

    def test_live_requires_explicit_opt_in(self):
        with patch.dict(os.environ, {'AVITO_LIVE': '0'}), \
                patch('src.avito.urlopen', side_effect=NO_NETWORK):
            for live in (False, True):
                with self.assertRaisesRegex(ValueError, 'Живой запрос Avito выключен'):
                    discover_avito(self.db, 'Orbit', live=live)

    def test_captcha_html_fails_explicitly(self):
        with self.assertLogs('avito', level='INFO') as logs:
            with self.assertRaisesRegex(ValueError, 'капч'):
                discover_avito(self.db, 'Orbit', '<html><body>captcha</body></html>')
        self.assertTrue(logs.records[-1].failed)

    def test_http_403_fails_explicitly(self):
        error = HTTPError('https://www.avito.ru/all?q=Orbit', 403, 'Forbidden', {}, None)
        with patch.dict(os.environ, {'AVITO_LIVE': '1'}), \
                patch('src.avito.urlopen', side_effect=error):
            with self.assertLogs('avito', level='INFO') as logs:
                with self.assertRaisesRegex(ValueError, '403'):
                    discover_avito(self.db, 'Orbit', live=True)
        self.assertTrue(logs.records[-1].failed)

    def test_live_captcha_fails_explicitly(self):
        page = io.BytesIO('<html>Подтвердите, что вы не робот</html>'.encode())
        with patch.dict(os.environ, {'AVITO_LIVE': '1'}), \
                patch('src.avito.urlopen', return_value=page):
            with self.assertLogs('avito', level='INFO') as logs:
                with self.assertRaisesRegex(ValueError, 'капч'):
                    discover_avito(self.db, 'Orbit', live=True)
        self.assertTrue(logs.records[-1].failed)

    def test_repeated_url_is_saved_once(self):
        page = '''
        <div data-marker="item">
          <a data-marker="item-title" href="/moskva/orbit_1000000001">Orbit один</a>
          <a data-marker="seller-info/link" href="/brands/7">Магазин</a>
        </div>
        <div data-marker="item">
          <a data-marker="item-title" href="https://www.avito.ru/moskva/orbit_1000000001">Orbit два</a>
          <a data-marker="seller-info/link" href="/brands/7">Магазин</a>
        </div>'''
        self.assertEqual(self.discover('Orbit', page), (1, 1))
        self.assertEqual(self.db.execute('SELECT url, title FROM mentions').fetchall(),
                         [('https://www.avito.ru/moskva/orbit_1000000001', 'Orbit один')])

    def test_bare_listing_links_are_read(self):
        page = '<a href="https://www.avito.ru/moskva/orbit_1000000009">Orbit б/у</a>'
        self.assertEqual(self.discover('Orbit', page), (1, 1))
        self.assertEqual(self.db.execute('SELECT domain, title FROM mentions').fetchall(),
                         [('avito:1000000009', 'Orbit б/у')])

    def test_topic_isolates_mentions(self):
        self.assertEqual(self.discover('Orbit', FIXTURE, topic='Orbit Pro'), (2, 3))
        self.assertEqual(self.discover('Orbit', FIXTURE, topic='Orbit'), (0, 3))
        self.assertEqual(dict(self.db.execute('SELECT brand, count(*) FROM mentions GROUP BY brand')),
                         {'orbit pro': 3, 'orbit': 3})
