import logging
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from anchor7.runtime import attach
from src.api import app
from src.records import save_record


class ReviewsApiTest(unittest.TestCase):
    def test_reviews_list_filters_reply_draft_and_topic_isolation(self):
        attach(logging.getLogger('reviews_view'), expectation='EXP-DISC-061',
               anchor='src/api.py#reviews_list')
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')) as path, \
                patch('src.api.run_due'), TestClient(app) as client, \
                closing(sqlite3.connect(path)) as db:
            client.post('/api/topics', json={
                'name': 'Orbit', 'platforms': ['news', 'otzovik', 'yandex']}).raise_for_status()
            save_record(db, 'Orbit', 'https://otzovik.com/review_1.html', 'otzovik:pizza_dodo',
                        title='Вкусная пицца', kind='review', author='Анна', rating=4,
                        body='Orbit хорошая пицца', source_method='public_web')
            save_record(db, 'Orbit', 'https://yandex.ru/maps/org/1', 'yandex:shop',
                        title='Доставка Orbit', kind='mention', body='Быстрая доставка',
                        source_method='public_web')
            save_record(db, 'Orbit', 'https://press.example/news', 'press.example',
                        title='Orbit новость', kind='article', source_method='rss')
            save_record(db, 'Other', 'https://otzovik.com/review_9.html', 'otzovik:pizza_dodo',
                        title='Чужое', kind='review')

            data = client.get('/api/reviews?brand=Orbit').json()
            self.assertEqual(data['total'], 2)
            self.assertEqual({row['url'] for row in data['reviews']},
                             {'https://otzovik.com/review_1.html', 'https://yandex.ru/maps/org/1'})
            self.assertEqual(client.get('/api/reviews?brand=Orbit&platform=otzovik').json()['total'], 1)
            self.assertEqual(client.get('/api/reviews?brand=Orbit&q=анна').json()['total'], 1)
            self.assertEqual(client.get('/api/reviews?brand=Orbit&q=доставка').json()['total'], 1)
            page = client.get('/api/reviews?brand=Orbit&limit=1').json()
            self.assertEqual((page['total'], len(page['reviews'])), (2, 1))

            reply = client.put('/api/triage/reply?brand=Orbit', json={
                'url': 'https://otzovik.com/review_1.html', 'reply': 'Спасибо за отзыв!'})
            self.assertEqual(reply.status_code, 200, reply.text)
            self.assertEqual(reply.json()['reply'], 'Спасибо за отзыв!')
            row = next(r for r in client.get('/api/reviews?brand=Orbit').json()['reviews']
                       if r['url'] == 'https://otzovik.com/review_1.html')
            self.assertEqual(row['reply'], 'Спасибо за отзыв!')
            self.assertTrue(row['reply_at'])

            self.assertEqual(client.put('/api/triage/reply?brand=Orbit', json={
                'url': 'https://otzovik.com/review_9.html', 'reply': 'x'}).status_code, 422)
            self.assertEqual(client.put('/api/triage/reply?brand=Other', json={
                'url': 'https://otzovik.com/review_9.html', 'reply': 'x'}).status_code, 404)
            cleared = client.put('/api/triage/reply?brand=Orbit', json={
                'url': 'https://otzovik.com/review_1.html', 'reply': ''}).json()
            self.assertEqual((cleared['reply'], cleared['reply_at']), ('', None))


if __name__ == '__main__':
    unittest.main()
