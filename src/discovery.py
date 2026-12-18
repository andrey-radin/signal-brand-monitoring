# <anchor7 module="discovery" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="brand.search, news.direct, news.autofeeds, news.sitemap, news.recovery, news.feed_search"
#          summary="Check manual and discovered publishers for headline, RSS, sitemap and article matches.">
#   <invariant id="INV-DISC-001" requirement="REQ-DISC-001" checks="EXP-DISC-001"
#              accepts="discover" proof="log" logs="discovery.completed">EXP-DISC-001 A brand search discovers publishers from matching headlines and a repeat adds zero duplicates</invariant>
#   <invariant id="INV-DISC-004" requirement="REQ-DISC-004" checks="EXP-DISC-004"
#              accepts="history" proof="log" logs="history.loaded">EXP-DISC-004 A shared archive returns only the requested platform and brand</invariant>
#   <invariant id="INV-DISC-011" requirement="REQ-DISC-011" checks="EXP-DISC-011"
#              accepts="direct_news" proof="log" logs="feeds.completed">EXP-DISC-011 Namespaced RSS finds Yandex body matches after recommendations without fetching pages or counting related links. Topics share cached pages for unchanged feeds within 30 minutes and still see fresh RSS. Direct feeds retain regional links, reject foreign hosts, find aliases once, ignore navigation and exclusions, merge Google copies and preserve RSS matches on page failure</invariant>
#   <invariant id="INV-DISC-012" requirement="REQ-DISC-012" checks="EXP-DISC-012"
#              accepts="publisher_feeds, publisher_address, validate_publisher" proof="log" logs="autofeeds.completed">EXP-DISC-012 News monitoring discovers a same-site feed, stores a body match and upgrades a Google link. Reopening the database reuses the feed without duplicate mentions. Invalid, private, foreign and control sources are skipped</invariant>
#   <invariant id="INV-DISC-013" requirement="REQ-DISC-013" checks="EXP-DISC-013"
#              accepts="sitemap_news" proof="log" logs="sitemap.completed">EXP-DISC-013 Without RSS a nested index yields a news headline and an article alias once despite a cycle and a broken map. At most four maps are tried. Foreign links, excluded text and navigation are ignored. A repeat adds no duplicates and lastmod is never a publication date</invariant>
#   <invariant id="INV-DISC-018" requirement="REQ-DISC-018" checks="EXP-DISC-018"
#              accepts="google_news" proof="log" logs="recovery.checked">EXP-DISC-018 A timeout, connection reset or DNS failure gets at most one retry for Google and direct feeds. Local redirects recover a feed, foreign and looping redirects fail, and after HTTP 429 another topic keeps RSS matches without calling Google until the stored pause expires</invariant>
#   <invariant id="INV-DISC-019" requirement="REQ-DISC-019" checks="EXP-DISC-019"
#              accepts="find_feed" proof="log" logs="feed_search.completed">EXP-DISC-019 A same-host fallback feed saves a dated body match and is reused without duplicates. Advertised and ordinary feed links take priority, foreign items are ignored, explicit URLs stay exact and discovery tries at most six candidates before sitemap fallback</invariant>
# </anchor7>
"""Однократный поиск упоминаний бренда в заголовках Google News RSS."""

import argparse
import ipaddress
import logging
import re
import socket
import sqlite3
import ssl
import sys
from contextlib import closing
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from html.parser import HTMLParser
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from threading import Lock
from time import monotonic, sleep, time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener, urlopen
from xml.etree import ElementTree as ET

from src.records import init_records


PUBLISHERS = {
    'www.cnews.ru': ('CNews', 'https://www.cnews.ru/inc/rss/news.xml'),
    'www.sostav.ru': ('Sostav', 'https://www.sostav.ru/rss'),
    'meatinfo.ru': ('Meatinfo', 'https://meatinfo.ru/news/rss'),
    'vetandlife.ru': ('Ветеринария и жизнь', 'https://vetandlife.ru/feed/'),
    'foodretail.ru': ('Foodretail', 'https://foodretail.ru/news/rss'),
}


ARTICLE_LAYOUTS = {
    'www.cnews.ru': ('/news/', 'article', 'news_container'),
    'www.sostav.ru': ('/publication/', 'div', 'article-content'),
    'meatinfo.ru': ('/news/', 'div', 'news-content__text'),
    'foodretail.ru': ('/news/', 'div', 'news-content__text'),
}
RSS_BODY = '{http://purl.org/rss/1.0/modules/content/}encoded'
YANDEX_BODY = '{http://news.yandex.ru}full-text'
RSS_NAMESPACE = '{http://backend.userland.com/rss2}'
PAGE_LIMIT = 8
PAGE_WINDOW = 30 * 60
CONTROL_HOSTS = ('retail.ru', 'new-retail.ru')
_google_lock = Lock()
_next_google = 0.0
GOOGLE_GAP = 3.0


def _fetch(brand: str, source_id: str | None = None) -> bytes:
    global _next_google
    search = f'"{brand}"' + (f' site:{source_id}' if source_id else '')
    query = urlencode(dict(q=search, hl='ru', gl='RU', ceid='RU:ru'))
    for attempt in range(2):
        with _google_lock:
            delay = _next_google - monotonic()
            if delay > 0:
                sleep(delay)
            _next_google = monotonic() + GOOGLE_GAP
        try:
            with urlopen(f'https://news.google.com/rss/search?{query}', timeout=20) as response:
                return response.read(4_000_000)
        except OSError as exc:
            if attempt or not _transient_error(exc):
                raise


