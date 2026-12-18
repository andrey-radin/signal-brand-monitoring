# <anchor7 module="rutube" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="rutube.search"
#          summary="Collect public Rutube videos and comments by brand without login.">
#   <invariant id="INV-DISC-056" requirement="REQ-DISC-052" checks="EXP-DISC-052"
#              accepts="discover_rutube" proof="log" logs="rutube.completed">EXP-DISC-052 Public Rutube videos and comments matching a brand are stored once with author, dates, views, likes, native id and public-web provenance, replay adds zero, exclusions skip text, pagination is bounded, hidden videos are ignored and blocked responses fail explicitly</invariant>
# </anchor7>
"""Публичный поиск видео и комментариев Rutube через веб-страницы и их JSON API."""

import json
import logging
import re
import sqlite3
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from src.discovery import _matches, _query, _schema
from src.records import save_record

SEARCH = 'https://rutube.ru/api/search/video/'
COMMENTS = 'https://rutube.ru/api/v3/comments/video/'
VIDEO_PAGE = 'https://rutube.ru/video/{video}/'
VIDEO_ID = re.compile(r'^[a-zA-Z0-9_-]+$')
_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                  'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36',
    'Accept': 'application/json',
}


def _get_json(url: str) -> dict:
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc != 'rutube.ru' or not parsed.path.startswith('/api/'):
        raise ValueError('Недопустимый адрес Rutube API')
    try:
        request = Request(url, headers=_HEADERS)
        with urlopen(request, timeout=20) as response:
            raw = response.read(4_000_000)
    except HTTPError as exc:
        if exc.code == 404:
            # Пустая выдача поиска/комментариев: не ошибка доступа.
            return {'results': [], 'next': None}
        blocked = ' — Rutube ограничил доступ' if exc.code in (403, 429) else ''
        raise ValueError(f'Rutube HTTP {exc.code}{blocked}') from None
    except OSError as exc:
        raise ValueError(f'Rutube недоступен — {exc}') from None
    if b'captcha' in raw[:4000].lower():
        raise ValueError('Rutube запросил капчу')
    try:
        payload = json.loads(raw.decode('utf-8', 'replace'))
    except ValueError as exc:
        raise ValueError('Неверный ответ Rutube') from exc
    if not isinstance(payload, dict):
        raise ValueError('Неверный ответ Rutube')
    return payload


def _next(value: object, prefix: str) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlsplit(value)
    if parsed.scheme != 'https' or parsed.netloc != 'rutube.ru' or not parsed.path.startswith(prefix):
        return None
    return value


def _search_videos(queries: list[str], pages: int) -> list[dict]:
    videos: list[dict] = []
    url = f'{SEARCH}?query={quote(queries[0], safe="")}&limit=20&page=1&client=wdp'
    for page in range(pages):
        payload = _get_json(url)
        results = payload.get('results')
        if not isinstance(results, list):
            raise ValueError('Неверный ответ поиска Rutube')
        videos.extend(item for item in results if isinstance(item, dict))
        if page + 1 >= pages:
            break
        next_url = _next(payload.get('next'), '/api/search/video')
        if not next_url:
            break
        url = next_url
    return videos


def _video_comments(video_id: str, pages: int) -> list[dict]:
    if pages <= 0:
        return []
    comments: list[dict] = []
    url = f'{COMMENTS}{quote(video_id, safe="")}/?client=wdp&limit=20&sort_by=date_added_desc'
    for page in range(pages):
        payload = _get_json(url)
        results = payload.get('results')
        if not isinstance(results, list):
            raise ValueError('Неверный ответ комментариев Rutube')
        comments.extend(item for item in results if isinstance(item, dict))
        if page + 1 >= pages:
            break
        next_url = _next(payload.get('next'), '/api/v3/comments/video')
        if not next_url:
            break
        url = next_url
    return comments


def _fixture_comments(fixture: dict, video_id: str) -> list[dict]:
    source = fixture.get('comments')
    if not isinstance(source, dict):
        return []
    rows = source.get(video_id)
    if isinstance(rows, dict):
        rows = rows.get('results', [])
    if not isinstance(rows, list):
        return []
    return [item for item in rows if isinstance(item, dict)]


def _store(db: sqlite3.Connection, key: str, url: str, domain: str, source_name: str,
           *, title: str, published: str | None, kind: str, native_id: str,
           author: str, author_url: str, body: str, metrics: dict,
           provenance: dict, parent_id: str = '') -> tuple[bool, bool]:
    if db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?', (key, url)).fetchone():
        return False, False
    source_added = db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                              (domain, source_name)).rowcount
    save_record(
        db, key, url, domain, title=title, published=published, kind=kind,
        native_id=native_id, author=author, author_url=author_url, body=body,
        metrics=metrics, source_method='public_web', provenance=provenance,
        parent_id=parent_id,
    )
    return bool(source_added), True


