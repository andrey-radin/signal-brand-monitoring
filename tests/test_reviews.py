import json
import logging
import sqlite3
import unittest
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.reviews import collect_maps

SEARCH = 'https://yandex.ru/maps/?text=Qegg'
QEGG = 'https://yandex.ru/maps/org/qegg_shop/123/'
OTHER = 'https://yandex.ru/maps/org/other_shop/456/'


def page(title, reviews):
    data = json.dumps({'meta': {'title': title}, 'reviews': reviews}, ensure_ascii=False)
    return (f'<meta property="og:title" content="{title}">'
            f'<script type="application/json">{data}</script>').encode()


class MapsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        attach(logging.getLogger('reviews'), expectation='EXP-DISC-024', anchor='src/reviews.py#collect_maps')

    def test_captcha(self):
        pages = {SEARCH: f'<a href="{QEGG}"></a>'.encode(), QEGG + 'reviews/': b'<html>showcaptcha</html>'}
        with patch('src.reviews._publisher_bytes', side_effect=lambda host, url, size: pages[url]):
            self.assertIn('капчу', collect_maps(self.db, 'qegg', ['Qegg'], ()))

    def test_maps_reviews(self):
        reviews = [{'reviewId': 'r1', 'text': 'Отличная перепелка', 'rating': 5,
                    'updatedTime': '2026-12-14T10:00:00Z'},
                   {'reviewId': 'r2', 'text': 'Спам спам', 'rating': 1,
                    'updatedTime': '2026-12-13T10:00:00Z'}]
        pages = {
            SEARCH: f'<a href="{QEGG}"></a><a href="{OTHER}"></a>'.encode(),
            QEGG + 'reviews/': page('Магазин перепелиной продукции Qegg: отзывы', reviews),
            OTHER + 'reviews/': page('Другой магазин', [{'reviewId': 'x', 'text': 'Qegg', 'updatedTime': '2026-12-01'}]),
        }
        with patch('src.reviews._publisher_bytes', side_effect=lambda host, url, size: pages[url]):
            self.assertEqual(collect_maps(self.db, 'qegg', ['Qegg'], ('спам',)), '')
            self.assertEqual(collect_maps(self.db, 'qegg', ['Qegg'], ('спам',)), '')
        self.assertEqual(self.db.execute('SELECT url, title FROM mentions').fetchall(),
                         [(QEGG + 'reviews/#review-r1', 'Отличная перепелка')])
        self.assertEqual(self.db.execute('SELECT domain, name FROM sources').fetchall(),
                         [('yandex:123', 'Магазин перепелиной продукции Qegg')])
        evidence.assert_ok('EXP-DISC-024', predicate=lambda r: r['proof']['new_mentions'] == 0)
