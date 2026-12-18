# <anchor7 module="youtube" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="youtube.search"
#          summary="Discover channels and match public video metadata and comments by brand.">
#   <invariant id="INV-DISC-002" requirement="REQ-DISC-002" checks="EXP-DISC-002"
#              accepts="discover_youtube" proof="log" logs="youtube.completed">EXP-DISC-002 Discover YouTube channels and distinct video and comment matches, report quota errors</invariant>
# </anchor7>
"""Поиск роликов и комментариев по бренду через YouTube Data API v3."""

import argparse
import json
import logging
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from html import unescape
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src.discovery import _matches, _query, _schema, history


@dataclass
class _Stats:
    channels: int = 0
    videos: int = 0
    comments: int = 0
    disabled: int = 0
    truncated: int = 0


def _request(method: str, params: dict, responses: dict | None) -> dict:
    if responses is not None:
        route = '/'.join(filter(None, (method, params.get('videoId'), params.get('pageToken'))))
        return responses[route]
    token = os.getenv('YOUTUBE_API_KEY', '').strip()
    if not token:
        raise ValueError('Задайте YOUTUBE_API_KEY для запросов к YouTube')
    url = f'https://www.googleapis.com/youtube/v3/{method}?{urlencode(params)}'
    request = Request(url, headers={'X-Goog-Api-Key': token})
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        with error:
            try:
                payload = json.load(error)
            except ValueError:
                raise ValueError(f'YouTube HTTP {error.code}') from None
            if 'error' not in payload:
                raise ValueError(f'YouTube HTTP {error.code}')
            return payload


def _items(method, params, pages, responses, stats):
    for _ in range(pages):
        page = _request(method, params, responses)
        if 'error' in page:
            error = page['error']
            reason = (error.get('errors') or [{}])[0].get('reason', error.get('status', 'unknown'))
            if method == 'commentThreads' and reason == 'commentsDisabled':
                stats.disabled += 1
                return
            raise ValueError(f'YouTube {method} — {reason}')
        if not isinstance(page.get('items'), list):
            raise ValueError(f'Неверный ответ YouTube {method}')
        yield from page['items']
        if not page.get('nextPageToken'):
            return
        params['pageToken'] = page['nextPageToken']
    stats.truncated += 1


def discover_youtube(db: sqlite3.Connection, brand: str, responses: dict | None = None,
                     *, search_pages: int = 1, comment_pages: int = 2, topic: str | None = None,
                     exclusions: tuple[str, ...] = (), source_id: str | None = None) -> _Stats:
    """Сохранять результаты до запроса следующей страницы, включая частичные прогоны."""
    key, pattern = _query(brand, topic)
    if search_pages < 1 or comment_pages < 0:
        raise ValueError('Нужна хотя бы одна страница поиска и неотрицательный лимит комментариев')
    stats = _Stats()
    _schema(db)
    search = dict(part='snippet', type='video', q=brand.strip(), maxResults=10,
                  order='date', relevanceLanguage='ru')
    if source_id:
        search['channelId'] = source_id.split(':', 1)[1]
    seen = set()
    for video in _items('search', search, search_pages, responses, stats):
        video_id = video['id']['videoId']
        if video_id in seen:
            continue
        seen.add(video_id)
        info = video['snippet']
        channel = 'youtube:' + info['channelId']
        if source_id and channel != source_id:
            continue
        url = 'https://www.youtube.com/watch?v=' + video_id
        title = unescape(info['title'])
        description = unescape(info.get('description', ''))
        with db:
            stats.channels += db.execute(
                'INSERT OR IGNORE INTO sources(domain, name) VALUES (?, ?)',
                (channel, info['channelTitle']),
            ).rowcount
            db.execute('INSERT OR IGNORE INTO candidates(brand,domain) VALUES(?,?)', (key, channel))
            title_match = _matches(pattern, title, ())
            if _matches(pattern, f'{title}\n—\n{description}', exclusions):
                text = title if title_match else f'{title} — {description}'
                stats.videos += db.execute(
                    'INSERT OR IGNORE INTO mentions(brand,url,domain,title,published) VALUES(?,?,?,?,?)',
                    (key, url, channel, text, info.get('publishedAt')),
                ).rowcount
        if not comment_pages:
            continue
        params = dict(part='snippet', videoId=video_id, maxResults=100, textFormat='plainText', order='time')
        for thread in _items('commentThreads', params, comment_pages, responses, stats):
            comment = thread['snippet']['topLevelComment']
            body = comment['snippet']
            text = body['textDisplay']
            if _matches(pattern, text, exclusions):
                with db:
                    stats.comments += db.execute(
                        'INSERT OR IGNORE INTO mentions(brand,url,domain,title,published) VALUES(?,?,?,?,?)',
                        (key, url + '&lc=' + comment['id'], channel, text, body.get('publishedAt')),
                    ).rowcount
    logging.getLogger('youtube').info('youtube.completed', extra={
        'new_sources': stats.channels, 'new_mentions': stats.videos + stats.comments, **vars(stats),
    })
    return stats


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brand')
    parser.add_argument('--db', default='discovery.sqlite3')
    parser.add_argument('--fixture', type=Path, help='Записанные ответы API для запуска без сети')
    parser.add_argument('--search-pages', type=int, default=1)
    parser.add_argument('--comment-pages', type=int, default=2)
    args = parser.parse_args()
    try:
        fixture = json.loads(args.fixture.read_text(encoding='utf-8')) if args.fixture else None
        with closing(sqlite3.connect(args.db)) as db:
            stats = discover_youtube(db, args.brand, fixture, search_pages=args.search_pages,
                                     comment_pages=args.comment_pages)
            print('youtube.completed', *(f'{k}={v}' for k, v in vars(stats).items()))
            for name, domain, text, url in history(db, args.brand, 'youtube'):
                print(f"{name} | {text or 'Кандидат'}\n{url or 'https://www.youtube.com/channel/' + domain[8:]}")
    except (KeyError, OSError, HTTPException, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'Поиск YouTube не завершён — {error}\n')


if __name__ == '__main__':
    _main()