def _transient_error(error: OSError) -> bool:
    cause = error.reason if isinstance(error, URLError) else error
    return isinstance(cause, (TimeoutError, ConnectionResetError, socket.gaierror))


def _retry_at(value: str, now: int) -> int:
    try:
        if value.isascii() and value.isdigit() and len(value) <= 10:
            return now + max(60, int(value))
        return max(now + 60, int(parsedate_to_datetime(value).timestamp()))
    except (TypeError, ValueError, OverflowError, OSError):
        return now + 900


def google_news(db: sqlite3.Connection, brand: str, source_id: str | None) -> bytes:
    """Share the provider cooldown across topics, without holding a write lock during I/O."""
    db.execute('''CREATE TABLE IF NOT EXISTS news_limits (
        provider TEXT PRIMARY KEY, retry_at INTEGER NOT NULL)''')
    if 'streak' not in {row[1] for row in db.execute('PRAGMA table_info(news_limits)')}:
        db.execute('ALTER TABLE news_limits ADD COLUMN streak INTEGER NOT NULL DEFAULT 0')
    row = db.execute("SELECT retry_at, streak FROM news_limits WHERE provider='google'").fetchone()
    until, streak = row if row else (0, 0)
    state = 'paused'
    if until <= time():
        try:
            result = _fetch(brand, source_id)
        except HTTPError as exc:
            if exc.code != 429:
                raise
            streak += 1
            backoff = 900 * 2 ** min(streak - 1, 2)
            until = max(_retry_at((exc.headers or {}).get('Retry-After', '').strip(), int(time())),
                        int(time()) + backoff)
            exc.close()
            with db:
                until = db.execute('''INSERT INTO news_limits(provider,retry_at,streak) VALUES('google',?,?)
                    ON CONFLICT(provider) DO UPDATE SET retry_at=max(retry_at,excluded.retry_at),
                    streak=excluded.streak RETURNING retry_at''', (until, streak)).fetchone()[0]
            state = 'limited'
        else:
            if streak:
                with db:
                    db.execute("UPDATE news_limits SET streak=0 WHERE provider='google'")
            return result
    logging.getLogger('recovery').info('recovery.checked', extra={'state': state, 'retry_at': until})
    resume = datetime.fromtimestamp(until, timezone.utc).astimezone().strftime('%d.%m %H:%M:%S %z')
    raise ValueError(f'HTTP 429 — поиск приостановлен до {resume}')


def _normalize(text: str) -> str:
    return ' '.join(text.casefold().replace('ё', 'е').split())


def _query(brand: str, topic: str | None = None) -> tuple[str, re.Pattern[str]]:
    key = _normalize(brand)
    if not key:
        raise ValueError('Укажите бренд')
    return _normalize(topic) if topic else key, re.compile(r'(?<!\w)' + re.escape(key) + r'(?!\w)')


def _matches(pattern: re.Pattern[str], text: str, exclusions: tuple[str, ...]) -> bool:
    normalized = _normalize(text)
    return bool(pattern.search(normalized)) and not any(term in normalized for term in exclusions)


