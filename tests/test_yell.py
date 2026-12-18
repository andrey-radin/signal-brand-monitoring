import json
import logging
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.monitor import monitor
from src.records import get_record
from src.yell import discover_yell

FIXTURE = Path(__file__).with_name('yell.json')
COMPANY = 'https://www.yell.ru/moscow/com/orbit-pizza_123/reviews/'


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
        self.goto_urls = []

    def goto(self, url, **kwargs):
        self.url = url
        self.goto_urls.append(url)

    def wait_for_selector(self, selector, **kwargs):
        return None

    def wait_for_timeout(self, milliseconds):
        self.waited += milliseconds

    def evaluate(self, script):
        if 'companies' in script:
            return {'title': 'Yell', 'companies': [
                {'href': '/moscow/com/orbit-pizza_123/reviews/', 'title': '2 отзыва'}],
                'blocked': False, 'captcha': False}
        return {'name': 'Orbit Пицца', 'blocks': [
            {'text': self.fixture['items'][0]['text']},
            {'text': self.fixture['items'][1]['text']}],
            'blocked': False, 'captcha': False}


class YellTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        attach(logging.getLogger('yell'), expectation='EXP-DISC-064',
               anchor='src/yell.py#discover_yell')

    def test_fixture_saves_matching_reviews_with_metadata_and_deduplicates(self):
        self.assertEqual(discover_yell(self.db, 'Orbit', self.fixture), (1, 2))
        evidence.assert_ok('EXP-DISC-064', predicate=lambda r: r['proof']['event'] == 'yell.completed'
                           and r['proof']['scanned'] == 3 and r['proof']['new_mentions'] == 2)
        url = self.db.execute('SELECT url FROM mentions ORDER BY rowid LIMIT 1').fetchone()[0]
        first = get_record(self.db, 'Orbit', url)
        self.assertEqual((first['kind'], first['domain']), ('review', 'yell:123'))
        self.assertEqual(first['author'], 'Анна')
        self.assertEqual(first['rating'], 5.0)
        self.assertEqual(first['published'], '16 июля 2026 18:34')
        self.assertEqual(first['title'], 'Orbit отличная пицца')
        self.assertEqual(first['body'], 'Orbit отличная пицца')
        self.assertRegex(first['native_id'], r'^[0-9a-f]{16}$')
        self.assertEqual(first['provenance'], {
            'platform': 'yell', 'access': 'public_web', 'fixture': True, 'company': COMPANY})
        self.assertEqual(discover_yell(self.db, 'Orbit', self.fixture), (0, 0))

    def test_exclusions_and_topic_isolation(self):
        self.assertEqual(discover_yell(self.db, 'Orbit', self.fixture,
                                       exclusions=('задержалась',)), (1, 1))
        self.assertEqual(discover_yell(self.db, 'Other', self.fixture), (0, 0))

    def test_ready_profile_runs_and_bounds_scrolling(self):
        page = FakePage(self.fixture)
        context = SimpleNamespace(pages=[page])
        seen = {}

        def run(platform, action, **kwargs):
            seen['platform'] = platform
            return action(context)

        with patch('src.yell.profile_status', return_value={'state': 'ready'}), \
                patch('src.yell.run_with_profile', side_effect=run), \
                patch('src.yell._playwright_start') as starter:
            self.assertEqual(discover_yell(self.db, 'Orbit', None, scrolls=99), (1, 2))
        self.assertEqual(seen['platform'], 'yell')
        starter.assert_not_called()
        self.assertEqual(len(page.mouse.wheels), 4)
        url = self.db.execute('SELECT url FROM mentions ORDER BY rowid LIMIT 1').fetchone()[0]
        record = get_record(self.db, 'Orbit', url)
        self.assertEqual(record['source_method'], 'browser_profile')

    def test_public_fallback_cleans_up(self):
        page = FakePage(self.fixture)
        context = SimpleNamespace(pages=[page])
        cleanup = Mock()
        with patch('src.yell.profile_status', return_value={'state': 'missing'}), \
                patch('src.yell._playwright_start', return_value=(context, cleanup)):
            self.assertEqual(discover_yell(self.db, 'Orbit', None), (1, 2))
        cleanup.assert_called_once()

    def test_blocked_empty_and_invalid_pages_fail_explicitly(self):
        page = FakePage(self.fixture)
        context = SimpleNamespace(pages=[page])
        for raw, message in (({'title': '', 'companies': [], 'blocked': True, 'captcha': False},
                              'ограничил'),
                             ({'title': '', 'companies': [], 'blocked': False, 'captcha': True},
                              'капчу'),
                             ({'title': '', 'companies': [], 'blocked': False, 'captcha': False},
                              'не вернул компании')):
            with patch('src.yell.profile_status', return_value={'state': 'ready'}), \
                    patch('src.yell.run_with_profile',
                          side_effect=lambda platform, action: action(context)), \
                    patch.object(FakePage, 'evaluate', return_value=raw):
                with self.assertRaisesRegex(ValueError, message):
                    discover_yell(self.db, 'Orbit', None)
        with self.assertRaisesRegex(ValueError, 'items'):
            discover_yell(self.db, 'Orbit', {'wrong': []})

    def test_monitor_fixture_route_and_platform_error(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['yell'],
                                fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (2, {}))
        with patch('src.yell._live', side_effect=ValueError('Yell запросил капчу')):
            added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['yell'])
        self.assertEqual((added, errors), (0, {'yell': 'Yell запросил капчу'}))


if __name__ == '__main__':
    unittest.main()
