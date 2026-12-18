import logging
import unittest

from anchor7.runtime import attach
from src.sources import configured_package, default_package, get_source, packages, sources


class SourcesTest(unittest.TestCase):
    def setUp(self):
        attach(logging.getLogger('sources'), expectation='EXP-DISC-047',
               anchor='src/sources.py#configured_package')

    def test_catalog_has_russian_social_and_review_platforms_with_honest_modes(self):
        rows = sources()
        keys = {row['key'] for row in rows}
        self.assertEqual(len(rows), len(keys))
        required = {'news', 'vk', 'telegram', 'youtube', 'dzen', 'ok', 'rutube', 'tenchat',
                    'max', 'yandex', '2gis', 'google_maps', 'avito', 'otzovik',
                    'irecommend', 'flamp', 'zoon', 'yell', 'wildberries', 'ozon',
                    'yandex_market', 'prodoctorov', 'dreamjob', 'pikabu', 'tiktok'}
        self.assertTrue(required <= keys, required - keys)
        for row in rows:
            self.assertEqual(set(row) >= {'key', 'name', 'category', 'packages', 'access',
                                          'status', 'kinds', 'capabilities', 'login_url',
                                          'note'}, True, row)
            self.assertIn(row['status'], ('connected', 'planned'))
            self.assertTrue(row['access'] and row['kinds'] and row['capabilities'], row['key'])
            if 'browser_profile' in row['access']:
                self.assertTrue(row['login_url'], row['key'])
        connected = {row['key'] for row in rows if row['status'] == 'connected'}
        self.assertEqual(connected, {'news', 'vk', 'telegram', 'youtube', 'dzen', 'ok',
                                     'yandex', '2gis', 'avito', 'rutube', 'pikabu',
                                     'tenchat', 'habr', 'otzovik', 'irecommend',
                                     'yandex_business', 'yell', 'google_maps'})

    def test_packages_cover_catalog_and_core_is_social_plus_reviews(self):
        catalog = {row['key'] for row in sources()}
        all_packages = packages()
        self.assertEqual(set(all_packages) >= {'core', 'reviews', 'commerce', 'longtail', 'global'},
                         True)
        for name, keys in all_packages.items():
            self.assertTrue(keys, name)
            self.assertTrue(set(keys) <= catalog, name)
            self.assertEqual(len(keys), len(set(keys)), name)
        core = default_package('core')
        for key in ('news', 'vk', 'telegram', 'youtube', 'dzen', 'ok', 'rutube', 'tenchat',
                    'max', 'yandex', '2gis', 'google_maps', 'avito', 'otzovik',
                    'irecommend', 'flamp', 'zoon', 'yell'):
            self.assertIn(key, core)
        self.assertEqual(default_package(), core)

    def test_configured_package_contains_only_connected_platforms_and_logs(self):
        core = default_package('core')
        with self.assertLogs('sources', level='INFO') as captured:
            configured = configured_package('core')
        self.assertTrue(set(configured) <= set(core))
        statuses = {row['key']: row['status'] for row in sources()}
        self.assertTrue(configured)
        self.assertTrue(all(statuses[key] == 'connected' for key in configured))
        for planned in ('max',):
            self.assertNotIn(planned, configured)
        self.assertIn('rutube', configured)
        self.assertIn('ok', configured)
        self.assertIn('tenchat', configured)
        self.assertIn('otzovik', configured)
        self.assertIn('irecommend', configured)
        self.assertIn('pikabu', configured_package('longtail'))
        record = captured.records[-1]
        self.assertEqual(record.getMessage(), 'sources.loaded')
        self.assertEqual((record.package, record.package_size, record.configured),
                         ('core', len(core), len(configured)))
        for package in packages():
            self.assertTrue(set(configured_package(package)) <= set(default_package(package)))

    def test_get_source_returns_copy_and_rejects_unknown_keys(self):
        first = get_source('vk')
        first['access'].append('tampered')
        first['name'] = 'changed'
        second = get_source('VK')
        self.assertEqual(second['key'], 'vk')
        self.assertNotIn('tampered', second['access'])
        self.assertNotEqual(second['name'], 'changed')
        for bad in ('unknown', '../vk', '', 'vk/../ok'):
            with self.assertRaises(ValueError):
                get_source(bad)
        with self.assertRaises(ValueError):
            default_package('unknown')
        with self.assertRaises(ValueError):
            configured_package('../core')


if __name__ == '__main__':
    unittest.main()
