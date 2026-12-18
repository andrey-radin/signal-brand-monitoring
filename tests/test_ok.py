import json
import logging
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests.support import attach
from tests.support import evidence
from src.monitor import monitor
from src.ok import _handles, discover_ok
from src.records import get_record

FIXTURE = Path(__file__).with_name('ok.json')


class FakeMouse:
    def __init__(self):
        self.wheels = []

    def wheel(self, dx, dy):
        self.wheels.append((dx, dy))


class FakePage:
    def __init__(self, raw, *, url='https://ok.ru/orbit'):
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


class OkTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        attach(logging.getLogger('ok'), expectation='EXP-DISC-054', anchor='src/ok.py#discover_ok')

    def raw_page(self):
        page = self.fixture['pages'][0]
        return {'title': 'Orbit Official | Группа на OK.ru',
                'missing': False, 'captcha': False, 'blocks': page['blocks']}

    def test_fixture_saves_group_posts_with_metadata_and_deduplicates(self):
        records = []
        handler = logging.Handler()
        handler.emit = records.append
        logger = logging.getLogger('ok')
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)
        self.assertEqual(discover_ok(self.db, 'Orbit', self.fixture), (1, 3))
        log = records[-1]
        self.assertEqual(log.getMessage(), 'ok.completed')
        self.assertEqual((log.groups, log.scanned, log.new_sources, log.new_mentions,
                          log.failed), (1, 3, 1, 3, False))
        evidence.assert_ok('EXP-DISC-054', predicate=lambda r: r['proof']['event'] == 'ok.completed'
                           and r['proof']['new_mentions'] == 3 and r['proof']['failed'] is False)

        first = get_record(self.db, 'Orbit', 'https://ok.ru/orbit/topic/101')
        self.assertEqual((first['kind'], first['native_id'], first['domain']),
                         ('post', '101', 'ok:orbit'))
        self.assertEqual((first['author'], first['published'], first['title']),
                         ('Orbit Official', '30 июн 2022', 'Orbit запустил новую доставку 🙌'))
        self.assertEqual(first['metrics'], {'likes': 20, 'shares': 1})
        self.assertEqual((first['source_method'], first['provenance']),
                         ('fixture', {'platform': 'ok', 'access': 'public_web',
                                      'fixture': True, 'group': 'orbit'}))

        second = get_record(self.db, 'Orbit', 'https://ok.ru/orbit/topic/102')
        self.assertEqual((second['published'], second['metrics']),
                         ('вчера', {'likes': 12, 'shares': 2, 'views': 5634}))
        third = get_record(self.db, 'Orbit', 'https://ok.ru/orbit/topic/103')
        self.assertEqual((third['published'], third['metrics']), ('12 дек 2026', {'likes': 7}))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://ok.ru/foreign/topic/201'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 3)

        self.assertEqual(discover_ok(self.db, 'Orbit', self.fixture), (0, 0))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 3)

    def test_exclusions_skip_matching_text_and_topic_isolation(self):
        self.assertEqual(discover_ok(self.db, 'Orbit', self.fixture, exclusions=('акция',)), (1, 2))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://ok.ru/orbit/topic/103'))
        self.assertIsNotNone(get_record(self.db, 'Orbit', 'https://ok.ru/orbit/topic/101'))
        self.assertEqual(discover_ok(self.db, 'Other', self.fixture), (0, 0))

    def test_ready_profile_runs_through_profile_and_bounds_scrolling(self):
        page = FakePage(self.raw_page())
        context = SimpleNamespace(pages=[page])
        seen = {}

        def run(platform, action, **kwargs):
            seen['platform'] = platform
            return action(context)

        with patch('src.ok.profile_status', return_value={'state': 'ready'}), \
                patch('src.ok.run_with_profile', side_effect=run), \
                patch('src.ok._playwright_start') as starter:
            self.assertEqual(discover_ok(self.db, 'Orbit', None, groups=['orbit'],
                                         scrolls=99), (1, 3))
        self.assertEqual(seen['platform'], 'ok')
        starter.assert_not_called()
        self.assertEqual(len(page.mouse.wheels), 4)
        self.assertEqual(page.waited, 4 * 500)
        self.assertEqual(page.goto_url, 'https://ok.ru/orbit')
        record = get_record(self.db, 'Orbit', 'https://ok.ru/orbit/topic/101')
        self.assertEqual(record['source_method'], 'browser_profile')
        self.assertEqual(record['provenance'],
                         {'platform': 'ok', 'access': 'browser_profile',
                          'engine': 'playwright', 'group': 'orbit'})

    def test_public_fallback_uses_temporary_profile_and_cleans_up(self):
        page = FakePage(self.raw_page())
        context = SimpleNamespace(pages=[page])
        cleanup = Mock()
        with patch('src.ok.profile_status', return_value={'state': 'missing'}), \
                patch('src.ok._playwright_start', return_value=(context, cleanup)) as starter:
            self.assertEqual(discover_ok(self.db, 'Orbit', None, groups=['orbit']), (1, 3))
        self.assertEqual(starter.call_count, 1)
        self.assertTrue(starter.call_args.args[1])
        cleanup.assert_called_once()
        self.assertEqual(page.mouse.wheels, [])
        record = get_record(self.db, 'Orbit', 'https://ok.ru/orbit/topic/101')
        self.assertEqual((record['source_method'], record['provenance']['access']),
                         ('public_web', 'public_web'))

    def test_missing_captcha_empty_and_invalid_inputs_fail_explicitly(self):
        missing = FakePage({'title': 'Одноклассники', 'missing': True,
                            'captcha': False, 'blocks': []})
        with patch('src.ok.profile_status', return_value={'state': 'ready'}), \
                patch('src.ok.run_with_profile',
                      side_effect=lambda platform, action: action(SimpleNamespace(pages=[missing]))):
            with self.assertRaisesRegex(ValueError, 'не найдена'):
                discover_ok(self.db, 'Orbit', None, groups=['absent'])

        captcha = FakePage({'title': '', 'missing': False, 'captcha': True, 'blocks': []})
        with patch('src.ok.profile_status', return_value={'state': 'ready'}), \
                patch('src.ok.run_with_profile',
                      side_effect=lambda platform, action: action(SimpleNamespace(pages=[captcha]))):
            with self.assertRaisesRegex(ValueError, 'капчу'):
                discover_ok(self.db, 'Orbit', None, groups=['orbit'])

        empty = FakePage({'title': 'Orbit', 'missing': False, 'captcha': False, 'blocks': []})
        with patch('src.ok.profile_status', return_value={'state': 'ready'}), \
                patch('src.ok.run_with_profile',
                      side_effect=lambda platform, action: action(SimpleNamespace(pages=[empty]))):
            with self.assertRaisesRegex(ValueError, 'не вернул публикации'):
                discover_ok(self.db, 'Orbit', None, groups=['orbit'])

        with self.assertRaisesRegex(ValueError, 'В фикстуре OK'):
            discover_ok(self.db, 'Orbit', {'items': []})
        with self.assertRaisesRegex(ValueError, 'Недопустимая группа'):
            discover_ok(self.db, 'Orbit', {'pages': [{'handle': '../etc', 'blocks': []}]})
        with patch('src.ok._site_handles', return_value=[]), \
                patch('src.ok._saved_handles', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'не найдена группа'):
                discover_ok(self.db, 'Orbit', None, queries=['orbit.example'])
        with patch('src.ok._site_handles', return_value=[]), \
                self.assertRaisesRegex(ValueError, 'капчу'):
            with patch('src.ok._live_pages', side_effect=ValueError('OK запросил капчу')):
                discover_ok(self.db, 'Orbit', None, groups=['orbit'])

    def test_handles_come_from_site_saved_sources_and_query(self):
        page = b'<a href="https://ok.ru/orbit">Orbit</a><a href="https://ok.ru/search">search</a>'
        with patch('src.ok._publisher_bytes', return_value=page):
            self.assertEqual(_handles(self.db, 'orbit', ['orbit.example'], []), ['orbit'])
        self.assertEqual(self.db.execute('SELECT source FROM social_sources').fetchall(),
                         [('orbit',)])
        with patch('src.ok._publisher_bytes', side_effect=OSError('offline')):
            self.assertEqual(_handles(self.db, 'orbit', ['orbit.example'], ['Orbit.Official']),
                             ['Orbit.Official'])
        self.assertEqual(_handles(self.db, 'orbit', ['orbit.example'], []),
                         ['orbit', 'Orbit.Official'])

    def test_handles_come_from_brand_domain_in_cards(self):
        self.db.execute('''CREATE TABLE cards (id INTEGER PRIMARY KEY, brand TEXT, name TEXT,
            address TEXT, phone TEXT, website TEXT, platform TEXT, platform_id TEXT,
            status TEXT, rating REAL, reviews INTEGER, checked INTEGER, note TEXT)''')
        self.db.execute("INSERT INTO cards(brand, name, website) VALUES ('orbit','Orbit', 'https://orbit.ru/')")
        self.db.commit()
        page = b'<a href="https://ok.ru/orbit-official">Orbit</a>'
        with patch('src.ok._publisher_bytes', return_value=page) as read:
            self.assertEqual(_handles(self.db, 'orbit', ['Orbit Brand'], []), ['orbit-official'])
        self.assertEqual(read.call_args.args[0], 'orbit.ru')

    def test_monitor_fixture_route_and_platform_error(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['ok'], fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (3, {}))
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 3)
        self.db.execute('DELETE FROM mentions')
        self.db.execute('DELETE FROM sources')
        with patch('src.ok._live_pages', side_effect=ValueError('OK запросил капчу')):
            added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['ok'])
        self.assertEqual((added, errors), (0, {'ok': 'OK запросил капчу'}))


if __name__ == '__main__':
    unittest.main()
