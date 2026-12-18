# <anchor7 module="social" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="social.public"
#          summary="Read public social posts, video titles and rotating Dzen archive files.">
#   <invariant id="INV-DISC-020" requirement="REQ-DISC-020" checks="EXP-DISC-020"
#              accepts="collect_public, public_mode" proof="log" logs="public.completed">EXP-DISC-020 Public VK, Telegram, YouTube and Dzen each save a linked alias match once. Exclusions and foreign posts are ignored, replay adds zero and unreadable pages report failure</invariant>
# </anchor7>
"""Сбор доступных без авторизации публикаций и заголовков."""
import json
import logging
import os
import re
import sqlite3
import zlib
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import urlencode
from xml.etree.ElementTree import ParseError

from src.discovery import _matches, _publisher_bytes, _publisher_request, _query, _sitemap_date
from src.media import _archive_rows


def public_mode(platform: str) -> bool:
    keys = {'vk': 'VK_ACCESS_TOKEN', 'telegram': 'TELEGRAM_API_ID', 'youtube': 'YOUTUBE_API_KEY'}
    return platform == 'dzen' or (platform in keys and not os.getenv(keys[platform], '').strip())


class _Posts(HTMLParser):
    def __init__(self, platform: str, source: str):
        super().__init__()
        self.platform = platform
        self.source = source
        self.rows = []
        self.title = source
        self.url = ''
        self.depth = 0
        self.text = []
        self.reading_name = False

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        classes = (fields.get('class') or '').split()
        if self.platform == 'vk':
            if 'wcommunity_name_link' in classes:
                self.reading_name = True
            if 'wcommunity_post_date' in classes:
                path = fields.get('href') or ''
                self.url = 'https://vk.com' + path if re.fullmatch(fr'/wall-{self.source}_\d+', path) else ''
            body = 'wall_post_text' in classes
        else:
            if 'data-post' in fields:
                path = fields['data-post'] or ''
                self.url = 'https://t.me/' + path if re.fullmatch(fr'{self.source}/\d+', path, re.I) else ''
            if tag == 'time' and self.rows and self.rows[-1][2] == self.url:
                self.rows[-1][4] = _sitemap_date(fields.get('datetime') or '')
            body = 'tgme_widget_message_text' in classes
        if tag == 'div' and (self.depth or (body and self.url)):
            self.depth += 1
        if self.depth and tag == 'br':
            self.text.append(' ')

    def handle_data(self, data):
        if self.reading_name:
            self.title = data.strip() or self.source
        if self.depth:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == 'a':
            self.reading_name = False
        if tag == 'div' and self.depth:
            self.depth -= 1
            if not self.depth:
                self.rows.append([self.source, self.title, self.url, ''.join(self.text), None])
                self.text.clear()


def _posts(platform: str, source: str):
    if platform == 'vk':
        url = f'https://vk.com/widget_community.php?gid={source}&mode=2&width=400'
        data = _publisher_bytes('vk.com', url, 3_000_000)
    else:
        data = _publisher_bytes('t.me', 'https://t.me/s/' + source, 3_000_000)
    parser = _Posts(platform, source)
    parser.feed(data.decode('cp1251' if b'windows-1251' in data[:2000].lower() else 'utf8', errors='replace'))
    parser.close()
    return parser.rows


def _videos(query: str):
    url = 'https://www.youtube.com/results?' + urlencode({'search_query': query})
    page = _publisher_bytes('www.youtube.com', url, 5_000_000).decode('utf8', errors='replace')
    rows = []
    decoder = json.JSONDecoder()
    for marker in re.finditer(r'"videoRenderer":\s*', page):
        try:
            item, _ = decoder.raw_decode(page, marker.end())
            video = item['videoId']
            owner = item['ownerText']['runs'][0]
            channel = owner['navigationEndpoint']['browseEndpoint']['browseId']
            title = ''.join(part['text'] for part in item['title']['runs'])
            if re.fullmatch(r'[\w-]{11}', video) and re.fullmatch(r'UC[\w-]{22}', channel):
                rows.append((channel, owner['text'], 'https://www.youtube.com/watch?v=' + video, title, None))
        except (ValueError, KeyError, IndexError, TypeError):
            continue
    if not rows and '"backgroundPromoRenderer"' not in page:
        raise ValueError('Нет доступной выдачи YouTube')
    return rows


RESERVED = {'share', 'joinchat', 'addstickers', 'proxy', 'socks', 'iv'}