def _schema(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS sources (
        domain TEXT PRIMARY KEY, name TEXT, discovered_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
    db.execute('''CREATE TABLE IF NOT EXISTS mentions (
        brand TEXT, url TEXT, domain TEXT REFERENCES sources(domain), title TEXT,
        published TEXT, found_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(brand, url))''')


    db.execute('''CREATE TABLE IF NOT EXISTS article_cache (
        url TEXT PRIMARY KEY, text TEXT NOT NULL, expires INTEGER NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS article_windows (
        domain TEXT PRIMARY KEY, started INTEGER NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS news_excerpts (
        brand TEXT, url TEXT, matched_in TEXT NOT NULL, excerpt TEXT NOT NULL,
        PRIMARY KEY(brand, url))''')
    db.execute('''CREATE TABLE IF NOT EXISTS candidates (
        brand TEXT, domain TEXT REFERENCES sources(domain), PRIMARY KEY(brand, domain))''')
    db.execute('''CREATE TABLE IF NOT EXISTS publisher_feeds (
        domain TEXT PRIMARY KEY, url TEXT, retry_at INTEGER NOT NULL, status TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS feed_visits (
        brand TEXT, domain TEXT, checked INTEGER NOT NULL, PRIMARY KEY(brand, domain))''')
    db.execute('''CREATE TABLE IF NOT EXISTS sitemap_visits (
        brand TEXT, domain TEXT, checked INTEGER NOT NULL, status TEXT NOT NULL,
        PRIMARY KEY(brand, domain))''')
    db.execute('''CREATE TABLE IF NOT EXISTS paused_publishers (
        brand TEXT, domain TEXT, PRIMARY KEY(brand,domain))''')
    db.execute('''CREATE TABLE IF NOT EXISTS manual_publishers (
        brand TEXT, domain TEXT REFERENCES sources(domain), feed TEXT, PRIMARY KEY(brand,domain))''')
    db.execute('''CREATE TABLE IF NOT EXISTS publisher_checks (
        brand TEXT, domain TEXT, checked INTEGER NOT NULL, method TEXT NOT NULL,
        scanned INTEGER, error TEXT, PRIMARY KEY(brand,domain))''')
    db.execute('''CREATE TABLE IF NOT EXISTS hidden_mentions (
        brand TEXT, url TEXT, PRIMARY KEY(brand,url))''')
    init_records(db)


def _paused(db: sqlite3.Connection, key: str) -> set[str]:
    return {row[0] for row in db.execute('SELECT domain FROM paused_publishers WHERE brand=?', (key,))}


def _record_check(db: sqlite3.Connection, key: str, domain: str, method: str,
                  scanned: int | None, error: str | None = None) -> None:
    db.execute('INSERT OR REPLACE INTO publisher_checks VALUES(?,?,?,?,?,?)',
               (key, domain, int(time()), method, scanned, error))


def history(db: sqlite3.Connection, brand: str, platform: str) -> list[tuple]:
    """Вернуть публикации площадки и кандидатов без упоминаний."""
    filters = {'news': "instr(domain, ':') = 0", 'youtube': "domain LIKE 'youtube:%'",
               'vk': "domain LIKE 'vk:%'", 'telegram': "domain LIKE 'telegram:%'", 'dzen': "domain LIKE 'dzen:%'",
               'yandex': "domain LIKE 'yandex:%'", '2gis': "domain LIKE '2gis:%'",
               'avito': "domain LIKE 'avito:%'", 'rutube': "domain LIKE 'rutube:%'",
               'ok': "domain LIKE 'ok:%'", 'pikabu': "domain LIKE 'pikabu:%'",
               'tenchat': "domain LIKE 'tenchat:%'", 'habr': "domain LIKE 'habr:%'",
               'otzovik': "domain LIKE 'otzovik:%'", 'irecommend': "domain LIKE 'irecommend:%'",
               'yell': "domain LIKE 'yell:%'", 'google_maps': "domain LIKE 'google_maps:%'"}
    rows = db.execute(f'''WITH catalog AS (
            SELECT brand, domain FROM candidates WHERE brand=?
            UNION SELECT brand, domain FROM mentions WHERE brand=?
        ) SELECT name, domain, title, url FROM catalog JOIN sources USING(domain)
          LEFT JOIN mentions USING(brand,domain) WHERE {filters[platform]}
          ORDER BY mentions.rowid DESC, domain''', (_normalize(brand),) * 2).fetchall()
    logging.getLogger('history').info('history.loaded', extra={'platform': platform, 'rows': len(rows)})
    return rows


def _day(value: str | None) -> str | None:
    try:
        stamp = parsedate_to_datetime(value or '')
        if stamp.tzinfo:
            return stamp.astimezone(timezone.utc).date().isoformat()
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def _publisher_host(host: str, publisher: str) -> bool:
    root = publisher.removeprefix('www.')
    return host == root or host.endswith('.' + root)


def _store_news(db: sqlite3.Connection, key: str, url: str, domain: str, title: str,
                published: str | None) -> int:
    # Only merge across channels. Two publisher URLs can represent different articles.
    direct_source = any(_publisher_host(domain, site) for site in PUBLISHERS) or db.execute(
        '''SELECT 1 FROM publisher_feeds WHERE domain=? AND url IS NOT NULL
           UNION ALL SELECT 1 FROM manual_publishers WHERE brand=? AND domain=?''', (domain, key, domain)).fetchone()
    if not direct_source and published:
        direct_source = db.execute('SELECT 1 FROM sitemap_visits WHERE brand=? AND domain=? AND status=?',
                                   (key, domain, 'active')).fetchone()
    day = _day(published) if direct_source else None
    if day:
        direct = urlsplit(url).hostname == domain
        copies = db.execute('''SELECT url, published FROM mentions
                               WHERE brand=? AND domain=? AND title=?''', (key, domain, title))
        for old_url, old_date in copies.fetchall():
            if _day(old_date) != day:
                continue
            if not direct and urlsplit(old_url).hostname == domain:
                return 0
            if direct and urlsplit(old_url).hostname == 'news.google.com':
                db.execute('UPDATE OR IGNORE mentions SET url=?, published=? WHERE brand=? AND url=?',
                           (url, published, key, old_url))
                return 0
    return db.execute('''INSERT OR IGNORE INTO mentions(brand,url,domain,title,published)
                         VALUES(?,?,?,?,?)''', (key, url, domain, title, published)).rowcount


def _atom_items(root: ET.Element, base: str) -> list[ET.Element]:
    ns = '{http://www.w3.org/2005/Atom}'
    items = []
    for entry in root.findall(ns + 'entry'):
        href = next((node.get('href') for node in entry.findall(ns + 'link')
                     if node.get('rel', 'alternate') == 'alternate' and node.get('href')
                     and node.get('type', 'text/html').split(';')[0] in ('text/html', 'application/xhtml+xml')), None)
        if not href:
            continue
        try:
            url = urljoin(base, href.strip())
        except ValueError:
            continue
        item = ET.Element('item')
        ET.SubElement(item, 'link').text = url
        for source, target in [('title', 'title'), ('summary', 'description'), ('content', RSS_BODY)]:
            node = entry.find(ns + source)
            if node is not None and not node.get('src') and node.get('type', 'text') in ('text', 'html', 'xhtml', 'text/html'):
                text = ' '.join(node.itertext()).strip()
                ET.SubElement(item, target).text = _rss_text(text) if target == 'title' else text
        date = _sitemap_date(entry.findtext(ns + 'published', ''))
        if date:
            ET.SubElement(item, 'pubDate').text = date
        items.append(item)
    return items


def _rss_items(data: bytes, base: str = '') -> list[ET.Element]:
    if b'<!DOCTYPE' in data or b'\x00' in data:
        raise ValueError('Неподдерживаемый XML ленты')
    root = ET.fromstring(data)
    if root.tag == '{http://www.w3.org/2005/Atom}feed':
        return _atom_items(root, base)
    for element in root.iter():
        element.tag = element.tag.removeprefix(RSS_NAMESPACE)
    channel = root.find('channel')
    if channel is None:
        raise ValueError('Нет канала RSS')
    return channel.findall('item')


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.hidden: list[str] = []
        self.heading: int | None = None
        self.in_link = False
        self.link_paragraphs = 0

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.append(tag)
            return
        classes = (dict(attrs).get('class') or '').split()
        if tag in ('script', 'style', 'template', 'nav', 'aside', 'footer') or (
            tag in ('div', 'section', 'ul', 'p', 'a') and
            any(c.startswith(('related', 'recommend', 'same-news', 'read-also')) for c in classes)
        ):
            self.hidden.append(tag)
            self.parts.append(' ')
            return
        if tag == 'h4':
            self.heading = len(self.parts)
            self.link_paragraphs = 0
        elif tag == 'a':
            self.in_link = True
        elif tag == 'p' and self.heading is not None:
            self.link_paragraphs += 1
        if tag in ('br', 'p', 'div', 'li', 'tr', 'td', 'h1', 'h2', 'h3', 'h4'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag == 'a':
            self.in_link = False
        if tag == 'h4':
            # Retail.ru wraps related links in paragraphs inside a single heading.
            if self.heading is not None and self.link_paragraphs:
                del self.parts[self.heading:]
            self.heading = None
        if tag in ('p', 'div', 'li', 'tr', 'td', 'h1', 'h2', 'h3', 'h4'):
            self.parts.append(' ')

    def handle_data(self, data):
        if not self.hidden:
            if not self.in_link and data.strip():
                self.heading = None
            self.parts.append(data)


def _rss_text(markup: str) -> str:
    parser = _VisibleText()
    parser.feed(markup)
    parser.close()
    return ' '.join(''.join(parser.parts).split())


def _rss_bodies(item: ET.Element) -> list[str]:
    bodies = []
    for field in (RSS_BODY, YANDEX_BODY):
        markup = item.findtext(field, '').strip()
        if markup:
            # New Retail inserts a one-line recommendation even mid-interview.
            if field == YANDEX_BODY and '<' not in markup:
                markup = re.sub(r'(?im)^[ \t]*Читайте также:[ \t]*\r?\n[^\r\n]+', '', markup)
            bodies.append(markup)
    return bodies


class _ArticleText(HTMLParser):
    """Read paragraphs inside the publisher's editorial container only."""

    def __init__(self, tag: str, marker: str):
        super().__init__()
        self.tag = tag
        self.marker = marker
        self.stack: list[str] = []
        self.skip = 0
        self.done = False
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if self.done or tag in ('area', 'base', 'col', 'embed', 'hr', 'img', 'input', 'link',
                                'meta', 'param', 'source', 'track', 'wbr'):
            return
        classes = (dict(attrs).get('class') or '').split()
        if not self.stack and (tag != self.tag or (self.marker and self.marker not in classes)):
            return
        if tag == 'br':
            self.parts.append(' ')
            return
        self.stack.append(tag)
        excluded = ('promoblock', 'recommend', 'banner', 'article-', 'share-', 'event_list', 'same-news', 'related')
        if len(self.stack) > 1 and not self.skip and (
            tag in ('nav', 'aside', 'footer', 'script', 'style', 'template', 'form')
            or (tag == 'header' and self.marker) or 'hidden' in dict(attrs)
            or any(c.startswith(excluded) for c in classes if self.marker or c != 'article-body')
        ):
            self.skip = len(self.stack)
        if tag == 'p' or (not self.marker and tag == 'h1'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in self.stack:
            while self.stack.pop() != tag:
                pass
            if len(self.stack) < self.skip:
                self.skip = 0
            self.done = not self.stack

    def handle_data(self, data):
        if not self.skip and ('p' in self.stack or (not self.marker and 'h1' in self.stack)):
            self.parts.append(data)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _article_text(url: str, domain: str) -> str:
    _, tag, marker = ARTICLE_LAYOUTS[domain]
    with build_opener(_NoRedirect()).open(url, timeout=4) as response:
        if response.headers.get_content_type() != 'text/html':
            return ''
        raw = response.read(2_000_000)
    parser = _ArticleText(tag, marker)
    parser.feed(raw.decode('utf-8', errors='replace'))
    parser.close()
    return ' '.join(''.join(parser.parts).split())[:100_000]


def _page_texts(db: sqlite3.Connection, domain: str, items: list[ET.Element]) -> dict[str, str]:
    if domain not in ARTICLE_LAYOUTS:
        return {}
    pages = {}
    pending = []
    now = int(time())
    window = db.execute('SELECT started FROM article_windows WHERE domain=? AND started>?',
                        (domain, now - PAGE_WINDOW)).fetchone()
    # Evaluate cache expiry at the same instant for every topic in this batch.
    cutoff = window[0] if window else now
    for item in items:
        url = item.findtext('link', '').strip()
        if _rss_bodies(item) or url in pending:
            continue
        try:
            link = urlsplit(url)
        except ValueError:
            continue
        if (link.scheme != 'https' or link.netloc != link.hostname
                or not _publisher_host(link.hostname or '', domain)
                or not link.path.startswith(ARTICLE_LAYOUTS[domain][0])):
            continue
        cached = db.execute('SELECT text FROM article_cache WHERE url=? AND expires>?', (url, cutoff)).fetchone()
        if cached is not None:
            pages[url] = cached[0]
        elif not window and len(pending) < PAGE_LIMIT:
            pending.append(url)

    # Finish network reads before opening the SQLite write transaction.
    fresh = []
    deadline = monotonic() + 8
    for url in pending:
        if monotonic() >= deadline:
            break
        try:
            text = _article_text(url, domain)
        except (OSError, HTTPException, ValueError, AssertionError):
            text = ''
        pages[url] = text
        fresh.append((url, text, now + (86400 if text else 3600)))
    if fresh:
        with db:
            published = db.execute('''INSERT INTO article_windows VALUES(?,?)
                ON CONFLICT(domain) DO UPDATE SET started=excluded.started WHERE started<=?''',
                                   (domain, now, now - PAGE_WINDOW)).rowcount
            if published:
                db.execute('DELETE FROM article_cache WHERE expires<=?', (now - PAGE_WINDOW,))
                db.executemany('INSERT OR REPLACE INTO article_cache VALUES(?,?,?)', fresh)
        if not published:
            # A concurrent collector committed its batch during the network reads.
            return _page_texts(db, domain, items)
    return pages


def _rss_match(item: ET.Element, title: str, patterns: list[re.Pattern[str]],
               exclusions: tuple[str, ...], page: str) -> tuple[str, str] | None:
    fields = [('title', title), ('summary', _rss_text(item.findtext('description', '')))]
    fields.extend(('body', _rss_text(body)) for body in _rss_bodies(item))
    fields.append(('page', page))
    normalized = [(key, text, _normalize(text)) for key, text in fields]
    if any(term in value for _, _, value in normalized for term in exclusions):
        return None
    for key, text, value in normalized:
        for pattern in patterns:
            if match := pattern.search(value):
                start = max(0, match.start() - 80)
                end = match.end() + 80
                return key, ('…' if start else '') + text[start:end] + ('…' if end < len(text) else '')
    return None


class _FeedLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[str] = []
        self.anchors: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in ('link', 'a'):
            return
        fields = dict(attrs)
        rel = (fields.get('rel') or '').lower().split()
        mime = (fields.get('type') or '').split(';')[0].strip().lower()
        href = (fields.get('href') or '').strip()
        if not href:
            return
        if 'alternate' in rel and mime in ('application/rss+xml', 'application/atom+xml'):
            self.links.append(href)
        elif tag == 'a' and (re.search(r'(?:^|/)(?:rss|feed|atom)(?:\.xml|\.php)?(?:/|[?#]|$)', href, re.I)
                             or re.search(r'\b(?:rss|atom)\b', fields.get('title') or '', re.I)):
            self.anchors.append(href)


def _publisher_bytes(domain: str, url: str, limit: int) -> bytes:
    seen = set()
    retried = False
    while True:
        link = urlsplit(url)
        if link.scheme != 'https' or link.netloc.lower() != domain or link.hostname != domain:
            raise ValueError('Чужой адрес ленты')
        if url in seen or len(seen) >= 4:
            raise ValueError('Цикл или слишком много перенаправлений')
        try:
            result = _publisher_request(domain, url, limit)
        except OSError as exc:
            if retried or not _transient_error(exc):
                raise
            retried = True
            sleep(0.25)
            continue
        if isinstance(result, bytes):
            return result
        seen.add(url)
        url = urljoin(url, result).split('#', 1)[0]


def _publisher_request(domain: str, url: str, limit: int) -> bytes | str:
    """Connect to the checked public address, keeping the publisher name for TLS."""
    link = urlsplit(url)
    addresses = socket.getaddrinfo(domain, 443, type=socket.SOCK_STREAM)
    ips = [ipaddress.ip_address(row[4][0]) for row in addresses]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise ValueError('Непубличный адрес издания')
    ip = min(ips, key=lambda address: address.version)
    context = ssl.create_default_context()
    with closing(HTTPSConnection(domain, timeout=4, context=context)) as connection:
        with socket.create_connection((str(ip), 443), timeout=4) as raw:
            connection.sock = context.wrap_socket(raw, server_hostname=domain)
            path = link.path or '/'
            connection.request('GET', path + ('?' + link.query if link.query else ''),
                               headers={'User-Agent': 'BrandDiscovery/1.0'})
            with connection.getresponse() as response:
                if response.status in (301, 302, 307, 308) and (location := response.getheader('Location')):
                    return location
                if response.status != 200:
                    raise ValueError(f'HTTP {response.status}')
                return response.read(limit)


def _feed_source(domain: str) -> bool:
    if len(domain) > 253 or not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z][a-z0-9-]{1,62}', domain):
        return False
    return not any(_publisher_host(domain, site) for site in (*PUBLISHERS, *CONTROL_HOSTS, 'vk.ru', 'vk.com'))


class _InvalidFeed(ValueError):
    pass


def _feed_candidates(domain: str) -> dict[str, str]:
    home = f'https://{domain}/'
    parser = _FeedLinks()
    parser.feed(_publisher_bytes(domain, home, 512_000).decode('utf-8', errors='replace'))
    parser.close()
    common = ('/rss', '/rss.xml', '/feed/', '/rss/', '/atom.xml')
    urls = {}
    for origin, links in [('declared', parser.links), ('anchor', parser.anchors), ('common', common)]:
        for href in links:
            try:
                link = urlsplit(urljoin(home, href))
            except ValueError:
                continue
            if link.scheme == 'https' and link.netloc.lower() == domain and link.hostname == domain:
                url = link._replace(netloc=domain, fragment='').geturl()
                if url != home:
                    urls.setdefault(url, origin)
            if len(urls) == 6:
                return urls
    return urls


def find_feed(domain: str, known: str | None, *, deadline: float | None = None) -> tuple[str, list[ET.Element]] | None:
    if deadline is None:
        deadline = monotonic() + 12
    urls = {known: 'saved'} if known else _feed_candidates(domain)
    for attempt, (url, origin) in enumerate(urls.items(), 1):
        if monotonic() >= deadline:
            raise TimeoutError('Истекло время поиска ленты')
        try:
            items = _rss_items(_publisher_bytes(domain, url, 4_000_000), url)
            valid = []
            for item in items:
                try:
                    link = urlsplit(item.findtext('link', '').strip())
                except ValueError:
                    continue
                if link.scheme in ('http', 'https') and link.netloc.lower() == domain and (
                        link.path not in ('', '/') or link.query) and any(item.findtext(field, '').strip()
                        for field in ('title', 'description', RSS_BODY, YANDEX_BODY)):
                    valid.append(item)
            if valid:
                logging.getLogger('feed_search').info('feed_search.completed', extra={
                    'origin': origin, 'attempts': attempt, 'articles': len(valid),
                })
                return url, valid
        except (OSError, HTTPException, ValueError, ET.ParseError, LookupError) as exc:
            if known:
                raise ValueError(f'Ошибка чтения ленты — {exc}') from exc
            continue
    if known or 'declared' in urls.values():
        raise _InvalidFeed('Нет доступной ленты с публикациями издания')
    return None


def publisher_address(address: str) -> tuple[str, str | None]:
    link = urlsplit(address if '://' in address else 'https://' + address)
    host = link.hostname or ''
    if (link.scheme != 'https' or link.netloc.lower() != host or not _feed_source(host)
            or any(c.isspace() for c in address) or '\\' in address):
        raise ValueError('Invalid publisher')
    if link.path in ('', '/') and not link.query:
        return host, None
    return host, link._replace(netloc=host, fragment='').geturl()


def validate_publisher(domain: str, feed: str | None) -> str | None:
    """A null feed represents a verified sitemap, never a failed RSS URL."""
    try:
        result = find_feed(domain, feed)
        if result:
            return result[0]
    except (OSError, HTTPException, ValueError, AssertionError) as exc:
        if feed:
            raise ValueError('Не удалось прочитать RSS или Atom с публикациями этого домена.') from exc
    try:
        _sitemap_entries(domain, f'https://{domain}/sitemap.xml')
    except (OSError, HTTPException, ValueError, ET.ParseError, LookupError) as exc:
        raise ValueError('Лента и карта сайта недоступны. Укажите прямую ссылку на RSS или Atom.') from exc
    return None


def publisher_feeds(db: sqlite3.Connection, key: str) -> dict[str, list[ET.Element]]:
    """Rotate known feeds per topic and try two additional publisher homepages."""
    now = int(time())
    rows = db.execute('''SELECT m.domain, f.url, f.status FROM mentions m
        LEFT JOIN publisher_feeds f ON f.domain=m.domain
        LEFT JOIN feed_visits v ON v.domain=m.domain AND v.brand=?
        WHERE instr(m.domain, ':')=0 AND coalesce(f.retry_at,0)<=?
        AND NOT EXISTS (SELECT 1 FROM manual_publishers p WHERE p.domain=m.domain AND p.brand IN (m.brand,?))
        GROUP BY m.domain ORDER BY coalesce(v.checked,0), max(m.brand=?) DESC,
                                   count(*) DESC, m.domain''', (key, now, key, key)).fetchall()
    feeds = {}
    paused = _paused(db, key)
    rows = [row for row in rows if row[0] not in paused]
    discovered = reused = unavailable = 0
    candidates = [row for row in rows if not row[1] and _feed_source(row[0])][:2]
    saved = [row for row in rows if row[1] and _feed_source(row[0])][:3]
    manual = db.execute('''SELECT p.domain,p.feed,'manual' FROM manual_publishers p
        LEFT JOIN feed_visits v USING(brand,domain) LEFT JOIN paused_publishers s USING(brand,domain)
        WHERE p.brand=? AND p.feed IS NOT NULL AND s.domain IS NULL
        ORDER BY v.checked,p.domain LIMIT 3''', (key,)).fetchall()
    deadline = monotonic() + 12
    queue = manual[:1] + saved[:1] + candidates[:1] + manual[1:] + saved[1:] + candidates[1:]
    visits = dict(db.execute('SELECT domain,checked FROM feed_visits WHERE brand=?', (key,)))
    # Rotate the first slot across groups even if one slow host consumed the last batch.
    if queue:
        first = min(range(len(queue)), key=lambda i: visits.get(queue[i][0], 0))
        queue.insert(0, queue.pop(first))
    for domain, known, previous in queue:
        if monotonic() >= deadline:
            break
        url = known
        try:
            result = find_feed(domain, known, deadline=deadline)
            if result:
                url, feeds[domain] = result
                discovered += int(not known)
                reused += int(bool(known))
                status, retry_at = 'active', 0
            else:
                status, retry_at = 'no_rss', now + 7 * 86400
        except _InvalidFeed:
            unavailable += 1
            url, status, retry_at = None, 'invalid_rss', now + 3600
        except (OSError, HTTPException, ValueError, AssertionError) as exc:
            unavailable += 1
            status, retry_at = str(exc)[:160], now + 3600
            if previous != 'active':
                url = None  # Rediscover moved feeds after two consecutive failures.
        with db:
            if previous != 'manual':
                db.execute('INSERT OR REPLACE INTO publisher_feeds VALUES(?,?,?,?)', (domain, url, retry_at, status))
            db.execute('INSERT OR REPLACE INTO feed_visits VALUES(?,?,?)', (key, domain, now))
            if status != 'active':
                issue = {'invalid_rss': 'Лента недоступна', 'no_rss': None}.get(status, status)
                _record_check(db, key, domain, 'rss' if previous == 'manual' else 'discovery', None, issue)
    logging.getLogger('autofeeds').info('autofeeds.completed', extra={
        'discovered': discovered, 'reused': reused, 'unavailable': unavailable,
        'articles': sum(map(len, feeds.values())),
    })
    return feeds


_NEWS = '{http://www.google.com/schemas/sitemap-news/0.9}'


def _sitemap_entries(domain: str, url: str) -> list[tuple[str, ET.Element]]:
    pending = [(url, 0)]
    visited = set()
    error = 'No usable sitemap'
    while pending and len(visited) < 4:
        current, depth = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        try:
            index, entries = _read_sitemap(domain, current)
        except (OSError, HTTPException, ValueError, ET.ParseError, LookupError) as exc:
            error = str(exc) or type(exc).__name__
            continue
        if not index:
            return entries[:100]
        if depth < 2:
            pending.extend((link, depth + 1) for link, _ in reversed(entries))
    raise ValueError(error)


def _read_sitemap(domain: str, url: str) -> tuple[bool, list[tuple[str, ET.Element]]]:
    data = _publisher_bytes(domain, url, 4_000_001)
    if len(data) > 4_000_000 or b'<!DOCTYPE' in data or b'\x00' in data:
        raise ValueError('Unsupported sitemap')
    root = ET.fromstring(data)
    index = root.tag in ('sitemapindex', '{http://www.sitemaps.org/schemas/sitemap/0.9}sitemapindex')
    if not index and root.tag not in ('urlset', '{http://www.sitemaps.org/schemas/sitemap/0.9}urlset'):
        raise ValueError('Invalid sitemap')
    entries = {}
    for node in root.iterfind('{*}sitemap' if index else '{*}url'):
        try:
            link = urlsplit(node.findtext('{*}loc', '').strip())
        except ValueError:
            continue
        if re.search(r'(?:^|[/_-])(?:tags?|authors?|categor(?:y|ies)|rubrics?)(?:[./_-]|$)', link.path, re.I):
            continue
        if link.scheme == 'https' and link.netloc.lower() == domain and link.path not in ('', '/'):
            entries.setdefault(link.geturl().split('#')[0], node)
    if not entries:
        raise ValueError('Empty sitemap')
    ordered = sorted(entries.items(), key=lambda pair: pair[1].findtext('{*}lastmod', ''), reverse=True)
    if index:
        ordered.sort(key=lambda pair: not re.search(r'\b(?:news|posts?|articles?)\b', urlsplit(pair[0]).path, re.I))
    return index, ordered


def _sitemap_date(value: str) -> str | None:
    try:
        stamp = datetime.fromisoformat(value.strip())
        if stamp.tzinfo:
            return format_datetime(stamp)
    except ValueError:
        pass
    return None


def sitemap_news(db: sqlite3.Connection, key: str, patterns: list[re.Pattern[str]],
                 exclusions: tuple[str, ...]) -> int:
    """Try one publisher per topic, independently of the RSS rediscovery interval."""
    now = int(time())
    rows = db.execute('''WITH eligible AS (
        SELECT domain FROM publisher_feeds WHERE url IS NULL AND status IN ('no_rss','invalid_rss')
        AND domain NOT IN (SELECT domain FROM manual_publishers WHERE brand=?)
        UNION SELECT domain FROM manual_publishers WHERE brand=? AND feed IS NULL
    ) SELECT f.domain FROM eligible f LEFT JOIN sitemap_visits v ON v.domain=f.domain AND v.brand=?
        WHERE v.checked IS NULL OR v.checked<=? ORDER BY v.checked, f.domain''', (key, key, key, now - PAGE_WINDOW))
    paused = _paused(db, key)
    domain = next((host for host, in rows if host not in paused and _feed_source(host)), None)
    if not domain:
        return 0
    deadline = monotonic() + 8
    try:
        entries = _sitemap_entries(domain, f'https://{domain}/sitemap.xml')
        status = 'active'
    except (OSError, HTTPException, ValueError, ET.ParseError, LookupError) as exc:
        entries, status = [], str(exc)[:160]
    matches = []
    pages = scanned = failed_pages = 0
    for url, node in entries:
        title = node.findtext(f'{_NEWS}news/{_NEWS}title', '').strip()
        published = _sitemap_date(node.findtext(f'{_NEWS}news/{_NEWS}publication_date', ''))
        text = ''
        if not title:
            if pages >= 3 or monotonic() >= deadline:
                continue
            pages += 1
            try:
                parser = _ArticleText('article', '')
                parser.feed(_publisher_bytes(domain, url, 1_000_000).decode('utf-8', errors='replace'))
                parser.close()
                text = ' '.join(''.join(parser.parts).split())[:100_000]
            except (OSError, HTTPException, ValueError, AssertionError):
                failed_pages += 1
                continue
        if not title and not text:
            continue
        scanned += 1
        if match := _rss_match(ET.Element('item'), title, patterns, exclusions, text):
            matches.append((url, title, published, match))
    added = 0
    with db:
        db.execute('INSERT OR REPLACE INTO sitemap_visits VALUES(?,?,?,?)', (key, domain, now, status))
        issue = f'Не удалось загрузить страниц — {failed_pages}' if failed_pages else None
        _record_check(db, key, domain, 'sitemap', scanned if entries else None,
                      issue if entries else status or 'Карта недоступна')
        for url, title, published, match in matches:
            inserted = _store_news(db, key, url, domain, title or match[1], published)
            added += inserted
            if inserted and match[0] == 'page':
                db.execute('INSERT OR REPLACE INTO news_excerpts VALUES(?,?,?,?)', (key, url, *match))
    logging.getLogger('sitemap').info('sitemap.completed', extra={
        'publisher': domain, 'articles': len(entries), 'pages_requested': pages, 'new_mentions': added,
    })
    return added


def _direct_items(url: str) -> list[ET.Element]:
    for attempt in range(2):
        try:
            with urlopen(url, timeout=6) as response:
                return _rss_items(response.read(4_000_000))
        except OSError as exc:
            if attempt or not _transient_error(exc):
                raise
            sleep(0.25)


def direct_news(db: sqlite3.Connection, brand: str, queries: list[str],
                exclusions: tuple[str, ...] = ()) -> list[str]:
    """Проверить каждую ленту один раз для всех вариантов названия."""
    _schema(db)
    key = _normalize(brand)
    patterns = [_query(term)[1] for term in queries]
    failures = []
    added = 0
    page_hits = 0
    body_hits = 0
    pages_read = 0
    automatic = publisher_feeds(db, key)
    added += sitemap_news(db, key, patterns, exclusions)
    paused = _paused(db, key)
    for domain in [*PUBLISHERS, *automatic]:
        if domain in paused:
            continue
        name = domain
        try:
            if domain in automatic:
                items = automatic[domain]
            else:
                name, feed_url = PUBLISHERS[domain]
                items = _direct_items(feed_url)
            pages = _page_texts(db, domain, items)
            pages_read += sum(bool(text) for text in pages.values())
            with db:
                scanned = 0
                for item in items:
                    title = item.findtext('title', '').strip()
                    url = item.findtext('link', '').strip()
                    try:
                        host = urlsplit(url).hostname or ''
                    except ValueError:
                        continue
                    if host in paused or not url.startswith(('https://', 'http://')) or not _publisher_host(host, domain):
                        continue
                    scanned += 1
                    match = _rss_match(item, title, patterns, exclusions, pages.get(url, ''))
                    if not match:
                        continue
                    db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)', (host, name))
                    inserted = _store_news(db, key, url, host, title or match[1], item.findtext('pubDate'))
                    added += inserted
                    if inserted and match[0] != 'title':
                        page_hits += int(match[0] == 'page')
                        body_hits += int(match[0] == 'body')
                        db.execute('INSERT OR REPLACE INTO news_excerpts VALUES(?,?,?,?)', (key, url, *match))
                _record_check(db, key, domain, 'rss', scanned)
        except (OSError, HTTPException, ET.ParseError, ValueError, LookupError) as exc:
            with db:
                _record_check(db, key, domain, 'rss', None, str(exc)[:160] or type(exc).__name__)
            failures.append(f'{name}: {exc}')
    logging.getLogger('feeds').info('feeds.completed', extra={
        'new_mentions': added, 'failed_feeds': len(failures),
        'pages_read': pages_read, 'new_page_matches': page_hits, 'new_body_matches': body_hits,
    })
    return failures


def discover(db: sqlite3.Connection, brand: str, feed: bytes | None = None,
             *, topic: str | None = None, exclusions: tuple[str, ...] = (),
             source_id: str | None = None) -> tuple[int, int]:
    """Вернуть число новых доменов и новых совпадений для бренда."""
    key, pattern = _query(brand, topic)
    channel = ET.fromstring(google_news(db, brand.strip(), source_id) if feed is None else feed).find('channel')
    if channel is None:
        raise ValueError('Нет канала RSS')

    publishers = matches = 0
    with db:
        _schema(db)
        paused = _paused(db, key)
        for item in channel.findall('item'):
            source = item.find('source')
            if source is None:
                continue
            name = (source.text or '').strip()
            domain = urlsplit(source.get('url', '')).hostname
            url = item.findtext('link', '').strip()
            title = item.findtext('title', '').strip().removesuffix(f' - {name}')
            if domain in paused or (source_id and domain != source_id):
                continue
            if not domain or not url.startswith(('https://', 'http://')) or not _matches(pattern, title, exclusions):
                continue
            publishers += db.execute(
                'INSERT OR IGNORE INTO sources(domain, name) VALUES (?, ?)', (domain, name)
            ).rowcount
            matches += _store_news(db, key, url, domain, title, item.findtext('pubDate'))
    logging.getLogger('discovery').info(
        'discovery.completed', extra={'new_sources': publishers, 'new_mentions': matches}
    )
    return publishers, matches


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brand')
    parser.add_argument('--db', default='discovery.sqlite3')
    parser.add_argument('--feed', type=Path, help='Локальный RSS вместо запроса Google News')
    args = parser.parse_args()
    sys.stdout.reconfigure(errors='replace')
    try:
        with closing(sqlite3.connect(args.db)) as db:
            new, added = discover(db, args.brand, args.feed.read_bytes() if args.feed else None)
            print(f'discovery.completed new_sources={new} new_mentions={added}')
            for _, domain, title, url in history(db, args.brand, 'news'):
                print(f'{domain} | {title}\n{url}')
    except (OSError, HTTPException, ValueError, ET.ParseError, sqlite3.Error) as error:
        parser.exit(1, f'Ошибка поиска — {error}\n')


if __name__ == '__main__':
    _main()
