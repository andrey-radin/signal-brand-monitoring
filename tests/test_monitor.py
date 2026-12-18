import io
import logging
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.discovery import _publisher_bytes, _sitemap_entries, direct_news, discover
from src.monitor import CONNECTORS, monitor, _variants


class MonitorTest(unittest.TestCase):
    def test_sitemap_without_rss(self):
        attach(logging.getLogger('sitemap'), expectation='EXP-DISC-013', anchor='src/discovery.py#sitemap_news')
        home = 'https://press.example/'
        documents = {
            home: b'<html></html>',
            **{home + path: b'<html/>' for path in ('rss', 'rss.xml', 'feed/', 'rss/', 'atom.xml')},
            home + 'sitemap.xml': b'''<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                <sitemap><loc>https://foreign.example/index</loc></sitemap>
                <sitemap><loc>https://press.example/archive</loc><lastmod>2025-01-01</lastmod></sitemap>
                <sitemap><loc>https://press.example/tags.xml</loc><lastmod>2026-12-16</lastmod></sitemap>
                <sitemap><loc>https://press.example/pages.xml</loc><lastmod>2026-12-15</lastmod></sitemap>
                <sitemap><loc>https://press.example/news.xml</loc><lastmod>2026-12-14</lastmod></sitemap>
                </sitemapindex>''',
            home + 'news.xml': b'''<sitemapindex>
                <sitemap><loc>https://press.example/sitemap.xml#cycle</loc></sitemap>
                <sitemap><loc>https://press.example/broken.xml</loc></sitemap>
                <sitemap><loc>https://press.example/latest.xml</loc></sitemap></sitemapindex>''',
            home + 'broken.xml': b'<broken',
            home + 'latest.xml': b'''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
                    xmlns:n="http://www.google.com/schemas/sitemap-news/0.9">
                <url><loc>https://foreign.example/Orbit</loc></url>
                <url><loc>https://press.example/tag/Orbit/</loc></url>
                <url><loc>https://press.example/a</loc><n:news><n:title>Orbit launch</n:title>
                    <n:publication_date>2026-12-14T12:00:00+03:00</n:publication_date></n:news></url>
                <url><loc>https://press.example/b</loc><lastmod>2026-12-15</lastmod></url>
                <url><loc>https://press.example/b#comments</loc></url>
                <url><loc>https://press.example/c</loc></url>
                <url><loc>https://press.example/d</loc></url>
                <url><loc>https://press.example/over-limit</loc></url></urlset>''',
            home + 'b': b'<article><p>Partner Satellite</p></article>',
            home + 'c': b'<article><p>Orbit ignore</p></article>',
            home + 'd': b'<article><nav><p>Orbit</p></nav><p>Other</p></article>',
        }
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        discover(db, 'Seed', b'''<rss><channel><item><title>Seed</title><link>https://news.google.com/1</link>
            <source url="https://press.example">Press</source></item></channel></rss>''')
        with patch('src.discovery.PUBLISHERS', {}), patch('src.discovery.time') as clock, \
                patch('src.discovery._publisher_bytes', side_effect=lambda host, url, limit: documents[url]) as read:
            for instant, added in [(100, 2), (2000, 0)]:
                clock.return_value = instant
                self.assertEqual(direct_news(db, 'Orbit', ['Orbit', 'Satellite'], ('ignore',)), [])
                self.assertEqual(db.execute("SELECT url,published FROM mentions WHERE brand='orbit' ORDER BY url").fetchall(),
                                 [(home + 'a', 'Mon, 14 Dec 2026 12:00:00 +0300'), (home + 'b', None)])
                self.assertEqual(db.execute('SELECT matched_in,excerpt FROM news_excerpts').fetchall(),
                                 [('page', 'Partner Satellite')])
                evidence.assert_ok('EXP-DISC-013', predicate=lambda r: r['proof']['new_mentions'] == added
                                   and r['proof']['pages_requested'] == 3 and r['proof']['articles'] == 5)
            direct_news(db, 'Orbit', ['Orbit'])
            self.assertEqual(read.call_count, 20)

    def test_sitemap_limits_depth_and_total_reads(self):
        home = 'https://press.example/'

        def index(*paths):
            maps = ''.join(f'<sitemap><loc>{home}{path}</loc></sitemap>' for path in paths)
            return f'<sitemapindex>{maps}</sitemapindex>'.encode()

        with patch('src.discovery._publisher_bytes', side_effect=[
            index('a', 'b', 'c'), index('nested'), index('too-deep'), TimeoutError('offline')
        ]) as read:
            with self.assertRaisesRegex(ValueError, 'offline'):
                _sitemap_entries('press.example', home + 'sitemap.xml')
            self.assertEqual([call.args[1] for call in read.call_args_list],
                             [home + path for path in ('sitemap.xml', 'a', 'nested', 'b')])

    def test_automatic_publisher_feed(self):
        attach(logging.getLogger('autofeeds'), expectation='EXP-DISC-012',
               anchor='src/discovery.py#publisher_feeds')
        google = b'''<rss><channel><item><title>Orbit launch - Press</title>
            <source url="https://press.example">Press</source><link>https://news.google.com/1</link>
            <pubDate>Mon, 14 Dec 2026 08:00:00 GMT</pubDate></item></channel></rss>'''
        home = b'''<link rel="alternate" type="application/rss+xml" href="//foreign.example/rss">
            <link rel="alternate" type="application/rss+xml" href="/invalid">
            <link rel="alternate" type="application/rss+xml; charset=utf-8" href="/feed">'''
        rss = b'''<rss xmlns:y="http://news.yandex.ru"><channel>
            <item><title>Orbit launch</title><link>https://press.example/1</link>
            <pubDate>Mon, 14 Dec 2026 11:00:00 +0300</pubDate></item>
            <item><title>Interview</title><link>https://press.example/2</link>
              <y:full-text>Partner Orbit</y:full-text></item>
            <item><title>Orbit</title><link>https://foreign.example/3</link></item>
            <item><title>Orbit ignore</title><link>https://press.example/4</link></item>
            </channel></rss>'''
        requested = []

        def read(domain, url, limit):
            requested.append(url)
            if domain == 'offline.example' or attempt == 2:
                raise TimeoutError('offline')
            return {'https://press.example/': home, 'https://press.example/invalid': b'not XML',
                    'https://press.example/feed': rss}[url]

        with TemporaryDirectory() as folder, patch('src.discovery.PUBLISHERS', {}), \
                patch('src.discovery._publisher_bytes', side_effect=read), \
                patch('src.discovery._fetch', return_value=google), patch('src.discovery.time') as clock:
            path = Path(folder) / 'news.db'
            for attempt, instant in enumerate((100, 200, 300, 400, 3900)):
                clock.return_value = instant
                db = sqlite3.connect(path)
                try:
                    if not attempt:
                        for domain in (b'press.example', b'offline.example', b'www.retail.ru', b'new-retail.ru'):
                            seed = google.replace(b'press.example', domain).replace(b'/1</link>', b'/' + domain + b'</link>')
                            discover(db, 'Orbit', seed)
                    self.assertEqual(monitor(db, 'Orbit', ['Orbit'], ['news'], exclusions=('ignore',)),
                                     (int(attempt == 0), {}))
                    self.assertEqual(db.execute("SELECT url FROM mentions WHERE domain='press.example' ORDER BY url").fetchall(),
                                     [('https://press.example/1',), ('https://press.example/2',)])
                    self.assertEqual(db.execute('SELECT matched_in, excerpt FROM news_excerpts').fetchall(),
                                     [('body', 'Partner Orbit')])
                    self.assertEqual(db.execute("SELECT url FROM publisher_feeds WHERE domain='press.example'").fetchone(),
                                     ('https://press.example/feed',))
                    evidence.assert_ok('EXP-DISC-012', predicate=lambda r: r['proof']['discovered'] == int(attempt == 0)
                                       and r['proof']['reused'] == int(attempt in (1, 4))
                                       and r['proof']['articles'] == (0 if attempt in (2, 3) else 3)
                                       and r['proof']['unavailable'] == int(attempt in (0, 2, 4)))
                finally:
                    db.close()
        self.assertEqual(requested, ['https://offline.example/', 'https://press.example/',
                                     'https://press.example/invalid', 'https://press.example/feed',
                                     'https://press.example/feed', 'https://press.example/feed',
                                     'https://offline.example/', 'https://press.example/feed'])

    def test_feed_private_address_is_skipped(self):
        with patch('src.discovery.socket.getaddrinfo', return_value=[(0, 0, 0, '', ('127.0.0.1', 443))]), \
                patch('src.discovery.socket.create_connection') as connect:
            with self.assertRaises(ValueError):
                _publisher_bytes('press.example', 'https://press.example/', 100)
            connect.assert_not_called()

    def test_namespaced_rss_keeps_interview_after_recommendations(self):
        attach(logging.getLogger('feeds'), expectation='EXP-DISC-011', anchor='src/discovery.py#direct_news')
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        feed = '''<rss xmlns="http://backend.userland.com/rss2" xmlns:y="http://news.yandex.ru"
                       xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:atom="http://www.w3.org/2005/Atom">
          <channel>
            <item><title>Интервью</title><atom:link href="https://other.example/"/>
              <link>https://foodretail.ru/news/1</link><pubDate>Mon, 14 Dec 2026 11:00:00 +0300</pubDate>
              <y:full-text>Введение
Читайте также:
ignore
Наш партнёр ВкусВилл Кафе</y:full-text></item>
            <item><title>Логистика</title><link>https://foodretail.ru/news/2</link>
              <y:full-text><![CDATA[<p>Склады</p><h4><p><a href="/old">ВкусВилл</a></p>
                <p><a href="/other">Доставка</a></p></h4>]]></y:full-text></item>
            <item><title>Обзор</title><link>https://foodretail.ru/news/3</link>
              <description><![CDATA[<div class="related"><div>ВкусВилл</div></div>]]></description>
              <y:full-text>Читайте также:
ВкусВилл
Другие магазины</y:full-text></item>
            <item><title>Кафе</title><link>https://foodretail.ru/news/4</link>
              <content:encoded>Введение</content:encoded>
              <y:full-text><![CDATA[<aside>ignore</aside><p>Партнёр <a href="/shop">ВкусВилл</a></p>]]></y:full-text></item>
            <item><title>ВкусВилл</title><link>https://foodretail.ru/news/5</link>
              <y:full-text>ignore</y:full-text></item>
          </channel></rss>'''.encode()
        with patch('src.discovery.PUBLISHERS', {'foodretail.ru': ('Foodretail', 'https://foodretail.ru/news/rss')}), \
                patch('src.discovery.urlopen', side_effect=[io.BytesIO(feed), io.BytesIO(feed)]), \
                patch('src.discovery._article_text') as fetch:
            for added in (2, 0):
                self.assertEqual(direct_news(db, 'VkusVill', ['ВкусВилл'], ('ignore',)), [])
                self.assertEqual(db.execute('SELECT count(*) FROM mentions').fetchone(), (2,))
                evidence.assert_ok('EXP-DISC-011', predicate=lambda r: r['proof']['new_body_matches'] == added
                                   and r['proof']['new_mentions'] == added and r['proof']['pages_read'] == 0)
            fetch.assert_not_called()
        self.assertEqual(db.execute('''SELECT url, matched_in, excerpt, published FROM mentions
                                      JOIN news_excerpts USING(brand,url) ORDER BY url''').fetchall(), [
            ('https://foodretail.ru/news/1', 'body', 'Введение Наш партнёр ВкусВилл Кафе',
             'Mon, 14 Dec 2026 11:00:00 +0300'),
            ('https://foodretail.ru/news/4', 'body', 'Партнёр ВкусВилл', None),
        ])

    def test_article_window_across_topics(self):
        attach(logging.getLogger('feeds'), expectation='EXP-DISC-011', anchor='src/discovery.py#direct_news')
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        feed = b'''<rss><channel>
            <item><title>First</title><link>https://foodretail.ru/news/1</link></item>
            <item><title>Second</title><link>https://foodretail.ru/news/2</link></item>
            </channel></rss>'''
        updated = feed.replace(b'</channel>', b'''<item><title>Beta update</title>
            <link>https://foodretail.ru/news/3</link></item></channel>''')
        with patch('src.discovery.PUBLISHERS', {'foodretail.ru': ('Foodretail', 'https://foodretail.ru/news/rss')}), \
                patch('src.discovery.PAGE_LIMIT', 1), patch('src.discovery.time') as clock, \
                patch('src.discovery.urlopen', side_effect=[io.BytesIO(xml) for xml in (feed, updated, updated)]), \
                patch('src.discovery._article_text', return_value='Alpha and Beta') as fetch:
            for instant, brand, expected in [(1000, 'Alpha', ['First']),
                                              (2799, 'Beta', ['First', 'Beta update']),
                                              (2800, 'Alpha', ['First', 'Second'])]:
                clock.return_value = instant
                self.assertEqual(direct_news(db, brand, [brand]), [])
                rows = db.execute('SELECT title FROM mentions WHERE brand=? ORDER BY rowid', (brand.lower(),))
                self.assertEqual([row[0] for row in rows], expected)
                self.assertEqual(fetch.call_count, 2 if instant == 2800 else 1)
                evidence.assert_ok('EXP-DISC-011', predicate=lambda r: r['proof']['new_page_matches'] == 1
                                   and r['proof']['pages_read'] == (2 if instant == 2800 else 1))

    def test_direct_publishers(self):
        attach(logging.getLogger('feeds'), expectation='EXP-DISC-011', anchor='src/discovery.py#direct_news')
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        google = b'''<rss><channel><item><title>Qegg launch - CNews</title>
            <source url="https://www.cnews.ru">CNews</source><link>https://news.google.com/a</link>
            <pubDate>Mon, 14 Dec 2026 08:00:00 GMT</pubDate></item></channel></rss>'''
        direct = b'''<rss><channel>
            <item><title>Qegg launch</title><link>https://www.cnews.ru/a</link>
            <pubDate>Mon, 14 Dec 2026 11:00:00 +0300</pubDate></item>
            <item><title>Q-Egg update</title><link>https://www.cnews.ru/b</link></item>
            <item><title>Qegg ignore</title><link>https://www.cnews.ru/c</link></item>
            <item><title>Qegg unrelated</title><link>https://other.example/d</link></item>
            </channel></rss>'''
        self.assertEqual(discover(db, 'Qegg', google), (1, 1))
        meatinfo = '''<rss><channel>
            <item><title>Новости Кьюэгг</title><link>https://meatinfo.ru/news/1</link></item>
            <item><title>Qegg ignore</title><link>https://meatinfo.ru/news/2</link></item>
            <item><title>Qegg Омск</title><link>https://omsk.meatinfo.ru/news/3</link></item>
            <item><title>Qegg unrelated</title><link>https://notmeatinfo.ru/news/4</link></item>
            <item><title>Qegg unrelated</title><link>https://meatinfo.ru.example/news/5</link></item>
            </channel></rss>'''.encode()

        vetandlife = '''<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
            <item><title>Новости Кьюэгг</title><link>https://vetandlife.ru/news/1</link></item>
            <item><title>Qegg news</title><link>https://vetandlife.ru/en/news/1</link></item>
            <item><title>Обзор</title><link>https://vetandlife.ru/news/2</link>
              <content:encoded><![CDATA[<p>Поставщик <b>Кьюэгг</b>&nbsp;расширяет сеть</p>]]></content:encoded></item>
            <item><title>Обзор</title><link>https://vetandlife.ru/news/3</link>
              <description><![CDATA[<a href="https://qegg.ru">источник</a><script>Qegg</script><style>Qegg</style>]]></description></item>
            <item><title>Обзор</title><link>https://vetandlife.ru/news/4</link>
              <description>Qegg</description><content:encoded>ignore</content:encoded></item>
            </channel></rss>'''.encode()
        foodretail = b'''<rss><channel>
            <item><title>Qegg launch</title><link>https://foodretail.ru/news/1</link></item>
            <item><title>Qegg ignore</title><link>https://foodretail.ru/news/2</link></item>
            <item><title>Retail update</title><link>https://foodretail.ru/news/3</link>
              <description>New: Q-Egg &amp; partners</description></item>
            <item><title>Interview</title><link>https://foodretail.ru/news/4</link></item>
            <item><title>Trends</title><link>https://foodretail.ru/news/5</link></item>
            </channel></rss>'''

        def fetch_feed(url, timeout):
            if url == 'https://www.sostav.ru/rss':
                raise OSError('offline')
            return io.BytesIO({'https://www.cnews.ru/inc/rss/news.xml': direct,
                               'https://meatinfo.ru/news/rss': meatinfo,
                               'https://vetandlife.ru/feed/': vetandlife,
                               'https://foodretail.ru/news/rss': foodretail}[url])

        def fetch_page(url, timeout):
            if url == 'https://foodretail.ru/news/3':
                raise TimeoutError('offline')
            body = {'https://foodretail.ru/news/4': 'Поставки <b>Кьюэгг</b> выросли',
                    'https://foodretail.ru/news/5': 'Qegg ignore'}.get(url, 'Other')
            page = f'''<p>Qegg</p><div class="news-content__text">
                <nav><p>Qegg</p></nav><div class="related"><p>Qegg</p></div>
                <p>{body}</p><aside><p>Qegg</p></aside></div><p>Qegg</p>'''
            response = io.BytesIO(page.encode())
            response.headers = Mock()
            response.headers.get_content_type.return_value = 'text/html'
            return response

        with patch('src.discovery.urlopen', side_effect=fetch_feed), patch('src.discovery._fetch', return_value=google), \
                patch('src.discovery.build_opener') as opener:
            opener.return_value.open.side_effect = fetch_page
            for added in (9, 0):
                self.assertEqual(monitor(db, 'Qegg', ['Qegg', 'Q-Egg', 'Кьюэгг'], ['news'], exclusions=('ignore',)),
                                  (added, {'news': 'Sostav: offline'}))
                evidence.assert_ok('EXP-DISC-011', predicate=lambda r: r['proof']['failed_feeds'] == 1
                                   and r['proof']['new_page_matches'] == int(added > 0)
                                   and r['proof']['new_mentions'] == added)
                self.assertEqual(opener.return_value.open.call_count, 8)
        self.assertEqual(db.execute('SELECT url FROM mentions ORDER BY url').fetchall(),
                          [('https://foodretail.ru/news/1',), ('https://foodretail.ru/news/3',),
                          ('https://foodretail.ru/news/4',),
                          ('https://meatinfo.ru/news/1',),
                          ('https://omsk.meatinfo.ru/news/3',),
                          ('https://vetandlife.ru/en/news/1',), ('https://vetandlife.ru/news/1',),
                          ('https://vetandlife.ru/news/2',),
                          ('https://www.cnews.ru/a',), ('https://www.cnews.ru/b',)])
        self.assertEqual(db.execute('SELECT domain FROM mentions WHERE title=?', ('Qegg Омск',)).fetchone(),
                         ('omsk.meatinfo.ru',))
        self.assertEqual(db.execute('SELECT matched_in, excerpt FROM news_excerpts ORDER BY matched_in').fetchall(),
                         [('body', 'Поставщик Кьюэгг расширяет сеть'), ('page', 'Поставки Кьюэгг выросли'),
                          ('summary', 'New: Q-Egg & partners')])

    def test_topic(self):
        attach(logging.getLogger('monitor'), expectation='EXP-DISC-006', anchor='src/monitor.py#monitor')
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        self.assertEqual(_variants('Додо Пицца', ['DodoPizza']),
                         ['Додо Пицца', 'ДодоПицца', 'dodo pizza', 'dodopizza'])
        queries = _variants('Орбит', ['Orbit'])
        args = db, 'Орбит', queries, list(CONNECTORS), Path('tests')
        with patch.dict(CONNECTORS, youtube=Mock(side_effect=ValueError('quota'))):
            self.assertEqual(monitor(*args), (5, {'youtube': 'quota'}))
        self.assertEqual(monitor(*args), (2, {}))
        self.assertEqual(monitor(*args), (0, {}))
        for table, total in [('mentions', 7), ('candidates', 4)]:
            self.assertEqual(db.execute(f'SELECT brand, count(*) FROM {table} GROUP BY brand').fetchall(),
                             [('орбит', total)])
        evidence.assert_ok('EXP-DISC-006', predicate=lambda r: r['proof']['new_mentions'] == 0)
