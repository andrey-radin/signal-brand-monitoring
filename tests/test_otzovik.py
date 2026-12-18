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
from src.otzovik import discover_otzovik
from src.records import get_record

FIXTURE = Path(__file__).with_name('otzovik.json')


class FakePage:
    def __init__(self, fixture):
        self.fixture = fixture
        self.url = ''
        self.goto_urls = []

    def goto(self, url, **kwargs):
        self.url = url
        self.goto_urls.append(url)

    def wait_for_selector(self, selector, **kwargs):
        return None

    def wait_for_timeout(self, milliseconds):
        return None

    def evaluate(self, script):
        if 'products' in script:
            if 'search_text=Empty' in self.url:
                return {'title': 'Отзывы', 'products': [], 'blocked': False, 'captcha': False}
            return {'title': 'Отзывы', 'products': [
                {'href': '/reviews/pizza_dodo_picca/', 'title': 'Пицца'}], 'blocked': False,
                'captcha': False}
        if 'links' in script:
            return ['/review_101.html']
        return {'title': 'Вкусная пицца', 'author': 'Анна', 'rating': '4',
                'date': '6 дек 2021', 'pros': 'Вкусно', 'cons': 'Жирная',
                'text': 'Orbit отличная доставка.'}


class OtzovikTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        attach(logging.getLogger('otzovik'), expectation='EXP-DISC-058',
               anchor='src/otzovik.py#discover_otzovik')

    def test_fixture_saves_reviews_with_metadata_and_deduplicates(self):
        self.assertEqual(discover_otzovik(self.db, 'Orbit', self.fixture), (1, 2))
        evidence.assert_ok('EXP-DISC-058', predicate=lambda r: r['proof']['event'] == 'otzovik.completed'
                           and r['proof']['scanned'] == 3 and r['proof']['new_mentions'] == 2)
        first = get_record(self.db, 'Orbit', 'https://otzovik.com/review_101.html')
        self.assertEqual((first['kind'], first['native_id'], first['domain']),
                         ('review', '101', 'otzovik:pizza_dodo_picca'))
        self.assertEqual((first['title'], first['author'], first['rating'], first['published']),
                         ('Вкусная пицца', 'Анна', 4.0, '6 дек 2021'))
        self.assertEqual(first['body'], 'Orbit отличная доставка. Подробный текст отзыва.')
        self.assertEqual((first['source_method'], first['provenance']),
                         ('fixture', {'platform': 'otzovik', 'access': 'public_web',
                                      'fixture': True,
                                      'product': 'https://otzovik.com/reviews/pizza_dodo_picca/'}))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://otzovik.com/review_103.html'))
        self.assertEqual(discover_otzovik(self.db, 'Orbit', self.fixture), (0, 0))

    def test_exclusions_and_topic_isolation(self):
        self.assertEqual(discover_otzovik(self.db, 'Orbit', self.fixture,
                                         exclusions=('опоздал',)), (1, 1))
        self.assertIsNone(get_record(self.db, 'Orbit', 'https://otzovik.com/review_102.html'))
        self.assertEqual(discover_otzovik(self.db, 'Other', self.fixture), (0, 0))

    def test_ready_profile_runs_collection_and_public_fallback_cleans_up(self):
        page = FakePage(self.fixture)
        context = SimpleNamespace(pages=[page])
        with patch('src.otzovik.profile_status', return_value={'state': 'ready'}), \
                patch('src.otzovik.run_with_profile',
                      side_effect=lambda platform, action: action(context)) as run:
            self.assertEqual(discover_otzovik(self.db, 'Orbit', None), (1, 1))
        self.assertEqual(run.call_args.args[0], 'otzovik')
        self.assertTrue(any('search_text=' in url for url in page.goto_urls))
        record = get_record(self.db, 'Orbit', 'https://otzovik.com/review_101.html')
        self.assertEqual(record['source_method'], 'browser_profile')

        self.db.execute('DELETE FROM mentions')
        self.db.execute('DELETE FROM sources')
        cleanup = Mock()
        with patch('src.otzovik.profile_status', return_value={'state': 'missing'}), \
                patch('src.otzovik._playwright_start', return_value=(context, cleanup)):
            self.assertEqual(discover_otzovik(self.db, 'Orbit', None), (1, 1))
        cleanup.assert_called_once()

    def test_live_tries_query_variants_until_products_found(self):
        page = FakePage(self.fixture)
        context = SimpleNamespace(pages=[page])
        with patch('src.otzovik.profile_status', return_value={'state': 'ready'}), \
                patch('src.otzovik.run_with_profile',
                      side_effect=lambda platform, action: action(context)):
            self.assertEqual(discover_otzovik(
                self.db, 'Orbit', None, queries=['Empty', 'Orbit'], max_reviews=1), (1, 1))
        self.assertTrue(any('search_text=Empty' in url for url in page.goto_urls))
        self.assertTrue(any('search_text=Orbit' in url for url in page.goto_urls))

    def test_blocked_and_empty_results_fail_explicitly(self):
        blocked = FakePage(self.fixture)
        with patch('src.otzovik.profile_status', return_value={'state': 'ready'}), \
                patch('src.otzovik.run_with_profile',
                      side_effect=lambda platform, action: action(SimpleNamespace(pages=[blocked]))), \
                patch.object(FakePage, 'evaluate', return_value={
                    'title': '', 'products': [], 'blocked': True, 'captcha': False}):
            with self.assertRaisesRegex(ValueError, 'ограничил'):
                discover_otzovik(self.db, 'Orbit', None)
        with self.assertRaisesRegex(ValueError, 'items'):
            discover_otzovik(self.db, 'Orbit', {'wrong': []})

    def test_monitor_fixture_route_and_platform_error(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['otzovik'],
                                fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (2, {}))
        with patch('src.otzovik._live', side_effect=ValueError('Отзовик запросил капчу')):
            added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['otzovik'])
        self.assertEqual((added, errors), (0, {'otzovik': 'Отзовик запросил капчу'}))


if __name__ == '__main__':
    unittest.main()
