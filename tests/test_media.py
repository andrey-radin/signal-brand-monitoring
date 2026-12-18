import gzip
import logging
import sqlite3
import unittest
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.media import ARCHIVE, search_media


class MediaTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        attach(logging.getLogger('media'), expectation='EXP-DISC-014', anchor='src/media.py#search_media')

    def test_dzen_archive(self):
        part = ARCHIVE + 'news-archive-sitemap-1c.xml.gz'
        index = f'<sitemapindex><sitemap><loc>{part}</loc></sitemap></sitemapindex>'
        xml = '<urlset xmlns:n="http://www.google.com/schemas/sitemap-news/0.9">'
        for host, title in [('dzen.ru', 'Satellite launch'), ('foreign.ru', 'Orbit'), ('dzen.ru', 'Orbit skip')]:
            xml += f'''<url><loc>https://{host}/news/story/{len(xml)}</loc><n:news><n:title>{title}</n:title>
                       <n:publication_date>2025-01-01T12:00:00+03:00</n:publication_date></n:news></url>'''
        files = {ARCHIVE + 'sitemap.xml.gz': gzip.compress(index.encode()), part: gzip.compress((xml + '</urlset>').encode())}
        with patch('src.media._publisher_bytes', side_effect=lambda host, url, limit: files[url]):
            for added in (1, 0):
                self.assertEqual(search_media(self.db, 'Orbit', ['Orbit', 'Satellite'], ('skip',), archive_part=1),
                                 (added, None))
                evidence.assert_ok('EXP-DISC-014', predicate=lambda r: r['proof']['new_mentions'] == added
                                   and r['proof']['scanned'] == 3 and r['proof']['provider'] == 'Dzen')
            self.assertEqual(self.db.execute('SELECT brand,title,published FROM mentions').fetchall(),
                             [('orbit', 'Satellite launch', 'Wed, 01 Jan 2025 12:00:00 +0300')])
            files[part] = files[part][:-10]
            self.assertIn('Dzen', search_media(self.db, 'Orbit', ['Orbit'], (), archive_part=1)[1])

            evidence.assert_ok('EXP-DISC-014', predicate=lambda r: r['proof']['failed'])
