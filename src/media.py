# <anchor7 module="media" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="news.search"
#          summary="Scan a separate Dzen archive file for matching headlines.">
#   <invariant id="INV-DISC-014" requirement="REQ-DISC-014" checks="EXP-DISC-014"
#              accepts="search_media" proof="log" logs="media.completed">EXP-DISC-014 A separate Dzen archive scan retains a dated story, skips exclusions and foreign URLs, adds nothing on replay and reports a truncated archive</invariant>
# </anchor7>
"""Поиск заголовков СМИ и отдельная проверка архива Дзена."""

import argparse
import gzip
import io
import logging
import re
import sqlite3
import sys
import zlib
from contextlib import closing
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from src.discovery import (_NEWS, _matches, _normalize,
                           _publisher_bytes, _query, _schema, _sitemap_date, _store_news)

ARCHIVE = 'https://dzen.ru/sitemaps/news-archive/'


def _archive_xml(url: str, limit: int) -> ET.Element:
    compressed = _publisher_bytes('dzen.ru', url, 8_000_001)
    if len(compressed) > 8_000_000:
        raise ValueError('Слишком большой файл архива')
    with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode='rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit or b'<!DOCTYPE' in data or b'\x00' in data:
        raise ValueError('Недопустимый XML архива')
    return ET.fromstring(data)


def _archive_rows(part: int, *, cycle: bool = False):
    index = _archive_xml(ARCHIVE + 'sitemap.xml.gz', 1_000_000)
    urls = [node.text for node in index.findall('{*}sitemap/{*}loc')
            if re.fullmatch(re.escape(ARCHIVE) + r'news-archive-sitemap-[a-z0-9]+\.xml\.gz', node.text or '')]
    if cycle and urls:
        part = (part - 1) % len(urls) + 1
    if not 1 <= part <= len(urls):
        raise ValueError(f'Выберите номер файла от 1 до {len(urls)}')
    root = _archive_xml(urls[part - 1], 40_000_000)
    if not root.findall('{*}url'):
        raise ValueError('Нет записей в карте Дзена')
    for node in root.iterfind('{*}url'):
        date = _sitemap_date(node.findtext(f'{_NEWS}news/{_NEWS}publication_date', ''))
        if date:
            yield node.findtext('{*}loc', ''), node.findtext(f'{_NEWS}news/{_NEWS}title', ''), date


def search_media(db: sqlite3.Connection, brand: str, terms: list[str], exclusions: tuple[str, ...],
                 *, archive_part: int) -> tuple[int, str | None]:
    _schema(db)
    key, _ = _query(brand)
    patterns = [_query(term)[1] for term in terms]
    added = scanned = 0
    failure = None
    try:
        rows = _archive_rows(archive_part)
        with db:
            for url, title, date in rows:
                scanned += 1
                title = ' '.join(title.split())
                if not any(_matches(pattern, title, exclusions) for pattern in patterns):
                    continue
                try:
                    link = urlsplit(url.strip())
                except ValueError:
                    continue
                if link.scheme != 'https' or link.netloc != 'dzen.ru':
                    continue
                if not re.fullmatch(r'/news/story/[\w-]+/?', link.path):
                    continue
                url = 'https://dzen.ru' + link.path.rstrip('/')
                db.execute("INSERT OR IGNORE INTO sources(domain,name) VALUES('dzen.ru','Дзен Новости')")
                added += _store_news(db, key, url, 'dzen.ru', title, date)
    except HTTPError as exc:
        failure = f'Dzen HTTP {exc.code}'
    except (OSError, HTTPException, ET.ParseError, LookupError, ValueError, EOFError, zlib.error) as exc:
        failure = f'Dzen — {type(exc).__name__} {exc}'
    if failure:
        added = 0
    logging.getLogger('media').info('media.completed', extra={
        'provider': 'Dzen', 'scanned': scanned, 'new_mentions': added, 'failed': bool(failure),
    })
    return added, failure


def _main() -> None:
    sys.stdout.reconfigure(errors='replace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brand')
    parser.add_argument('--part', type=int, default=1)
    parser.add_argument('--alias', action='append', default=[])
    parser.add_argument('--exclude', action='append', default=[])
    args = parser.parse_args()
    if not args.brand.strip() or any(not term.strip() for term in [*args.alias, *args.exclude]):
        parser.error('Укажите непустые слова для поиска и исключений')
    with closing(sqlite3.connect('dzen-archive.sqlite3')) as db:
        _schema(db)
        baseline = db.execute('SELECT coalesce(max(rowid),0) FROM mentions').fetchone()[0]
        added, error = search_media(db, args.brand, [args.brand, *args.alias],
                                    tuple(_normalize(word) for word in args.exclude), archive_part=args.part)
        if error:
            parser.error(error)
        print(f'Dzen archive part={args.part} new_mentions={added}')
        for row in db.execute('SELECT published,title,url FROM mentions WHERE brand=? AND rowid>? ORDER BY rowid',
                              (_normalize(args.brand), baseline)):
            print(*row, sep=' | ')


if __name__ == '__main__':
    _main()
