import logging
import sqlite3
import unittest

from anchor7.runtime import attach
from src.sentiment import analyze, analyze_many, annotate


class SentimentTest(unittest.TestCase):
    def setUp(self):
        attach(logging.getLogger('sentiment'), expectation='EXP-DISC-034',
               anchor='src/sentiment.py#analyze')

    def test_positive_text(self):
        result = analyze('Отличный вкусный кофе, вежливый персонал и быстрая доставка')
        self.assertEqual(result['label'], 'positive')
        self.assertGreater(result['score'], 0)
        self.assertEqual(result['aspects'], ['delivery', 'staff', 'taste'])

    def test_negative_text(self):
        result = analyze('Ужасный сервис, грубый персонал и медленная доставка')
        self.assertEqual(result['label'], 'negative')
        self.assertLess(result['score'], 0)
        self.assertEqual(result['aspects'], ['delivery', 'service', 'staff'])

    def test_neutral_text(self):
        result = analyze('Сегодня вторник')
        self.assertEqual(result, {'label': 'neutral', 'score': 0, 'aspects': []})

    def test_negation_changes_sign(self):
        self.assertGreater(analyze('вкусно')['score'], 0)
        self.assertLess(analyze('не вкусно')['score'], 0)
        self.assertLess(analyze('не рекомендую')['score'], 0)
        self.assertGreater(analyze('без проблем')['score'], 0)

    def test_intensifier_increases_absolute_score(self):
        plain = analyze('вкусно')['score']
        strong = analyze('очень вкусно')['score']
        self.assertGreater(strong, 0)
        self.assertGreater(abs(strong), abs(plain))

    def test_extracts_product_aspects(self):
        result = analyze('Цены высокие, качество отличное, доставка быстрая, персонал вежливый')
        self.assertGreaterEqual(len(result['aspects']), 3)
        self.assertEqual(result['aspects'], ['delivery', 'price', 'quality', 'staff'])

    def test_all_aspect_keys(self):
        result = analyze('Цена, качество, доставка, персонал, ассортимент, свежесть, сервис, вкус')
        self.assertEqual(result['aspects'],
                         ['assortment', 'delivery', 'freshness', 'price', 'quality',
                          'service', 'staff', 'taste'])

    def test_empty_text_is_neutral_without_aspects(self):
        for text in ('', '   ', '\n\t '):
            self.assertEqual(analyze(text), {'label': 'neutral', 'score': 0, 'aspects': []})

    def test_case_and_yo_are_normalized(self):
        self.assertEqual(analyze('ВКУСНО'), analyze('вкусно'))
        self.assertEqual(analyze('СВЁЖИЙ хлеб'), analyze('свежий хлеб'))

    def test_repeated_call_is_stable(self):
        text = 'Очень вкусно, но дорого и медленная доставка'
        self.assertEqual(analyze(text), analyze(text))

    def test_annotate_is_bounded_idempotent_and_topic_scoped(self):
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE mentions(brand TEXT, url TEXT, title TEXT)')
        db.executemany('INSERT INTO mentions VALUES(?,?,?)', [
            ('orbit', 'https://example.org/1', 'Ужасный сервис'),
            ('orbit', 'https://example.org/2', 'Отличное качество'),
            ('other', 'https://example.org/3', 'Ужасный сервис'),
        ])
        with self.assertLogs('sentiment', 'INFO') as logs:
            self.assertEqual(annotate(db, 'orbit'), 2)
            self.assertEqual(annotate(db, 'orbit'), 0)
        rows = db.execute('SELECT url,label FROM mention_sentiment ORDER BY url').fetchall()
        self.assertEqual(rows, [('https://example.org/1', 'negative'), ('https://example.org/2', 'positive')])
        self.assertTrue(any('sentiment.annotated' in line for line in logs.output))

    def test_analyze_many_preserves_order(self):
        texts = ['отлично', 'плохо', '']
        results = analyze_many(texts)
        self.assertEqual([r['label'] for r in results], ['positive', 'negative', 'neutral'])
        self.assertEqual(results, [analyze(text) for text in texts])

    def test_score_is_bounded_int(self):
        result = analyze('ужасно плохо, отвратительно, брак, обман, грубо, грязно, сломано')
        self.assertIsInstance(result['score'], int)
        self.assertGreaterEqual(result['score'], -100)
        self.assertLessEqual(result['score'], 100)

    def test_logs_scored_event(self):
        with self.assertLogs('sentiment', level='INFO') as captured:
            analyze('вкусно')
        self.assertIn('sentiment.scored', captured.output[0])


if __name__ == '__main__':
    unittest.main()
