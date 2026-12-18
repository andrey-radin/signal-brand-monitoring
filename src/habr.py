# <anchor7 module="habr" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="habr.search"
#          summary="Collect public Habr search results from the RSS feed.">
#   <invariant id="INV-DISC-061" requirement="REQ-DISC-057" checks="EXP-DISC-057"
#              accepts="discover_habr" proof="log" logs="habr.completed">EXP-DISC-057 Habr RSS search saves matching articles once with title, author, date, native id, canonical URL, excerpt and provenance, skips excluded and foreign entries, bounds the feed, reports blocked, invalid or empty feeds explicitly, supports an offline XML fixture and uses no login</invariant>
# </anchor7>
"""Публичный поиск Хабра через RSS-ленту результатов без входа."""

import logging
import re
import sqlite3
from email.utils import parsedate_to_datetime
from html import unescape
from http.client import HTTPException
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

from src.discovery import _matches, _query, _schema
from src.records import save_record

SEARCH = 'https://habr.com/ru/rss/search/?q='
_URL = re.compile(r'^https://habr\.com/ru/(?:articles|post|sandbox)/\d+/?$')
_NS = {'dc': 'http://purl.org/dc/elements/1.1/'}


def _text(element) -> str:
    return ' '.join((element.text or '').split()) if element is not None else ''


def _clean(value: str) -> str:
    text = unescape(re.sub(r'<[^>]+>', ' ', str(value or '')))
    return ' '.join(text.split())[:4000]


def _canonical_url(value: object) -> str:
    text = str(value or '').strip()
    if not text:
        return ''
    try:
        parsed = urlsplit(text)
    except ValueError:
        return ''
    if parsed.scheme != 'https' or parsed.netloc != 'habr.com':
        return ''
    canonical = f'https://habr.com{parsed.path.rstrip("/")}/'
    return canonical if _URL.fullmatch(canonical) else ''


def _native_id(url: str) -> str:
    match = re.search(r'/(\d+)/?$', url)
    return match.group(1) if match else url


def _published(value: str) -> str | None:
    try:
        stamp = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return stamp.isoformat() if stamp else None


def _parse_feed(raw: bytes) -> list[dict]:
    """Разобрать RSS поиска Хабра в список статей."""
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as exc:
        raise ValueError(f'Хабр вернул не RSS — {exc}') from None
    channel = root.find('channel')
    if channel is None:
        raise ValueError('Хабр вернул не RSS')
    items = []
    for item in channel.findall('item'):
        url = _canonical_url(_text(item.find('link')))
        title = _text(item.find('title'))
        if not url or not title:
            continue
        items.append({
            'url': url,
            'title': title[:400],
            'author': _text(item.find('dc:creator', _NS)) or 'Хабр',
            'published': _published(_text(item.find('pubDate'))),
            'body': _clean(_text(item.find('description'))),
            'native_id': _native_id(url),
        })
    return items


def discover_habr(db: sqlite3.Connection, brand: str, feed: bytes | None = None,
                  *, queries: list[str] | None = None, exclusions: tuple[str, ...] = (),
                  topic: str | None = None) -> tuple[int, int]:
    """Сохранить совпавшие статьи Хабра; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    _schema(db)
    query = (queries or [brand])[0]
    if feed is None:
        from src.discovery import _publisher_bytes
        url = SEARCH + quote(query, safe='')
        try:
            feed = _publisher_bytes('habr.com', url, 5_000_000)
        except ValueError:
            raise
        except (OSError, HTTPException) as exc:
            raise ValueError(f'Хабр недоступен — {exc}') from None
        provenance = {'platform': 'habr', 'access': 'public_web', 'feed': 'rss-search',
                      'query': query}
        method = 'rss'
    else:
        if not isinstance(feed, bytes):
            raise ValueError('Фикстура Хабра должна быть RSS в байтах')
        provenance = {'platform': 'habr', 'access': 'public_web', 'feed': 'rss-search',
                      'fixture': True}
        method = 'fixture'
    items = _parse_feed(feed)
    if not items:
        raise ValueError('Хабр не вернул статьи в RSS')
    sources = mentions = scanned = 0
    for item in items:
        scanned += 1
        if not any(_matches(pattern, f"{item['title']}\n{item['body']}", exclusions)
                   for pattern in patterns):
            continue
        if db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?',
                      (key, item['url'])).fetchone():
            continue
        domain = 'habr:rss'
        source_added = db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                                  (domain, 'Хабр')).rowcount
        save_record(
            db, key, item['url'], domain, title=item['title'], published=item['published'],
            kind='article', native_id=item['native_id'], author=item['author'],
            body=item['body'], source_method=method, provenance=provenance,
        )
        sources += int(source_added)
        mentions += 1
    logging.getLogger('habr').info('habr.completed', extra={
        'scanned': scanned, 'new_sources': sources, 'new_mentions': mentions, 'failed': False,
    })
    return sources, mentions