def discover_rutube(db: sqlite3.Connection, brand: str, fixture: dict | None = None,
                    *, queries: list[str] | None = None, pages: int = 1,
                    comment_pages: int = 1, topic: str | None = None,
                    exclusions: tuple[str, ...] = ()) -> tuple[int, int]:
    """Сохранить совпавшие видео и комментарии Rutube; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    pages = max(1, min(int(pages), 5))
    comment_pages = max(0, min(int(comment_pages), 5))
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict):
            raise ValueError('Ожидался объект JSON для Rutube')
        if isinstance(fixture.get('videos'), list):
            videos = [item for item in fixture['videos'] if isinstance(item, dict)]
        elif isinstance(fixture.get('results'), list):
            videos = [item for item in fixture['results'] if isinstance(item, dict)]
        elif isinstance(fixture.get('search'), dict) and isinstance(fixture['search'].get('results'), list):
            videos = [item for item in fixture['search']['results'] if isinstance(item, dict)]
        else:
            raise ValueError('В фикстуре Rutube нет списка видео')
    else:
        videos = _search_videos(queries or [brand], pages)

    sources = mentions = new_videos = new_comments = scanned = 0
    for video in videos:
        video_id = str(video.get('id') or '').strip()
        if not VIDEO_ID.fullmatch(video_id):
            continue
        if video.get('is_hidden') or video.get('is_deleted') or video.get('is_live'):
            continue
        author = video.get('author') if isinstance(video.get('author'), dict) else {}
        author_name = ' '.join(str(author.get('name') or 'Rutube').split()) or 'Rutube'
        author_id = str(author.get('id') or video_id).strip()
        author_url = str(author.get('site_url') or '').strip()
        domain = f'rutube:{author_id}'
        title = ' '.join(str(video.get('title') or '').split())
        description = str(video.get('description') or '').strip()
        video_url = VIDEO_PAGE.format(video=video_id)
        published = video.get('publication_ts') or video.get('created_ts')
        scanned += 1
        if any(_matches(pattern, f'{title}\n{description}', exclusions) for pattern in patterns):
            metrics = {'views': video.get('hits'), 'duration': video.get('duration')}
            added_source, added_mention = _store(
                db, key, video_url, domain, author_name, title=title, published=published,
                kind='video', native_id=video_id, author=author_name, author_url=author_url,
                body=description, metrics=metrics,
                provenance={'platform': 'rutube', 'access': 'public_web'},
            )
            sources += int(added_source)
            mentions += int(added_mention)
            new_videos += int(added_mention)
        if comment_pages <= 0:
            continue
        rows = (_fixture_comments(fixture, video_id) if fixture is not None
                else _video_comments(video_id, comment_pages))
        for comment in rows:
            comment_id = str(comment.get('id') or '').strip()
            text = ' '.join(str(comment.get('text') or '').split())
            if not comment_id or not text:
                continue
            scanned += 1
            if not any(_matches(pattern, text, exclusions) for pattern in patterns):
                continue
            user = comment.get('user') if isinstance(comment.get('user'), dict) else {}
            user_name = ' '.join(str(user.get('name') or 'Пользователь Rutube').split()) or 'Пользователь Rutube'
            user_url = str(user.get('site_url') or '').strip()
            comment_url = f'{VIDEO_PAGE.format(video=video_id)}?comment_id={comment_id}'
            added_source, added_mention = _store(
                db, key, comment_url, domain, author_name, title=text,
                published=comment.get('created_ts') or video.get('created_ts'),
                kind='comment', native_id=comment_id, author=user_name, author_url=user_url,
                body=text, metrics={'likes': comment.get('likes_number'),
                                    'dislikes': comment.get('dislikes_number'),
                                    'replies': comment.get('replies_number')},
                provenance={'platform': 'rutube', 'access': 'public_web',
                            'video_id': video_id},
                parent_id=str(comment.get('parent_id') or ''),
            )
            sources += int(added_source)
            mentions += int(added_mention)
            new_comments += int(added_mention)
    logging.getLogger('rutube').info('rutube.completed', extra={
        'scanned': scanned, 'new_sources': sources, 'new_videos': new_videos,
        'new_comments': new_comments, 'new_mentions': mentions, 'failed': False,
    })
    return sources, mentions
