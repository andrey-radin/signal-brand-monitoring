import json
import logging
import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.reports import build_report, export_report, render_html, render_json
from src.schedule import _init


class ReportsTest(unittest.TestCase):
    def setUp(self):
        from tests.support import attach
        attach(logging.getLogger('reports'), expectation='EXP-DISC-044', anchor='src/reports.py#build_report')
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        _init(self.db)
        self._seed()

    def _seed(self):
        with self.db:
            self.db.executemany(
                'INSERT INTO topics(brand,name,aliases,exclusions,minutes,enabled) VALUES(?,?,?,?,?,1)',
                [('орбит', 'Орбит', '[]', '[]', 60), ('другой', 'Другой', '[]', '[]', 60)])
            self.db.executemany('INSERT INTO sources(domain,name) VALUES(?,?)', [
                ('example.org', 'Газета'), ('vk:wall', 'ВК-сообщество'), ('old.example', 'Старое')])
            self.db.executemany(
                '''INSERT INTO mentions(brand,url,domain,title,found_at)
                   VALUES(?,?,?,?,datetime('now',?))''',
                [('орбит', 'https://example.org/a', 'example.org',
                  'Орбит отличный сервис цена хорошая', '-1 days'),
                 ('орбит', 'https://example.org/b', 'example.org',
                  'Орбит ужасно плохое качество', '-2 days'),
                 ('орбит', 'https://example.org/c', 'example.org',
                  'Орбит новость сегодня', '-1 days'),
                 ('орбит', 'https://vk.com/wall1', 'vk:wall',
                  'Орбит свежий отличный', '-1 days'),
                 ('орбит', 'https://old.example/a', 'old.example',
                  'Орбит отличный свежий', '-400 days'),
                 ('другой', 'https://example.org/a', 'example.org',
                  'Другой отличный свежий', '-1 days')])
            self.db.execute('INSERT INTO hidden_mentions VALUES(?,?)',
                            ('орбит', 'https://example.org/a'))
            self.db.executemany('INSERT INTO news_excerpts(brand,url,matched_in,excerpt) VALUES(?,?,?,?)', [
                ('орбит', 'https://example.org/a', 'body', 'Орбит отличный сервис'),
                ('орбит', 'https://vk.com/wall1', 'body', 'Орбит свежий отличный')])
            self.db.executemany(
                '''INSERT INTO runs(brand,platform,started,finished,added,error)
                   VALUES(?, ?, unixepoch('now',?), unixepoch('now',?)+100, ?, ?)''',
                [('орбит', 'news', '-1 days', '-1 days', 2, None),
                 ('орбит', 'news', '-1 days', '-1 days', 0, 'timeout'),
                 ('орбит', 'news', '-60 days', '-60 days', 9, None)])

    def test_build_report_counts_period_topic_and_sentiment(self):
        with self.assertLogs('reports', level='INFO') as logs:
            report = build_report(self.db, ' Орбит ', days=30)
        record = next(r for r in logs.records if r.getMessage() == 'reports.generated')
        self.assertEqual((record.brand, record.days, record.rows, record.format),
                         ('орбит', 30, 4, 'data'))
        self.assertEqual(report['brand'], 'орбит')
        self.assertEqual(report['name'], 'Орбит')
        self.assertEqual(report['days'], 30)
        self.assertTrue(report['generated_at'].endswith('Z'))
        self.assertIn('T', report['generated_at'])
        self.assertEqual(report['total'], 4)
        self.assertEqual(report['hidden'], 1)
        self.assertEqual(report['by_platform'], {'news': 3, 'vk': 1})
        self.assertEqual(sum(row['total'] for row in report['by_day']), 4)
        for row in report['by_day']:
            self.assertEqual(set(row), {'day', 'total'})
        self.assertEqual(report['top_sources'][0],
                         {'domain': 'example.org', 'name': 'Газета',
                          'platform': 'news', 'mentions': 3})
        self.assertEqual(report['sentiment'], {'positive': 2, 'neutral': 1, 'negative': 1})
        self.assertEqual(report['aspects'],
                         {'price': 1, 'service': 1, 'quality': 1, 'freshness': 1})
        self.assertAlmostEqual(report['excerpt_coverage'], 0.5)
        self.assertEqual(len(report['health']), 1)
        health = report['health'][0]
        self.assertEqual(set(health), {'platform', 'attempts', 'ok', 'added', 'last_finished'})
        self.assertEqual((health['platform'], health['attempts'], health['ok'], health['added']),
                         ('news', 2, 1, 2))
        self.assertIsInstance(health['last_finished'], int)

    def test_build_report_clamps_days(self):
        self.assertEqual(build_report(self.db, 'орбит', days=0)['days'], 1)
        wide = build_report(self.db, 'орбит', days=99999)
        self.assertEqual(wide['days'], 3650)
        self.assertEqual(wide['total'], 5)

    def test_report_scores_all_mentions_past_annotation_batch(self):
        with self.db:
            self.db.executemany(
                '''INSERT INTO mentions(brand,url,domain,title,found_at)
                   VALUES('орбит',?,'example.org','Отличная доставка',datetime('now','-1 days'))''',
                [(f'https://example.org/bulk/{index}',) for index in range(501)])

        for _ in range(2):
            report = build_report(self.db, 'орбит', days=30)
            self.assertEqual(report['total'], 505)
            self.assertEqual(report['sentiment'],
                             {'positive': 503, 'neutral': 1, 'negative': 1})
            self.assertEqual(report['aspects']['delivery'], 501)

    def test_render_html_escapes_user_text(self):
        with self.db:
            self.db.execute('INSERT INTO sources(domain,name) VALUES(?,?)',
                            ('evil.example', '<script>alert(1)</script>'))
            self.db.execute(
                """INSERT INTO mentions(brand,url,domain,title,found_at)
                   VALUES('орбит','https://evil.example/a','evil.example','Орбит новость',datetime('now','-1 days'))""")
        page = render_html(build_report(self.db, 'орбит', days=30))
        self.assertNotIn('<script>alert', page)
        self.assertNotIn('<script>', page)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', page)
        self.assertIn('Орбит', page)
        self.assertIn('<table', page)
        self.assertIn('Тональность', page)
        self.assertIn('Платформы', page)
        self.assertIn('Источники', page)

    def test_render_json_round_trip(self):
        report = build_report(self.db, 'орбит', days=30)
        self.assertEqual(json.loads(render_json(report)), report)

    def test_export_writes_new_files_without_overwriting(self):
        with tempfile.TemporaryDirectory() as folder:
            out_dir = Path(folder) / 'exports'
            with self.assertLogs('reports', level='INFO') as logs:
                first = export_report(self.db, ' Орбит ', 30, 'html', out_dir)
            record = next(r for r in logs.records if r.getMessage() == 'reports.generated')
            self.assertEqual((record.format, record.rows, record.brand), ('html', 4, 'орбит'))
            second = export_report(self.db, 'орбит', 30, 'html', out_dir)
            self.assertNotEqual(first, second)
            self.assertTrue(first.is_file())
            self.assertTrue(second.is_file())
            self.assertEqual(first.name, 'signal-орбит-30d.html')
            self.assertIn('Орбит', first.read_text(encoding='utf-8'))
            self.assertIn('Орбит', second.read_text(encoding='utf-8'))
            json_path = export_report(self.db, 'орбит', 30, 'json', out_dir)
            self.assertEqual(json_path.suffix, '.json')
            self.assertEqual(json.loads(json_path.read_text(encoding='utf-8'))['total'], 4)

    def test_unknown_topic_and_bad_format_raise(self):
        with self.assertRaisesRegex(ValueError, 'Проект не найден'):
            build_report(self.db, 'Не существует', days=30)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, 'Проект не найден'):
                export_report(self.db, 'Не существует', 30, 'json', folder)
            with self.assertRaises(ValueError):
                export_report(self.db, 'орбит', 30, 'xml', folder)


if __name__ == '__main__':
    unittest.main()
