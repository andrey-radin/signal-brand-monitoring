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
from src.pikabu import discover_pikabu
from src.records import get_record

FIXTURE = Path(__file__).with_name('pikabu.json')


class FakeMouse:
    def __init__(self):
        self.wheels = []

    def wheel(self, dx, dy):
        self.wheels.append((dx, dy))


class FakePage:
    def __init__(self, raw, *, url='https://pikabu.ru/search?q=Orbit'):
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


class PikabuTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        attach(logging.getLogger('pikabu'), expectation='EXP-DISC-055',
               anchor='src/pikabu.py#discover_pikabu')

    def raw(self, blocks):
        return {'title': 'Поиск | Пикабу', 'captcha': False, 'blocked': False, 'blocks': blocks}

    def test_fixture_saves_matching_stories_with_metadata_and_deduplicates(self):
        self.assertEqual(discover_pikabu(self.db, 'Orbit', self.fixture), (2, 2))
        evidence.assert_ok('EXP-DISC-055', predicate=lambda r: r['proof']['event'] == 'pikabu.completed'
                           and r['proof']['scanned'] == 3 and r['proof']['new_mentions'] == 2)
        first = get_record(
            self.db, 'Orbit', 'https://pikabu.ru/story/orbit_novaya_dostavka_1001')
        self.assertEqual((first['kind'], first['native_id']), ('post', '1001'))
        self.assertEqual((first['title'], first['author'], first['published']),
                         ('Orbit запустил новую доставку', 'Orbit Official', '2 часа назад'))
        self.assertEqual((first['rating'], first['metrics']), (12.0, {'views_text': '1.2K'}))
        self.assertEqual(first['body'], 'Подробности о доставке Orbit.')
        self.assertEqual((first['source_method'], first['provenance']),
                         ('fixture', {'platform': 'pikabu', 'access': 'public_web',
                                      'fixture': True}))
        self.assertTrue(first['domain'].startswith('pikabu:'))
        second = get_record(self.db, 'Orbit', 'https://pikabu.ru/story/obzor_orbit_1002')
        self.assertEqual((second['author'], second['published'], second['metrics']),
                         ('Пользователь', 'вчера', {'views_text': '890'}))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://pikabu.ru/story/foreign_1003'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)

        self.assertEqual(discover_pikabu(self.db, 'Orbit', self.fixture), (0, 0))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)

    def test_exclusions_skip_matching_text_and_topic_isolation(self):
        self.assertEqual(discover_pikabu(self.db, 'Orbit', self.fixture,
                                        exclusions=('подробности',)), (1, 1))
        self.assertIsNone(get_record(
            self.db, 'Orbit', 'https://pikabu.ru/story/orbit_novaya_dostavka_1001'))
        self.assertIsNotNone(get_record(self.db, 'Orbit', 'https://pikabu.ru/story/obzor_orbit_1002'))
        self.assertEqual(discover_pikabu(self.db, 'Other', self.fixture), (0, 0))

    def test_ready_profile_runs_through_profile_and_bounds_scrolling(self):
        block = self.fixture['items'][0]
        page = FakePage(self.raw([block]))
        context = SimpleNamespace(pages=[page])
        seen = {}

        def run(platform, action, **kwargs):
            seen['platform'] = platform
            return action(context)

        with patch('src.pikabu.profile_status', return_value={'state': 'ready'}), \
                patch('src.pikabu.run_with_profile', side_effect=run), \
                patch('src.pikabu._playwright_start') as starter:
            self.assertEqual(discover_pikabu(self.db, 'Orbit', None, scrolls=99), (1, 1))
        self.assertEqual(seen['platform'], 'pikabu')
        starter.assert_not_called()
        self.assertEqual(len(page.mouse.wheels), 4)
        self.assertEqual(page.waited, 4 * 500)
        self.assertIn('pikabu.ru/search?q=Orbit', page.goto_url)
        record = get_record(
            self.db, 'Orbit', 'https://pikabu.ru/story/orbit_novaya_dostavka_1001')
        self.assertEqual(record['source_method'], 'browser_profile')
        self.assertEqual(record['provenance']['access'], 'browser_profile')

    def test_public_fallback_uses_temporary_profile_and_cleans_up(self):
        page = FakePage(self.raw([self.fixture['items'][0]]))
        context = SimpleNamespace(pages=[page])
        cleanup = Mock()
        with patch('src.pikabu.profile_status', return_value={'state': 'missing'}), \
                patch('src.pikabu._playwright_start', return_value=(context, cleanup)) as starter:
            self.assertEqual(discover_pikabu(self.db, 'Orbit', None), (1, 1))
        self.assertEqual(starter.call_count, 1)
        self.assertTrue(starter.call_args.args[1])
        cleanup.assert_called_once()
        self.assertEqual(page.mouse.wheels, [])

    def test_blocked_empty_and_invalid_results_fail_explicitly(self):
        from src.pikabu import _live_page
        blocked = FakePage({'title': '', 'captcha': False, 'blocked': True, 'blocks': []})
        with self.assertRaisesRegex(ValueError, 'ограничил'):
            _live_page(SimpleNamespace(pages=[blocked]), 'Orbit', 1)
        captcha = FakePage({'title': '', 'captcha': True, 'blocked': False, 'blocks': []})
        with self.assertRaisesRegex(ValueError, 'капчу'):
            _live_page(SimpleNamespace(pages=[captcha]), 'Orbit', 1)
        empty = FakePage({'title': '', 'captcha': False, 'blocked': False, 'blocks': []})
        with self.assertRaisesRegex(ValueError, 'не вернул'):
            _live_page(SimpleNamespace(pages=[empty]), 'Orbit', 1)
        with self.assertRaisesRegex(ValueError, 'не вернул'):
            discover_pikabu(self.db, 'Orbit', None, page_loader=lambda query, scrolls: [])
        with self.assertRaisesRegex(ValueError, 'items'):
            discover_pikabu(self.db, 'Orbit', {'wrong': []})
        with self.assertRaisesRegex(ValueError, 'корректных'):
            discover_pikabu(self.db, 'Orbit', {'items': [
                {'href': 'https://foreign.example/story/x_1', 'text': 'Orbit'}]})

    def test_monitor_fixture_route_and_platform_error(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['pikabu'],
                                fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (2, {}))
        with patch('src.pikabu._live_blocks', side_effect=ValueError('Пикабу ограничил доступ')):
            added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['pikabu'])
        self.assertEqual((added, errors), (0, {'pikabu': 'Пикабу ограничил доступ'}))


def _raise_from_page(page):
    from src.pikabu import _live_page
    return _live_page(SimpleNamespace(pages=[page]), 'Orbit', 1)


if __name__ == '__main__':
    unittest.main()
