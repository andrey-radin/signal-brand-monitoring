import json
import logging
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.google_maps import discover_google_maps
from src.monitor import monitor
from src.records import get_record

FIXTURE = Path(__file__).with_name('google_maps.json')


class FakeMouse:
    def __init__(self):
        self.wheels = []

    def wheel(self, dx, dy):
        self.wheels.append((dx, dy))


class FakePage:
    def __init__(self, fixture):
        self.fixture = fixture
        self.url = ''
        self.mouse = FakeMouse()
        self.waited = 0

    def goto(self, url, **kwargs):
        self.url = url

    def wait_for_selector(self, selector, **kwargs):
        return None

    def wait_for_timeout(self, milliseconds):
        self.waited += milliseconds

    def evaluate(self, script):
        return {'title': 'Google Карты', 'places': self.fixture['items'],
                'consent': False, 'captcha': False, 'blocked': False}


class GoogleMapsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        attach(logging.getLogger('google_maps'), expectation='EXP-DISC-065',
               anchor='src/google_maps.py#discover_google_maps')

    def test_fixture_saves_place_cards_with_metadata_and_deduplicates(self):
        self.assertEqual(discover_google_maps(self.db, 'Orbit', self.fixture), (2, 2))
        evidence.assert_ok('EXP-DISC-065', predicate=lambda r: r['proof']['event'] == 'google_maps.completed'
                           and r['proof']['scanned'] == 3 and r['proof']['new_mentions'] == 2)
        rows = self.db.execute('SELECT url FROM mentions ORDER BY rowid').fetchall()
        first = get_record(self.db, 'Orbit', rows[0][0])
        self.assertEqual((first['kind'], first['native_id']), ('listing', 'ChIJabc'))
        self.assertEqual((first['title'], first['author'], first['rating']),
                         ('Orbit Пицца', 'Orbit Пицца', 4.5))
        self.assertIn('Озёрная ул., 18', first['body'])
        self.assertTrue(first['domain'].startswith('google_maps:'))
        self.assertEqual((first['source_method'], first['provenance']['access']),
                         ('fixture', 'public_web'))
        self.assertTrue(first['provenance']['fixture'])
        self.assertEqual(discover_google_maps(self.db, 'Orbit', self.fixture), (0, 0))

    def test_exclusions_and_topic_isolation(self):
        self.assertEqual(discover_google_maps(self.db, 'Orbit', self.fixture,
                                              exclusions=('западная',)), (1, 1))
        self.assertEqual(discover_google_maps(self.db, 'Other', self.fixture), (0, 0))

    def test_ready_profile_runs_and_bounds_scrolling(self):
        page = FakePage(self.fixture)
        context = SimpleNamespace(pages=[page])
        seen = {}

        def run(platform, action, **kwargs):
            seen['platform'] = platform
            return action(context)

        with patch('src.google_maps.profile_status', return_value={'state': 'ready'}), \
                patch('src.google_maps.run_with_profile', side_effect=run), \
                patch('src.google_maps._playwright_start') as starter:
            self.assertEqual(discover_google_maps(self.db, 'Orbit', None, scrolls=99), (2, 2))
        self.assertEqual(seen['platform'], 'google_maps')
        starter.assert_not_called()
        self.assertEqual(len(page.mouse.wheels), 4)

    def test_public_fallback_cleans_up(self):
        page = FakePage(self.fixture)
        context = SimpleNamespace(pages=[page])
        cleanup = Mock()
        with patch('src.google_maps.profile_status', return_value={'state': 'missing'}), \
                patch('src.google_maps._playwright_start', return_value=(context, cleanup)):
            self.assertEqual(discover_google_maps(self.db, 'Orbit', None), (2, 2))
        cleanup.assert_called_once()

    def test_restricted_empty_and_invalid_pages_fail_explicitly(self):
        for raw, message in (({'title': '', 'places': [], 'consent': True,
                               'captcha': False, 'blocked': False}, 'согласие'),
                             ({'title': '', 'places': [], 'consent': False,
                               'captcha': True, 'blocked': False}, 'капчу'),
                             ({'title': '', 'places': [], 'consent': False,
                               'captcha': False, 'blocked': True}, 'ограничил'),
                             ({'title': '', 'places': [], 'consent': False,
                               'captcha': False, 'blocked': False}, 'не вернул организации')):
            page = FakePage(self.fixture)
            with patch('src.google_maps.profile_status', return_value={'state': 'ready'}), \
                    patch('src.google_maps.run_with_profile',
                          side_effect=lambda platform, action: action(SimpleNamespace(pages=[page]))), \
                    patch.object(FakePage, 'evaluate', return_value=raw):
                with self.assertRaisesRegex(ValueError, message):
                    discover_google_maps(self.db, 'Orbit', None)
        with self.assertRaisesRegex(ValueError, 'items'):
            discover_google_maps(self.db, 'Orbit', {'wrong': []})

    def test_monitor_fixture_route_and_platform_error(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['google_maps'],
                                fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (2, {}))
        with patch('src.google_maps._live', side_effect=ValueError('Google Maps запросил капчу')):
            added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['google_maps'])
        self.assertEqual((added, errors), (0, {'google_maps': 'Google Maps запросил капчу'}))


if __name__ == '__main__':
    unittest.main()
