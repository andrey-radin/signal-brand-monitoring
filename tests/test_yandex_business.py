import json
import logging
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.discovery import _schema
from src.records import get_record, save_record
from src.yandex_business import collect_business_reviews, publish_business_reply

FIXTURE = Path(__file__).with_name('yandex_business.json')
URL = 'https://yandex.ru/maps/org/orbit/1/reviews?reviewId=abc123'


class YandexBusinessTest(unittest.TestCase):
    def setUp(self):
        attach(logging.getLogger('yandex_business'), expectation='EXP-DISC-063',
               anchor='src/yandex_business.py#publish_business_reply')
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        _schema(self.db)
        save_record(self.db, 'Orbit', URL, 'yandex:orbit', title='Отзыв', kind='review',
                    source_method='public_web')
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))

    def test_fixture_inbox_saves_reviews_and_deduplicates(self):
        self.assertEqual(collect_business_reviews(self.db, 'Orbit', self.fixture), (1, 2))
        first = get_record(
            self.db, 'Orbit', 'https://yandex.ru/maps/org/dodo/123/reviews?reviewId=abc123')
        self.assertEqual((first['kind'], first['native_id']), ('review', 'abc123'))
        self.assertEqual((first['author'], first['published'], first['rating']),
                         ('Иван', '16 дек 2026', 4.0))
        self.assertEqual((first['title'], first['body']),
                         ('Вкусная пицца, быстрая доставка', 'Вкусная пицца, быстрая доставка'))
        self.assertEqual((first['source_method'], first['provenance']),
                         ('fixture', {'platform': 'yandex_business',
                                      'access': 'browser_profile', 'fixture': True}))
        second = get_record(
            self.db, 'Orbit', 'https://yandex.ru/maps/org/dodo/123/reviews?reviewId=def456')
        self.assertEqual((second['author'], second['published'], second['rating']),
                         ('Анна', 'вчера', 5.0))
        self.assertEqual(collect_business_reviews(self.db, 'Orbit', self.fixture), (0, 0))
        with self.assertRaisesRegex(ValueError, 'items'):
            collect_business_reviews(self.db, 'Orbit', {'wrong': []})

    def test_live_profile_is_required(self):
        with patch('src.yandex_business.profile_status', return_value={'state': 'missing'}):
            with self.assertRaisesRegex(ValueError, 'браузерный профиль'):
                collect_business_reviews(self.db, 'Orbit')
            with self.assertRaisesRegex(ValueError, 'браузерный профиль'):
                publish_business_reply(self.db, 'Orbit', URL, 'Спасибо', confirm=True)

    def test_live_paths_run_through_profile(self):
        calls = []

        def run(platform, action, **kwargs):
            calls.append(platform)
            return action(None)

        with patch('src.yandex_business.profile_status', return_value={'state': 'ready'}), \
                patch('src.yandex_business.run_with_profile', side_effect=run), \
                patch('src.yandex_business._read_inbox', return_value=self.fixture['items']):
            self.assertEqual(collect_business_reviews(self.db, 'Orbit'), (1, 2))
        with patch('src.yandex_business.profile_status', return_value={'state': 'ready'}), \
                patch('src.yandex_business.run_with_profile', side_effect=run), \
                patch('src.yandex_business._publish_reply',
                      return_value={'published': True}) as publish:
            result = publish_business_reply(self.db, 'Orbit', URL, 'Спасибо за отзыв',
                                            confirm=True)
        self.assertEqual(calls, ['yandex_business', 'yandex_business'])
        self.assertTrue(result['published'])
        record = get_record(self.db, 'Orbit', URL)
        self.assertTrue(record['reply_at'])
        self.assertTrue(record['provenance']['reply_published'])
        publish.assert_called_once()

    def test_publish_requires_confirmation_and_is_marked_once(self):
        with self.assertRaisesRegex(ValueError, 'confirm'):
            publish_business_reply(self.db, 'Orbit', URL, 'Спасибо', confirm=False)
        with self.assertRaisesRegex(ValueError, 'Введите'):
            publish_business_reply(self.db, 'Orbit', URL, '  ', confirm=True)
        with self.assertRaisesRegex(ValueError, 'длиннее'):
            publish_business_reply(self.db, 'Orbit', URL, 'x' * 2001, confirm=True)
        with self.assertRaisesRegex(ValueError, 'не найдено'):
            publish_business_reply(
                self.db, 'Orbit', 'https://yandex.ru/maps/org/orbit/9/reviews?reviewId=zzz',
                'Спасибо', confirm=True)
        with self.assertRaisesRegex(ValueError, 'не подтверждена'):
            publish_business_reply(self.db, 'Orbit', URL, 'Спасибо', confirm=True,
                                   replier=lambda context, url, text: {'published': False})
        self.assertIsNone(get_record(self.db, 'Orbit', URL)['reply_at'])
        result = publish_business_reply(
            self.db, 'Orbit', URL, 'Спасибо за отзыв', confirm=True,
            replier=lambda context, url, text: {'published': True})
        self.assertEqual((result['reply'], result['published']),
                         ('Спасибо за отзыв', True))
        evidence.assert_ok('EXP-DISC-063', predicate=lambda r: r['proof']['event'] == 'yandex.replied'
                           and r['proof']['published'] is True)
        with self.assertRaisesRegex(ValueError, 'уже отмечен'):
            publish_business_reply(self.db, 'Orbit', URL, 'Ещё раз', confirm=True,
                                   replier=lambda context, url, text: {'published': True})


if __name__ == '__main__':
    unittest.main()
