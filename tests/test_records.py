import logging
import sqlite3
import unittest

from anchor7.runtime import attach
from src.discovery import _schema
from src.records import (RECORD_COLUMNS, get_record, init_records, record_kinds,
                         save_record, source_methods)


class RecordsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        attach(logging.getLogger('records'), expectation='EXP-DISC-048',
               anchor='src/records.py#save_record')
        self.db.execute('''CREATE TABLE mentions (
            brand TEXT, url TEXT, domain TEXT, title TEXT, published TEXT,
            found_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(brand, url))''')

    def legacy(self, brand='орбита', url='https://example.org/a', domain='example.org',
               title='Старая публикация', published='2026-12-01'):
        self.db.execute('''INSERT INTO mentions(brand,url,domain,title,published)
                           VALUES(?,?,?,?,?)''', (brand, url, domain, title, published))
        self.db.commit()

    def test_migration_preserves_legacy_rows_and_is_idempotent(self):
        self.legacy()
        added = init_records(self.db)
        self.assertTrue(set(RECORD_COLUMNS) <= set(added))
        self.assertEqual(init_records(self.db), [])
        columns = {row[1] for row in self.db.execute('PRAGMA table_info(mentions)')}
        self.assertTrue(set(RECORD_COLUMNS) <= columns)
        record = get_record(self.db, 'Орбита', 'https://example.org/a')
        self.assertIsNotNone(record)
        self.assertEqual((record['title'], record['published'], record['domain']),
                         ('Старая публикация', '2026-12-01', 'example.org'))
        self.assertEqual((record['kind'], record['source_method'], record['author'], record['body']),
                         ('mention', 'unknown', '', ''))
        self.assertEqual((record['media'], record['metrics'], record['provenance']),
                         ([], {}, {}))
        self.assertFalse(record['deleted'])
        self.assertTrue(record['found_at'])
        self.assertEqual(record_kinds()[0], 'mention')
        self.assertEqual(source_methods()[0], 'unknown')

    def test_rich_record_update_preserves_found_at_and_isolates_topics(self):
        saved = save_record(
            self.db, ' Орбита ', 'https://vk.com/wall-1_2?reply=3', 'vk:1',
            title='Комментарий', published='2026-12-16T10:00:00', kind='comment',
            native_id='3', author='Анна', author_url='https://vk.com/anna',
            body='Отличная доставка', media=['https://img.example/1.jpg'],
            metrics={'likes': 4, 'comments': 1}, rating=4.5,
            reply_text='Спасибо!', reply_at='2026-12-16T12:00:00', deleted=False,
            source_method='browser_profile',
            provenance={'platform': 'vk', 'access': 'browser_profile', 'run': 'r1'},
            language='RU', geo='RU', parent_id='2', now=1000)
        self.assertEqual(saved['brand'], 'орбита')
        self.assertEqual((saved['kind'], saved['native_id'], saved['source_method']),
                         ('comment', '3', 'browser_profile'))
        self.assertEqual((saved['author'], saved['author_url'], saved['body']),
                         ('Анна', 'https://vk.com/anna', 'Отличная доставка'))
        self.assertEqual(saved['media'], ['https://img.example/1.jpg'])
        self.assertEqual(saved['metrics'], {'likes': 4, 'comments': 1})
        self.assertEqual(saved['provenance']['run'], 'r1')
        self.assertEqual((saved['rating'], saved['reply_text'], saved['deleted']),
                         (4.5, 'Спасибо!', False))
        self.assertEqual((saved['language'], saved['geo'], saved['parent_id']),
                         ('ru', 'RU', '2'))
        first_found = saved['found_at']
        self.assertTrue(saved['updated_at'])

        updated = save_record(
            self.db, 'орбита', 'https://vk.com/wall-1_2?reply=3', 'vk:1',
            title='Комментарий', published='2026-12-16T10:00:00', kind='comment',
            native_id='3', author='Анна', body='Текст обновлён', metrics={'likes': 9},
            rating=5, deleted=True, source_method='api',
            provenance={'platform': 'vk', 'run': 'r2'}, now=2000)
        self.assertEqual(updated['found_at'], first_found)
        self.assertEqual((updated['body'], updated['metrics'], updated['rating'],
                          updated['deleted'], updated['source_method']),
                         ('Текст обновлён', {'likes': 9}, 5.0, True, 'api'))
        self.assertEqual(updated['updated_at'], '1970-01-01T00:33:20Z')
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 1)

        foreign = save_record(self.db, 'Другая', 'https://vk.com/wall-1_2?reply=3', 'vk:1',
                              kind='comment', source_method='manual', now=3000)
        self.assertEqual(foreign['body'], '')
        self.assertEqual(get_record(self.db, 'Другая', 'https://vk.com/wall-1_2?reply=3')['brand'],
                         'другая')
        self.assertEqual(get_record(self.db, 'орбита', 'https://vk.com/missing'), None)

    def test_invalid_payloads_are_rejected_without_writing(self):
        with self.assertRaises(ValueError):
            save_record(self.db, '', 'https://example.org/a', 'example.org')
        with self.assertRaises(ValueError):
            save_record(self.db, 'Орбита', '', 'example.org')
        with self.assertRaises(ValueError):
            save_record(self.db, 'Орбита', 'https://example.org/a', '')
        invalid = [
            {'kind': 'unknown'},
            {'source_method': 'scraped'},
            {'media': 'not-a-list'},
            {'metrics': [1, 2]},
            {'provenance': 'not-a-dict'},
            {'media': [object()]},
            {'rating': float('nan')},
            {'rating': 'not-a-number'},
        ]
        for kwargs in invalid:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                save_record(self.db, 'Орбита', 'https://example.org/a', 'example.org', **kwargs)
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 0)

    def test_common_schema_migrates_mentions_and_logs_save(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        _schema(db)
        columns = {row[1] for row in db.execute('PRAGMA table_info(mentions)')}
        self.assertTrue(set(RECORD_COLUMNS) <= columns)
        with self.assertLogs('records', level='INFO') as captured:
            save_record(db, 'Орбита', 'https://example.org/b', 'example.org',
                        kind='article', source_method='public_web')
        log = captured.records[-1]
        self.assertEqual(log.getMessage(), 'records.changed')
        self.assertEqual((log.action, log.brand, log.kind, log.source_method),
                         ('save', 'орбита', 'article', 'public_web'))


if __name__ == '__main__':
    unittest.main()
