import logging
import sqlite3
import unittest

from src.triage import (STATUSES, get_replies, get_triage, init_triage, list_triage,
                        set_reply, set_triage)


class TriageTest(unittest.TestCase):
    URL1 = 'https://example.org/news/1'
    URL2 = 'https://example.org/news/2'
    URL3 = 'https://youtube.example/watch?v=3'
    URL_OTHER = 'https://example.org/news/other'

    def setUp(self):
        from tests.support import attach
        import logging
        attach(logging.getLogger('triage'), expectation='EXP-DISC-045', anchor='src/triage.py#set_triage')
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('''
            CREATE TABLE sources(domain TEXT PRIMARY KEY, name TEXT);
            CREATE TABLE mentions (
                brand TEXT, url TEXT, domain TEXT REFERENCES sources(domain),
                title TEXT, PRIMARY KEY (brand, url));
        ''')
        self.db.executemany('INSERT INTO sources(domain, name) VALUES(?, ?)', [
            ('example.org', 'Газета'),
            ('youtube:channel', 'Видео'),
        ])
        init_triage(self.db)

    def add_mention(self, url, brand='орбита', domain='example.org', title='Первая'):
        self.db.execute('INSERT INTO mentions(brand, url, domain, title) VALUES(?, ?, ?, ?)',
                        (brand, url, domain, title))
        self.db.commit()
        return url

    def mention_row(self, brand, url):
        return self.db.execute(
            'SELECT brand, url, domain, title FROM mentions WHERE brand=? AND url=?',
            (brand, url)).fetchone()

    def test_statuses_contract(self):
        self.assertEqual(STATUSES, ('new', 'in_progress', 'done', 'ignored'))

    def test_set_get_round_trip(self):
        self.add_mention(self.URL1)
        before = self.mention_row('орбита', self.URL1)
        row = set_triage(self.db, ' Орбита ', self.URL1, status='in_progress',
                         tags=['News', ' Retail '], note='Позвонить')
        self.assertEqual(row['brand'], 'орбита')
        self.assertEqual(row['url'], self.URL1)
        self.assertEqual(row['status'], 'in_progress')
        self.assertEqual(row['tags'], ['news', 'retail'])
        self.assertEqual(row['note'], 'Позвонить')
        self.assertIsInstance(row['updated'], int)
        self.assertGreater(row['updated'], 0)

        got = get_triage(self.db, 'Орбита', [self.URL1, 'https://example.org/unknown'])
        self.assertEqual(got, {self.URL1: row})
        self.assertEqual(get_triage(self.db, 'Другая', [self.URL1]), {})
        self.assertEqual(get_triage(self.db, 'Орбита', []), {})
        # Сама строка упоминания триажем не меняется.
        self.assertEqual(self.mention_row('орбита', self.URL1), before)

    def test_tags_are_normalized_and_bounded(self):
        self.add_mention(self.URL1)
        row = set_triage(self.db, 'Орбита', self.URL1,
                         tags=[' News ', 'NEWS', '', '   ', 'news', 'Retail'])
        self.assertEqual(row['tags'], ['news', 'retail'])

        long_tags = ['x' * 70] + [f'tag{i}' for i in range(12)]
        row = set_triage(self.db, 'Орбита', self.URL1, tags=long_tags)
        self.assertEqual(row['tags'], ['x' * 60] + [f'tag{i}' for i in range(9)])
        self.assertEqual(len(row['tags']), 10)

    def test_foreign_topic_and_unknown_url_are_rejected(self):
        self.add_mention(self.URL1)
        self.add_mention(self.URL_OTHER, brand='другая', title='Чужая')

        with self.assertRaises(ValueError) as caught:
            set_triage(self.db, 'Другая', self.URL1, status='done')
        self.assertEqual(str(caught.exception), 'Упоминание не найдено в проекте')

        with self.assertRaises(ValueError) as caught:
            set_triage(self.db, 'Орбита', 'https://example.org/unknown', status='done')
        self.assertEqual(str(caught.exception), 'Упоминание не найдено в проекте')

        self.assertEqual(get_triage(self.db, 'орбита', [self.URL1]), {})
        # Чужая тема может триажить своё упоминание с тем же контрактом.
        row = set_triage(self.db, 'Другая', self.URL_OTHER, status='done')
        self.assertEqual((row['brand'], row['status']), ('другая', 'done'))

    def test_invalid_status_is_rejected(self):
        self.add_mention(self.URL1)
        with self.assertRaises(ValueError):
            set_triage(self.db, 'Орбита', self.URL1, status='unknown')
        self.assertEqual(get_triage(self.db, 'Орбита', [self.URL1]), {})

    def test_partial_update_keeps_tags_when_none(self):
        self.add_mention(self.URL1)
        self.add_mention(self.URL2, title='Вторая')
        first = set_triage(self.db, 'Орбита', self.URL1, status='done',
                           tags=['News'], note='Первая заметка')
        updated = set_triage(self.db, 'Орбита', self.URL1, status='in_progress', tags=None)
        self.assertEqual(updated['status'], 'in_progress')
        self.assertEqual(updated['tags'], ['news'])
        self.assertEqual(updated['note'], 'Первая заметка')
        self.assertEqual(get_triage(self.db, 'Орбита', [self.URL1])[self.URL1], updated)

        created = set_triage(self.db, 'Орбита', self.URL2, tags=None, note=None)
        self.assertEqual((created['status'], created['tags'], created['note']), ('new', [], ''))
        self.assertEqual(first['tags'], ['news'])

    def test_list_filters_by_status_and_tag_and_sorts(self):
        self.add_mention(self.URL1, title='Первая')
        self.add_mention(self.URL2, title='Вторая')
        self.add_mention(self.URL3, domain='youtube:channel', title='Третья')
        self.add_mention(self.URL_OTHER, brand='другая', title='Чужая')
        set_triage(self.db, 'Орбита', self.URL1, status='done',
                   tags=['news', 'important'], note='A')
        set_triage(self.db, 'Орбита', self.URL2, status='new',
                   tags=['news'], note='B')
        set_triage(self.db, 'Орбита', self.URL3, status='in_progress',
                   tags=['video', 'important'], note='C')
        with self.db:
            self.db.executemany(
                'UPDATE mention_triage SET updated=? WHERE brand=? AND url=?',
                [(100, 'орбита', self.URL1), (300, 'орбита', self.URL2),
                 (200, 'орбита', self.URL3)])

        rows = list_triage(self.db, 'Орбита')
        self.assertEqual([row['url'] for row in rows], [self.URL2, self.URL3, self.URL1])
        self.assertEqual(rows[0], {
            'url': self.URL2, 'title': 'Вторая', 'source': 'Газета', 'platform': 'news',
            'status': 'new', 'tags': ['news'], 'note': 'B', 'updated': 300,
        })
        self.assertEqual((rows[1]['source'], rows[1]['platform']), ('Видео', 'youtube'))

        self.assertEqual([r['url'] for r in list_triage(self.db, 'Орбита', status='done')],
                         [self.URL1])
        self.assertEqual([r['url'] for r in list_triage(self.db, 'Орбита', tag='important')],
                         [self.URL3, self.URL1])
        self.assertEqual([r['url'] for r in list_triage(self.db, 'Орбита', tag=' IMPORTANT ')],
                         [self.URL3, self.URL1])
        self.assertEqual([r['url'] for r in list_triage(
            self.db, 'Орбита', status='in_progress', tag='important')], [self.URL3])
        self.assertEqual(list_triage(self.db, 'Орбита', status='ignored'), [])

        # При равном updated сортировка устойчива по URL по возрастанию.
        with self.db:
            self.db.execute(
                "UPDATE mention_triage SET updated=300 WHERE brand='орбита' AND url=?",
                (self.URL1,))
        self.assertEqual([r['url'] for r in list_triage(self.db, 'Орбита')],
                         [self.URL1, self.URL2, self.URL3])

    def test_list_includes_untriaged_mention_as_new(self):
        self.add_mention(self.URL1)
        rows = list_triage(self.db, 'Орбита', status='new')
        self.assertEqual(rows, [{
            'url': self.URL1, 'title': 'Первая', 'source': 'Газета', 'platform': 'news',
            'status': 'new', 'tags': [], 'note': '', 'updated': None,
        }])

    def test_set_triage_logs_triage_changed(self):
        self.add_mention(self.URL1)
        with self.assertLogs('triage', level='INFO') as captured:
            set_triage(self.db, 'Орбита', self.URL1, status='done', tags=['News', 'Retail'])
        record = captured.records[-1]
        self.assertEqual(record.getMessage(), 'triage.changed')
        self.assertEqual((record.brand, record.triage_status, record.tags), ('орбита', 'done', 2))

    def test_reading_triage_does_not_commit_pending_changes(self):
        self.add_mention(self.URL1)
        set_triage(self.db, 'Орбита', self.URL1, status='done', note='Сохранено')

        for read in (lambda: get_triage(self.db, 'Орбита', [self.URL1]),
                     lambda: list_triage(self.db, 'Орбита')):
            with self.subTest(read=read):
                self.db.execute('UPDATE mentions SET title=? WHERE url=?',
                                ('Не сохранено', self.URL1))
                read()
                self.assertTrue(self.db.in_transaction)
                self.db.rollback()
                self.assertEqual(self.mention_row('орбита', self.URL1)[3], 'Первая')

    def test_reply_draft_round_trip_clear_and_keeps_triage(self):
        from tests.support import attach
        attach(logging.getLogger('replies'), expectation='EXP-DISC-060',
               anchor='src/triage.py#set_reply')
        self.add_mention(self.URL1)
        triage = set_triage(self.db, 'Орбита', self.URL1, status='done',
                            tags=['retail'], note='Проверено')
        row = set_reply(self.db, ' Орбита ', self.URL1, '  Спасибо за отзыв!  ')
        self.assertEqual((row['brand'], row['url'], row['reply']),
                         ('орбита', self.URL1, 'Спасибо за отзыв!'))
        self.assertRegex(row['reply_at'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')
        self.assertEqual(get_replies(self.db, 'Орбита', [self.URL1, 'https://example.org/unknown']),
                         {self.URL1: {'reply': 'Спасибо за отзыв!', 'reply_at': row['reply_at']}})
        self.assertEqual(get_triage(self.db, 'Орбита', [self.URL1])[self.URL1], triage)
        self.assertEqual(get_replies(self.db, 'Другая', [self.URL1]), {})
        self.assertEqual(get_replies(self.db, 'Орбита', []), {})

        cleared = set_reply(self.db, 'Орбита', self.URL1, '')
        self.assertEqual((cleared['reply'], cleared['reply_at']), ('', None))
        self.assertEqual(get_replies(self.db, 'Орбита', [self.URL1]), {})

    def test_reply_rejects_foreign_topic_unknown_url_and_long_text(self):
        self.add_mention(self.URL1)
        self.add_mention(self.URL_OTHER, brand='другая', title='Чужая')
        for brand, url, text in (('Орбита', self.URL_OTHER, 'Ответ'),
                                 ('Орбита', 'https://example.org/unknown', 'Ответ'),
                                 ('Орбита', self.URL1, 'x' * 2001)):
            with self.subTest(url=url, length=len(text)):
                with self.assertRaises(ValueError):
                    set_reply(self.db, brand, url, text)
        self.assertEqual(self.db.execute('SELECT count(*) FROM mentions').fetchone()[0], 2)


if __name__ == '__main__':
    unittest.main()
