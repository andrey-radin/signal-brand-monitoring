import logging
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.discovery import direct_news, discover, validate_publisher


HOME = 'https://press.example/'
ATOM = b'''<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><title>Report</title><link rel="self" href="/metadata"/><link href="/story"/>
    <published>2026-12-14T10:00:00Z</published><content type="html">&lt;p&gt;Orbit launch&lt;/p&gt;</content></entry>
  <entry><title>Orbit</title><link href="https://other.example/b"/></entry>
</feed>'''


class FeedSearchTest(unittest.TestCase):
    def setUp(self):
        attach(logging.getLogger('feed_search'), expectation='EXP-DISC-019', anchor='src/discovery.py#find_feed')

    def test_reopen_discovered_atom(self):
        pages = {HOME: b'<html/>', HOME + 'rss': b'<html/>', HOME + 'rss.xml': ATOM}
        with TemporaryDirectory() as folder, patch('src.discovery.PUBLISHERS', {}), \
                patch('src.discovery._publisher_bytes', side_effect=lambda host, url, limit: pages[url]) as read:
            path = Path(folder) / 'news.db'
            with closing(sqlite3.connect(path)) as db:
                discover(db, 'Seed', b'''<rss><channel><item><title>Seed</title><link>https://news.google.com/1</link>
                    <source url="https://press.example">Press</source></item></channel></rss>''')
                direct_news(db, 'Orbit', ['Orbit'])
                evidence.assert_ok('EXP-DISC-019', predicate=lambda r: r['proof']['origin'] == 'common'
                                   and r['proof']['articles'] == 1 and r['proof']['attempts'] == 2)
            read.reset_mock()
            with closing(sqlite3.connect(path)) as db:
                direct_news(db, 'Orbit', ['Orbit'])
                read.assert_called_once_with('press.example', HOME + 'rss.xml', 4_000_000)
                self.assertEqual(db.execute('''SELECT url,published,matched_in,excerpt FROM mentions
                    JOIN news_excerpts USING(brand,url) WHERE brand='orbit' ''').fetchall(),
                    [(HOME + 'story', 'Mon, 14 Dec 2026 10:00:00 +0000', 'body', 'Orbit launch')])

    def test_link_priority_and_explicit_address(self):
        pages = {HOME: b'''<a href="https://other.example/rss">RSS</a><a href="/section/rss.xml">RSS</a>
                 <link rel="alternate" type="application/atom+xml" href="/updates">''',
                 HOME + 'updates': ATOM, HOME + 'section/rss.xml': ATOM}
        with patch('src.discovery._publisher_bytes', side_effect=lambda host, url, limit: pages[url]) as read:
            self.assertEqual(validate_publisher('press.example', None), HOME + 'updates')
            pages[HOME + 'updates'] = b'<rss><channel/></rss>'
            self.assertEqual(validate_publisher('press.example', None), HOME + 'section/rss.xml')
            read.reset_mock()
            with self.assertRaises(ValueError):
                validate_publisher('press.example', HOME + 'updates')
            self.assertEqual(read.call_count, 1)

    def test_limit_before_sitemap(self):
        home = ''.join(f'<a href="/{n}/rss">RSS</a>' for n in range(20)).encode()
        pages = {HOME: home, HOME + 'sitemap.xml': b'<urlset><url><loc>https://press.example/1</loc></url></urlset>'}
        with patch('src.discovery._publisher_bytes', side_effect=lambda host, url, limit: pages.get(url, b'bad')) as read:
            self.assertIsNone(validate_publisher('press.example', None))
            urls = [call.args[1] for call in read.call_args_list]
            self.assertEqual(len(set(urls)), 8)
            self.assertEqual(urls[-1], HOME + 'sitemap.xml')