def _site_links(queries: list[str], platform: str) -> list[str]:
    """Read the brand's own site for links to its VK or Telegram accounts."""
    pattern = (r'https?://(?:m\.)?vk\.com/([\w.-]+)' if platform == 'vk'
               else r'https?://t\.me/([\w.-]+)')
    found = []
    for domain in [q for q in queries if re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,}', q)][:2]:
        try:
            page = _publisher_bytes(domain, f'https://{domain}/', 5_000_000).decode('utf8', 'replace')
        except (OSError, HTTPException, ValueError):
            continue
        for handle in re.findall(pattern, page, re.I):
            handle = handle.rstrip('.').lower()
            if handle not in RESERVED and handle not in found:
                found.append(handle)
    return found


def _sources(db: sqlite3.Connection, key: str, platform: str, queries: list[str]) -> list[str]:
    """Prefer accounts linked from the brand site, then saved, guessed and control sources."""
    db.execute('''CREATE TABLE IF NOT EXISTS social_sources (
        brand TEXT, platform TEXT, source TEXT, PRIMARY KEY(brand, platform, source))''')
    found = _site_links(queries, platform)
    with db:
        for handle in found:
            db.execute('INSERT OR IGNORE INTO social_sources VALUES(?,?,?)', (key, platform, handle))
    stored = [row[0] for row in db.execute(
        'SELECT source FROM social_sources WHERE brand=? AND platform=? ORDER BY rowid', (key, platform))]
    handles = [q.lower() for q in queries if re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]{2,31}', q)]
    seeds = ['retail_ru', 'vcnews'] if platform == 'telegram' else ['61344912', '15111376']
    candidates = [*found, *stored, *handles[:2], *seeds]
    if platform == 'telegram':
        return list(dict.fromkeys(candidates))[:4]
    groups = []
    for handle in dict.fromkeys(candidates):
        if len(groups) >= 4:
            break
        if handle.isdigit():
            groups.append(handle)
            continue
        try:
            redirect = _publisher_request('vk.com', 'https://vk.com/' + handle, 1024)
        except (OSError, HTTPException, ValueError):
            continue
        if isinstance(redirect, str) and (match := re.fullmatch(r'https://m\.vk\.com/(?:public|club)(\d+)', redirect)):
            groups.append(match[1])
    return groups


def collect_public(db: sqlite3.Connection, key: str, platform: str, queries: list[str], exclusions: tuple[str, ...]):
    patterns = [_query(term)[1] for term in queries]
    rows = []
    errors = []
    part = 0
    try:
        if platform == 'dzen':
            db.execute('CREATE TABLE IF NOT EXISTS archive_cursor(brand TEXT PRIMARY KEY, part INTEGER)')
            cursor = db.execute('SELECT part FROM archive_cursor WHERE brand=?', (key,)).fetchone()
            part = cursor[0] if cursor else 1
            rows = [('archive', 'Дзен Новости', url, title, date)
                    for url, title, date in _archive_rows(part, cycle=True)
                    if re.fullmatch(r'https://dzen\.ru/news/story/[\w-]+', url)]
            if not rows:
                raise ValueError('Нет доступных сюжетов Дзена')
        else:
            sources = queries if platform == 'youtube' else _sources(db, key, platform, queries)
            for source in sources:
                try:
                    rows.extend(_videos(source) if platform == 'youtube' else _posts(platform, source))
                except (OSError, HTTPException, ValueError) as exc:
                    errors.append(f'{source} — {exc}')
            if not rows and not errors and platform != 'youtube':
                errors.append('Нет открытых записей')
    except (OSError, HTTPException, ParseError, ValueError, EOFError, zlib.error, LookupError) as exc:
        errors.append(str(exc) or type(exc).__name__)
    added = 0
    with db:
        for source, name, url, text, date in rows:
            title = ' '.join(text.split())
            if not any(_matches(pattern, title, exclusions) for pattern in patterns):
                continue
            domain = f'{platform}:{source}'
            db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)', (domain, name))
            added += db.execute('INSERT OR IGNORE INTO mentions(brand,url,domain,title,published) VALUES(?,?,?,?,?)',
                                (key, url, domain, title, date)).rowcount
        if part and not errors:
            db.execute('INSERT OR REPLACE INTO archive_cursor VALUES(?,?)', (key, part + 1))
    logging.getLogger('social').info('public.completed', extra={
        'platform': platform, 'scanned': len(rows), 'new_mentions': added, 'failed': bool(errors),
    })
    return ' · '.join(errors)
