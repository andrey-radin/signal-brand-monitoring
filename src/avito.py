# <anchor7 module="avito" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="avito.search"
#          summary="Read public Avito listings for a brand without bypassing protection.">
#   <invariant id="INV-DISC-037" requirement="REQ-DISC-037" checks="EXP-DISC-037"
#              accepts="discover_avito" proof="log" logs="avito.completed">EXP-DISC-037 An Avito listing fixture saves each matching public listing once with its URL and date, excluded terms are skipped, replay adds zero, a block or captcha fails explicitly and no live request is made without explicit opt-in</invariant>
# </anchor7>
"""Публичные объявления Avito по названию бренда."""

import logging
import os
import re
import sqlite3
from html import unescape
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src.discovery import _matches, _query, _schema

LIVE = 'https://www.avito.ru/all'
OFF = 'Живой запрос Avito выключен. Передайте HTML или включите AVITO_LIVE=1'
BLOCKED = re.compile(r'captcha|подтвердите, что вы не робот|доступ ограничен|access denied', re.I)
TAG = re.compile(r'<[^>]+>')
ITEM_ID = re.compile(r'(?:^|[_/])(\d{6,})(?:[/?#]|$)')
SELLER = re.compile(r'/(?:brands|user|shop|seller)/([A-Za-z0-9_-]+)')


def _log(scanned: int, added: int, failed: bool) -> None:
    logging.getLogger('avito').info('avito.completed', extra={
        'scanned': scanned, 'new_mentions': added, 'failed': failed})


def _text(markup: str) -> str:
    return ' '.join(unescape(TAG.sub(' ', markup)).split())


def _attr(tag: str, name: str) -> str:
    match = re.search(fr'\b{name}="([^"]*)"', tag)
    return unescape(match.group(1)).strip() if match else ''


def _absolute(href: str) -> str:
    href = unescape(href).strip()
    if href.startswith('/'):
        href = 'https://www.avito.ru' + href
    return href.split('#', 1)[0]


def _listing_url(url: str) -> bool:
    return url.startswith('https://www.avito.ru/') and bool(ITEM_ID.search(url))


def _date(block: str) -> str | None:
    for pattern in (r'data-marker="item-date"[^>]*>(.*?)</',
                    r'<time[^>]*datetime="([^"]+)"'):
        match = re.search(pattern, block, re.S)
        if match:
            value = _text(match.group(1))
            if value:
                return value
    return None


def _seller(block: str, item_id: str) -> str:
    link = re.search(r'<a[^>]*data-marker="seller-info/link"[^>]*>', block)
    if link:
        match = SELLER.search(_attr(link.group(0), 'href'))
        if match:
            return match.group(1)
    return item_id


def _listing(block: str) -> tuple[str, str]:
    anchor = re.search(r'<a([^>]*data-marker="item-title"[^>]*)>(.*?)</a>', block, re.S)
    if anchor:
        tag = '<a' + anchor.group(1) + '>'
        return _absolute(_attr(tag, 'href')), _text(anchor.group(2)) or _attr(tag, 'title')
    for match in re.finditer(r'<a([^>]*)>(.*?)</a>', block, re.S):
        url = _absolute(_attr('<a' + match.group(1) + '>', 'href'))
        if _listing_url(url):
            return url, _text(match.group(2))
    return '', ''


def _cards(page: str) -> list[dict]:
    cards: list[dict] = []
    seen: set[str] = set()
    marks = [match.start() for match in re.finditer(r'data-marker="item"', page)]
    if not marks:
        for match in re.finditer(r'<a([^>]*)>(.*?)</a>', page, re.S):
            url = _absolute(_attr('<a' + match.group(1) + '>', 'href'))
            if not _listing_url(url) or url in seen:
                continue
            seen.add(url)
            cards.append({'url': url, 'title': _text(match.group(2)), 'date': None,
                          'seller': ITEM_ID.search(url).group(1)})
        return cards
    blocks = [page[start:marks[index + 1] if index + 1 < len(marks) else len(page)]
              for index, start in enumerate(marks)]
    for block in blocks:
        url, title = _listing(block)
        if not url or url in seen:
            continue
        seen.add(url)
        cards.append({'url': url, 'title': title, 'date': _date(block),
                      'seller': _seller(block, ITEM_ID.search(url).group(1))})
    return cards


def _live(brand: str, pages: int) -> str:
    chunks = []
    for page in range(1, max(1, min(pages, 3)) + 1):
        url = f'{LIVE}?' + urlencode({'q': brand.strip()})
        if page > 1:
            url += '&' + urlencode({'p': page})
        request = Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; BrandDiscovery/1.0)'})
        try:
            with urlopen(request, timeout=20) as response:
                body = response.read(4_000_000).decode('utf-8', 'replace')
        except HTTPError as exc:
            if exc.code in (403, 429):
                raise ValueError(
                    f'Avito ограничил доступ (HTTP {exc.code}). Передайте сохранённый HTML') from None
            raise ValueError(f'Avito недоступен (HTTP {exc.code}). Передайте сохранённый HTML') from None
        except OSError as exc:
            raise ValueError(f'Avito недоступен — {exc}') from None
        if BLOCKED.search(body):
            raise ValueError('Avito показал капчу или страницу блокировки. Передайте сохранённый HTML')
        chunks.append(body)
    return '\n'.join(chunks)


def discover_avito(db: sqlite3.Connection, brand: str, html: str | None = None,
                   *, live: bool = False, pages: int = 1, topic: str | None = None,
                   exclusions: tuple[str, ...] = ()) -> tuple[int, int]:
    """Разобрать публичные объявления Avito и сохранить совпадения бренда."""
    key, pattern = _query(brand, topic)
    if html is None:
        if not live or os.getenv('AVITO_LIVE') != '1':
            _log(0, 0, True)
            raise ValueError(OFF)
        try:
            html = _live(brand, pages)
        except ValueError:
            _log(0, 0, True)
            raise
    if BLOCKED.search(html):
        _log(0, 0, True)
        raise ValueError('Avito показал капчу или страницу блокировки. Передайте сохранённый HTML')
    _schema(db)
    sources = mentions = scanned = 0
    with db:
        for card in _cards(html):
            scanned += 1
            if not _matches(pattern, card['title'], exclusions):
                continue
            domain = f"avito:{card['seller']}"
            sources += db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                                  (domain, 'Avito')).rowcount
            mentions += db.execute(
                'INSERT OR IGNORE INTO mentions(brand,url,domain,title,published) VALUES(?,?,?,?,?)',
                (key, card['url'], domain, card['title'], card['date'])).rowcount
    _log(scanned, mentions, False)
    return sources, mentions
