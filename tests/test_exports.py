import logging
import sqlite3
import tempfile
import unittest
from pathlib import Path

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.records import save_record
from src.reports import list_exports, remove_export, run_exports, save_export
from src.schedule import _init, _save


class ExportTest(unittest.TestCase):
    def setUp(self):
        attach(logging.getLogger('exports'), expectation='EXP-DISC-062',
               anchor='src/reports.py#run_exports')
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        _init(self.db)
        _save(self.db, 'Orbit', [], [], 60, ['news'])
        save_record(self.db, 'Orbit', 'https://press.example/1', 'press.example',
                    title='Orbit запуск', published='2026-12-17T10:00:00Z',
                    kind='article', source_method='rss')

    def test_saved_export_runs_when_due_writes_files_and_advances(self):
        with tempfile.TemporaryDirectory() as folder:
            saved = save_export(self.db, 'Orbit', 30, 'html', folder, 60, now=1000)
            self.assertEqual(saved['brand'], 'orbit')
            self.assertEqual([(row['brand'], row['format'], row['minutes'])
                              for row in list_exports(self.db)], [('orbit', 'html', 60)])
            self.assertEqual(run_exports(self.db, now=999), (0, 0))
            self.assertEqual(run_exports(self.db, now=1000), (1, 0))
            files = sorted(Path(folder).glob('*.html'))
            self.assertEqual(len(files), 1)
            self.assertIn('Orbit', files[0].read_text(encoding='utf-8'))
            self.assertEqual(run_exports(self.db, now=1001), (0, 0))
            self.assertEqual(run_exports(self.db, now=1000 + 3600), (1, 0))
            self.assertEqual(len(list(Path(folder).glob('*.html'))), 2)
            self.assertTrue(remove_export(self.db, 'Orbit'))
            self.assertFalse(remove_export(self.db, 'Orbit'))
            self.assertEqual(list_exports(self.db), [])
        evidence.assert_ok('EXP-DISC-062', predicate=lambda r: r['proof']['event'] == 'reports.exported'
                           and r['proof']['exported'] == 1 and r['proof']['failed'] == 0)

    def test_failed_export_is_counted_and_rescheduled(self):
        with tempfile.TemporaryDirectory() as folder:
            save_export(self.db, 'Orbit', 7, 'json', folder, 30, now=0)
            with self.db:
                self.db.execute('DELETE FROM topics')
            self.assertEqual(run_exports(self.db, now=10), (0, 1))
            due = self.db.execute('SELECT next_due FROM export_jobs').fetchone()[0]
            self.assertEqual(due, 10 + 30 * 60)

    def test_invalid_settings_and_unknown_topic_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            for kwargs in ({'days': 0}, {'days': 3651}, {'fmt': 'pdf'}, {'minutes': 0},
                           {'directory': ' '}):
                with self.subTest(kwargs=kwargs):
                    with self.assertRaises(ValueError):
                        save_export(self.db, 'Orbit', **{'directory': folder, **kwargs})
            with self.assertRaises(ValueError):
                save_export(self.db, 'Missing', directory=folder)
        self.assertEqual(list_exports(self.db), [])


if __name__ == '__main__':
    unittest.main()
