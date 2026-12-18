import json
import logging
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.monitor import monitor
from src.records import get_record
from src.tenchat import discover_tenchat

FIXTURE = Path(__file__).with_name('tenchat.json')


class FakeMouse:
    def __init__(self):
        self.wheels = []

    def wheel(self, dx, dy):
        self.wheels.append((dx, dy))


class FakePage:
    def __init__(self, raw, *, url='https://tenchat.ru/search?query=Orbit'):
        self.raw = raw
        self.url = url
        self.mouse = FakeMouse()
        self.waited = 0
        self.goto_url = ''

    def goto(self, url, **kwargs):
        self.goto_url = url

    def wait_for_selector(self, selector, **kwargs):
        return None

    def wait_for_timeout(self, milliseconds):
        self.waited += milliseconds

    def evaluate(self, script):
        return self.raw


class TenchatTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        attach(logging.getLogger('tenchat'), expectation='EXP-DISC-056',
               anchor='src/tenchat.py#discover_tenchat')

    def raw(self, blocks):
        return {'title': 'TenChat', 'captcha': False, 'blocks': blocks}

    def test_fixture_saves_matching_posts_with_metadata_and_deduplicates(self):
        self.assertEqual(discover_tenchat(self.db, 'Orbit', self.fixture), (2, 2))
        evidence.assert_ok('EXP-DISC-056', predicate=lambda r: r['proof']['event'] == 'tenchat.completed'
                           and r['proof']['scanned'] == 3 and r['proof']['new_mentions'] == 2)
        first = get_record(self.db, 'Orbit', 'https://tenchat.ru/post/orbit-launch-1')
        self.assertEqual((first['kind'], first['native_id']), ('post', 'orbit-launch-1'))
        self.assertTrue(first['domain'].startswith('tenchat:'))
        self.assertEqual((first['title'], first['author'], first['published']),
                         ('Orbit запуск', 'orbit', '2 часа назад'))
        self.assertEqual(first['body'], 'Подробности о запуске Orbit.')
        self.assertEqual((first['source_method'], first['provenance']),
                         ('fixture', {'platform': 'tenchat', 'access': 'browser_profile',
                                      'fixture': True}))
        second = get_record(self.db, 'Orbit', 'https://tenchat.ru/story/orbit-review-2')
        self.assertEqual((second['published'], second['body']),
                         ('вчера', 'Качество и скорость Orbit.'))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://tenchat.ru/post/foreign-3'))
        self.assertEqual(discover_tenchat(self.db, 'Orbit', self.fixture), (0, 0))

    def test_exclusions_and_topic_isolation(self):
        self.assertEqual(discover_tenchat(self.db, 'Orbit', self.fixture,
                                         exclusions=('скорость',)), (1, 1))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://tenchat.ru/story/orbit-review-2'))
        self.assertEqual(discover_tenchat(self.db, 'Other', self.fixture), (0, 0))

    def test_live_requires_ready_profile(self):
        with patch('src.tenchat.profile_status', return_value={'state': 'missing'}):
            with self.assertRaisesRegex(ValueError, 'браузерный профиль'):
                discover_tenchat(self.db, 'Orbit', None)
        with patch('src.tenchat.profile_status', return_value={'state': 'ready'}), \
                patch('src.tenchat.run_with_profile', side_effect=ValueError('сессия истекла')):
            with self.assertRaisesRegex(ValueError, 'сессия истекла'):
                discover_tenchat(self.db, 'Orbit', None)

    def test_ready_profile_runs_and_bounds_scrolling(self):
        block = self.fixture['items'][0]
        page = FakePage(self.raw([block]))
        context = SimpleNamespace(pages=[page])
        seen = {}

        def run(platform, action, **kwargs):
            seen['platform'] = platform
            return action(context)

        with patch('src.tenchat.profile_status', return_value={'state': 'ready'}), \
                patch('src.tenchat.run_with_profile', side_effect=run):
            self.assertEqual(discover_tenchat(self.db, 'Orbit', None, scrolls=99), (1, 1))
        self.assertEqual(seen['platform'], 'tenchat')
        self.assertEqual(len(page.mouse.wheels), 4)
        self.assertEqual(page.waited, 4 * 500)
        record = get_record(self.db, 'Orbit', 'https://tenchat.ru/post/orbit-launch-1')
        self.assertEqual(record['source_method'], 'browser_profile')
        self.assertEqual(record['provenance']['access'], 'browser_profile')

    def test_empty_page_fails_explicitly(self):
        page = FakePage(self.raw([]))
        with patch('src.tenchat.profile_status', return_value={'state': 'ready'}), \
                patch('src.tenchat.run_with_profile',
                      side_effect=lambda platform, action: action(SimpleNamespace(pages=[page]))):
            with self.assertRaisesRegex(ValueError, 'не вернул'):
                discover_tenchat(self.db, 'Orbit', None)
        with self.assertRaisesRegex(ValueError, 'items'):
            discover_tenchat(self.db, 'Orbit', {'wrong': []})

    def test_monitor_fixture_route_and_platform_error(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['tenchat'],
                                fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (2, {}))
        with patch('src.tenchat._live_blocks',
                   side_effect=ValueError('TenChat: требуется вход в браузерный профиль')):
            added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['tenchat'])
        self.assertEqual(added, 0)
        self.assertIn('браузерный профиль', errors['tenchat'])


if __name__ == '__main__':
    unittest.main()
