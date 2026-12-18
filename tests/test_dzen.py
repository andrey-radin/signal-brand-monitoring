import json
import logging
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import quote

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.dzen import _collect_live_page, discover_dzen
from src.monitor import monitor
from src.records import get_record

FIXTURE = Path(__file__).with_name('dzen.json')


class FakeMouse:
    def __init__(self):
        self.wheels = []

    def wheel(self, dx, dy):
        self.wheels.append((dx, dy))


class FakePage:
    def __init__(self, items, *, url='https://dzen.ru/search?query=Orbit', error=None):
        self.items = items
        self.url = url
        self.error = error
        self.mouse = FakeMouse()
        self.waited = 0
        self.goto_url = ''

    def goto(self, url, **kwargs):
        self.goto_url = url

    def wait_for_selector(self, selector, **kwargs):
        if self.error:
            raise self.error

    def wait_for_timeout(self, milliseconds):
        self.waited += milliseconds

    def evaluate(self, script):
        return self.items


class DzenTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        attach(logging.getLogger('dzen'), expectation='EXP-DISC-053',
               anchor='src/dzen.py#discover_dzen')

    def test_fixture_saves_article_and_video_with_provenance_and_deduplicates(self):
        self.assertEqual(discover_dzen(self.db, 'Orbit', self.fixture), (2, 2))
        latest = evidence.assert_ok(
            'EXP-DISC-053',
            predicate=lambda r: r['proof']['event'] == 'dzen.completed'
            and r['proof']['scanned'] == 3 and r['proof']['new_sources'] == 2
            and r['proof']['new_articles'] == 1 and r['proof']['new_videos'] == 1
            and r['proof']['new_mentions'] == 2 and r['proof']['failed'] is False)
        self.assertEqual(latest['proof']['new_mentions'], 2)

        article = get_record(self.db, 'Orbit', 'https://dzen.ru/a/orbitarticle01')
        self.assertEqual((article['kind'], article['native_id']),
                         ('article', 'orbitarticle01'))
        self.assertEqual((article['title'], article['author'], article['published']),
                         ('Orbit: обзор доставки', 'Орбита Блог', '2 дня назад'))
        self.assertIn('скорость доставки', article['body'])
        self.assertEqual((article['source_method'], article['provenance']),
                         ('fixture', {'platform': 'dzen', 'access': 'public_web', 'fixture': True}))
        self.assertTrue(article['domain'].startswith('dzen:'))

        video = get_record(self.db, 'Orbit', 'https://dzen.ru/video/watch/orbitvideo01')
        self.assertEqual((video['kind'], video['native_id']),
                         ('video', 'orbitvideo01'))
        self.assertEqual((video['title'], video['author'], video['published']),
                         ('Orbit — тест пиццы', 'Orbit Кухня', '1 неделю назад'))
        self.assertEqual(video['metrics'], {'views_text': '54,9 тыс', 'duration': '12:30'})
        self.assertEqual(video['source_method'], 'fixture')
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://dzen.ru/a/foreign02'))
        self.assertEqual(len(self.db.execute('SELECT * FROM sources').fetchall()), 2)

        self.assertEqual(discover_dzen(self.db, 'Orbit', self.fixture), (0, 0))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)

    def test_exclusions_skip_matching_text_and_topic_isolation(self):
        self.assertEqual(discover_dzen(self.db, 'Orbit', self.fixture,
                                       exclusions=('доставки',)), (1, 1))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://dzen.ru/a/orbitarticle01'))
        self.assertIsNotNone(get_record(
            self.db, 'Orbit', 'https://dzen.ru/video/watch/orbitvideo01'))
        self.assertEqual(discover_dzen(self.db, 'Other', self.fixture), (0, 0))

    def test_live_profile_ready_uses_profile_and_bounds_scrolling(self):
        page = FakePage(self.fixture['items'])
        context = SimpleNamespace(pages=[page])
        seen = {}

        def run(platform, action, **kwargs):
            seen['platform'] = platform
            return action(context)

        with patch('src.dzen.profile_status', return_value={'state': 'ready'}), \
                patch('src.dzen.run_with_profile', side_effect=run), \
                patch('src.dzen._playwright_start') as starter:
            self.assertEqual(discover_dzen(self.db, 'Orbit', None, queries=['Orbit'],
                                           scrolls=99), (2, 2))
        self.assertEqual(seen['platform'], 'dzen')
        starter.assert_not_called()
        self.assertEqual(len(page.mouse.wheels), 4)
        self.assertEqual(page.waited, 4 * 400)
        self.assertEqual(page.goto_url, 'https://dzen.ru/search?query=' + quote('Orbit', safe=''))
        video = get_record(self.db, 'Orbit', 'https://dzen.ru/video/watch/orbitvideo01')
        self.assertEqual(video['source_method'], 'browser_profile')
        self.assertEqual(video['provenance'],
                         {'platform': 'dzen', 'access': 'browser_profile',
                          'engine': 'playwright', 'query': 'Orbit'})

    def test_live_public_browser_uses_temporary_profile_and_cleans_up(self):
        page = FakePage(self.fixture['items'])
        context = SimpleNamespace(pages=[page])
        cleanup = Mock()
        with patch('src.dzen.profile_status', return_value={'state': 'missing'}), \
                patch('src.dzen._playwright_start', return_value=(context, cleanup)) as starter:
            self.assertEqual(discover_dzen(self.db, 'Orbit', None, queries=['Orbit']), (2, 2))
        self.assertEqual(starter.call_count, 1)
        self.assertTrue(starter.call_args.args[1])
        cleanup.assert_called_once()
        self.assertEqual(page.mouse.wheels, [])
        article = get_record(self.db, 'Orbit', 'https://dzen.ru/a/orbitarticle01')
        self.assertEqual(article['source_method'], 'public_web')
        self.assertEqual(article['provenance'],
                         {'platform': 'dzen', 'access': 'public_web',
                          'engine': 'playwright', 'query': 'Orbit'})

    def test_empty_blocked_and_invalid_results_fail_explicitly(self):
        with self.assertRaisesRegex(ValueError, 'не вернул'):
            discover_dzen(self.db, 'Orbit', None, page_loader=lambda query, scrolls: [])
        with self.assertRaisesRegex(ValueError, 'items'):
            discover_dzen(self.db, 'Orbit', {'wrong': []})
        with self.assertRaisesRegex(ValueError, 'корректных'):
            discover_dzen(self.db, 'Orbit', {'items': [
                {'url': 'https://foreign.example/a/1', 'title': 'Orbit'}]})

        captcha_page = FakePage([], url='https://dzen.ru/search?captcha=1')
        captcha_context = SimpleNamespace(pages=[captcha_page])
        with patch('src.dzen.profile_status', return_value={'state': 'ready'}), \
                patch('src.dzen.run_with_profile',
                      side_effect=lambda platform, action: action(captcha_context)):
            with self.assertRaisesRegex(ValueError, 'капчу'):
                discover_dzen(self.db, 'Orbit', None)
        self.assertEqual(captcha_page.mouse.wheels, [])

        page = FakePage([])
        with self.assertRaisesRegex(ValueError, 'не вернул'):
            _collect_live_page(SimpleNamespace(pages=[page]), 'Orbit', 1)

    def test_monitor_fixture_route_and_explicit_platform_error(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['dzen'],
                                fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (2, {}))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)
        self.db.execute('DELETE FROM mentions')
        self.db.execute('DELETE FROM sources')
        with patch('src.dzen._live_items', side_effect=ValueError('Дзен запросил капчу')):
            added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['dzen'])
        self.assertEqual((added, errors), (0, {'dzen': 'Дзен запросил капчу'}))


if __name__ == '__main__':
    unittest.main()
