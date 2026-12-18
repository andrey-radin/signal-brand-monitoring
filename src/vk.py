# <anchor7 module="vk" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="vk.search"
#          summary="Discover public VK communities and store brand matches from their walls.">
#   <invariant id="INV-DISC-003" requirement="REQ-DISC-003" checks="EXP-DISC-003"
#              accepts="discover_vk" proof="log" logs="vk.completed">EXP-DISC-003 Separate VK group candidates from matching posts, save a matching comment once with its reply link and deduplicate on replay</invariant>
# </anchor7>
"""Поиск сообществ и публикаций VK по названию бренда."""

import argparse
import json
import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from src.discovery import _matches, _query, _schema, history
from src.vkauth import access_token as vk_id_token


def _search(method: str, brand: str, responses: dict | None, source_id: str | None = None,
            *, owner_id: int | None = None, post_id: int | None = None) -> dict:
    if responses is not None:
        payload = responses[method]
    else:
        token = os.getenv('VK_ACCESS_TOKEN', '').strip() or vk_id_token()
        if not token:
            raise ValueError('Задайте VK_ACCESS_TOKEN для запросов к VK')
        params = dict(q=brand.strip(), count=50, v='5.199', access_token=token)
        if method == 'newsfeed.search':
            params['extended'] = 1
        if method == 'wall.search':
            params.update(owner_id=-int(source_id.split(':')[1]), query=params.pop('q'), extended=1)
        if method == 'wall.getComments':
            params.update(owner_id=owner_id, post_id=post_id, count=100)
        with urlopen(f'https://api.vk.com/method/{method}',
                     data=urlencode(params).encode(), timeout=20) as response:
            payload = json.load(response)
    if 'error' in payload:
        raise ValueError(f"VK {method} — код ошибки {payload['error'].get('error_code')}")
    result = payload.get('response', {})
    if not isinstance(result.get('items'), list):
        raise ValueError(f'Неверный ответ VK {method}')
    return result


def discover_vk(db: sqlite3.Connection, brand: str, responses: dict | None = None,
                *, posts_only: bool = False, topic: str | None = None,
                exclusions: tuple[str, ...] = (), source_id: str | None = None) -> tuple[int, int]:
    """Сохранить публикации и привязать найденные сообщества к запросу."""
    key, pattern = _query(brand, topic)
    feed = (_search('wall.search', brand, responses, source_id) if source_id
            else _search('newsfeed.search', brand, responses))
    _schema(db)

    def save_group(group: dict) -> int:
        domain = f"vk:{group['id']}"
        added = db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                           (domain, group['name'])).rowcount
        db.execute('INSERT OR IGNORE INTO candidates(brand,domain) VALUES(?,?)', (key, domain))
        return added

    channels = mentions = comments = failed_comments = 0
    commented = 0
    groups = {g['id']: g for g in feed.get('groups', []) if g.get('is_closed') == 0}
    with db:
        for post in feed['items']:
            group = groups.get(-post['owner_id'])
            text = post.get('text', '')
            if source_id and source_id != f"vk:{-post['owner_id']}":
                continue
            if not group or not _matches(pattern, text, exclusions):
                continue
            channels += save_group(group)
            url = f"https://vk.com/wall{post['owner_id']}_{post['id']}"
            date = datetime.fromtimestamp(post['date'], timezone.utc).isoformat()
            mentions += db.execute(
                'INSERT OR IGNORE INTO mentions(brand,url,domain,title,published) VALUES(?,?,?,?,?)',
                (key, url, f"vk:{group['id']}", text, date),
            ).rowcount
            if commented >= 5:
                continue
            commented += 1
            try:
                replies = _search('wall.getComments', brand, responses,
                                  owner_id=post['owner_id'], post_id=post['id'])['items']
            except ValueError:
                failed_comments += 1
                continue
            for comment in replies:
                reply_text = comment.get('text', '')
                if not _matches(pattern, reply_text, exclusions):
                    continue
                reply_url = f'{url}?reply={comment["id"]}'
                reply_date = datetime.fromtimestamp(comment['date'], timezone.utc).isoformat()
                added = db.execute(
                    'INSERT OR IGNORE INTO mentions(brand,url,domain,title,published) VALUES(?,?,?,?,?)',
                    (key, reply_url, f"vk:{group['id']}", reply_text, reply_date),
                ).rowcount
                mentions += added
                comments += added
    if not posts_only and not source_id:
        result = _search('groups.search', brand, responses)
        with db:
            for group in result['items']:
                if group.get('is_closed') == 0:
                    channels += save_group(group)
    logging.getLogger('vk').info('vk.completed', extra={
        'new_sources': channels, 'new_mentions': mentions, 'new_comments': comments,
        'failed_comments': failed_comments,
    })
    return channels, mentions


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brand')
    parser.add_argument('--db', default='discovery.sqlite3')
    parser.add_argument('--fixture', type=Path)
    parser.add_argument('--posts-only', action='store_true', help='Пропустить groups.search')
    args = parser.parse_args()
    try:
        fixture = json.loads(args.fixture.read_text(encoding='utf-8')) if args.fixture else None
        with closing(sqlite3.connect(args.db)) as db:
            new, added = discover_vk(db, args.brand, fixture, posts_only=args.posts_only)
            print(f'vk.completed new_sources={new} new_mentions={added}')
            for name, domain, title, url in history(db, args.brand, 'vk'):
                print(f"{name} | {title or 'Кандидат'}\n{url or 'https://vk.com/club' + domain[3:]}")
    except (KeyError, OSError, HTTPException, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'Поиск VK не завершён — {error}\n')


if __name__ == '__main__':
    _main()
