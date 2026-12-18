import json
import logging
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.irecommend import discover_irecommend
from src.monitor import monitor
from src.records import get_record

FIXTURE = Path(__file__).with_name('irecommend.json')


class FakePage:
    def __init__(self):
        self.url = ''
        self.goto_urls = []

    def goto(self, url, **kwargs):
        self.url = url
        self.goto_urls.append(url)

    def wait_for_selector(self, selector, **kwargs):
        return None

    def evaluate(self, script):
        if 'products' in script:
            return {'title': 'Додо | отзывы', 'products': [
                {'href': '/content/pitstsa-orbit', 'title': 'Пицца Orbit'}],
                'blocked': False, 'captcha': False}
        return [{'href': '/content/orbit-review-1', 'author': 'Sergey',
                 'title': 'Orbit вкусная', 'teaser': 'Orbit отличная пицца',
                 'text': 'Sergey\n04.01.2024\n4\nOrbit вкусная\nOrbit отличная пицца'}]


class IrecommendTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        attach(logging.getLogger('irecommend'), expectation='EXP-DISC-059',
               anchor='src/irecommend.py#discover_irecommend')

    def test_fixture_saves_reviews_with_metadata_and_deduplicates(self):
        self.assertEqual(discover_irecommend(self.db, 'Orbit', self.fixture), (1, 2))
        evidence.assert_ok('EXP-DISC-059', predicate=lambda r: r['proof']['event'] == 'irecommend.completed'
                           and r['proof']['scanned'] == 3 and r['proof']['new_mentions'] == 2)
        first = get_record(self.db, 'Orbit', 'https://irecommend.ru/content/orbit-review-1')
        self.assertEqual((first['kind'], first['native_id'], first['domain']),
                         ('review', 'orbit-review-1', 'irecommend:pitstsa-orbit'))
        self.assertEqual((first['title'], first['author'], first['rating'], first['published']),
                         ('Orbit вкусная', 'Sergey', 4.0, '04.01.2024'))
        self.assertEqual(first['body'], 'Orbit отличная пицца')
        self.assertEqual((first['source_method'], first['provenance']),
                         ('fixture', {'platform': 'irecommend', 'access': 'public_web',
                                      'fixture': True,
                                      'product': 'https://irecommend.ru/content/pitstsa-orbit'}))
        self.assertEqual(discover_irecommend(self.db, 'Orbit', self.fixture), (0, 0))

    def test_exclusions_and_topic_isolation(self):
        self.assertEqual(discover_irecommend(self.db, 'Orbit', self.fixture,
                                             exclusions=('качество',)), (1, 1))
        self.assertIsNone(get_record(self.db, 'Orbit',
                                     'https://irecommend.ru/content/orbit-review-2'))
        self.assertEqual(discover_irecommend(self.db, 'Other', self.fixture), (0, 0))

    def test_ready_profile_and_public_fallback(self):
        page = FakePage()
        context = SimpleNamespace(pages=[page])
        with patch('src.irecommend.profile_status', return_value={'state': 'ready'}), \
                patch('src.irecommend.run_with_profile',
                      side_effect=lambda platform, action: action(context)) as run:
            self.assertEqual(discover_irecommend(self.db, 'Orbit', None), (1, 1))
        self.assertEqual(run.call_args.args[0], 'irecommend')
        self.assertTrue(any('/srch?query=' in url for url in page.goto_urls))

        self.db.execute('DELETE FROM mentions')
        self.db.execute('DELETE FROM sources')
        cleanup = Mock()
        with patch('src.irecommend.profile_status', return_value={'state': 'missing'}), \
                patch('src.irecommend._playwright_start', return_value=(context, cleanup)):
            self.assertEqual(discover_irecommend(self.db, 'Orbit', None), (1, 1))
        cleanup.assert_called_once()

    def test_blocked_and_invalid_results_fail_explicitly(self):
        page = FakePage()
        with patch('src.irecommend.profile_status', return_value={'state': 'ready'}), \
                patch('src.irecommend.run_with_profile',
                      side_effect=lambda platform, action: action(SimpleNamespace(pages=[page]))), \
                patch.object(FakePage, 'evaluate', return_value={
                    'title': '', 'products': [], 'blocked': True, 'captcha': False}):
            with self.assertRaisesRegex(ValueError, 'ограничил'):
                discover_irecommend(self.db, 'Orbit', None)
        with self.assertRaisesRegex(ValueError, 'items'):
            discover_irecommend(self.db, 'Orbit', {'wrong': []})

    def test_monitor_fixture_route_and_platform_error(self):
        added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['irecommend'],
                                fixtures=FIXTURE.parent)
        self.assertEqual((added, errors), (2, {}))
        with patch('src.irecommend._live', side_effect=ValueError('IRecommend запросил капчу')):
            added, errors = monitor(self.db, 'Orbit', ['Orbit'], ['irecommend'])
        self.assertEqual((added, errors), (0, {'irecommend': 'IRecommend запросил капчу'}))


if __name__ == '__main__':
    unittest.main()
