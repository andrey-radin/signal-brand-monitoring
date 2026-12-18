# <anchor7 module="telegram" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="telegram.search"
#          summary="Discover public Telegram broadcast channels without paid search.">
#   <invariant id="INV-DISC-005" requirement="REQ-DISC-005" checks="EXP-DISC-005"
#              accepts="discover_telegram" proof="log" logs="telegram.completed">EXP-DISC-005 Free search stores public broadcast matches once and ignores private chats</invariant>
# </anchor7>
"""Поиск публичных постов Telegram без разрешения на списание Stars."""

import argparse
import asyncio
import json
import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from src.discovery import _matches, _query, _schema, history


def _request(brand: str):
    from telethon.tl.functions.channels import SearchPostsRequest
    from telethon.tl.types import InputPeerEmpty

    return SearchPostsRequest(query=brand.strip(), offset_rate=0, offset_peer=InputPeerEmpty(),
                              offset_id=0, limit=50, allow_paid_stars=None)


async def _fetch(brand: str, source_id: str | None = None, unattended: bool = False) -> dict:
    from telethon import TelegramClient, errors

    api_id = os.getenv('TELEGRAM_API_ID')
    api_hash = os.getenv('TELEGRAM_API_HASH')
    if not api_id or not api_hash:
        raise ValueError('Задайте TELEGRAM_API_ID и TELEGRAM_API_HASH')
    folder = Path.home() / '.brand-discovery'
    folder.mkdir(mode=0o700, exist_ok=True)
    try:
        client = TelegramClient(str(folder / 'telegram'), int(api_id), api_hash,
                                flood_sleep_threshold=0, request_retries=0, raise_last_call_error=True)
        try:
            if unattended:
                await client.connect()
                if not await client.is_user_authorized():
                    raise ValueError('Выполните вход через src.telegram')
            else:
                await client.start()
            request = _request(brand)
            if source_id:
                from telethon.tl.functions.messages import SearchRequest
                from telethon.tl.types import InputMessagesFilterEmpty, PeerChannel

                peer = await client.get_input_entity(PeerChannel(int(source_id.split(':')[1])))
                request = SearchRequest(peer=peer, q=brand, filter=InputMessagesFilterEmpty(),
                                        min_date=None, max_date=None, offset_id=0, add_offset=0,
                                        limit=50, max_id=0, min_id=0, hash=0)
            result = await client(request)
            return result.to_dict()
        finally:
            await client.disconnect()
    except errors.RPCError as error:
        raise ValueError(f'Telegram API — {type(error).__name__}. Платный поиск отключён') from None


def discover_telegram(db: sqlite3.Connection, brand: str, response: dict | None = None,
                      *, topic: str | None = None, exclusions: tuple[str, ...] = (),
                      source_id: str | None = None, unattended: bool = False) -> tuple[int, int]:
    """Сопоставить посты по стабильной паре ID канала и сообщения."""
    key, pattern = _query(brand, topic)
    if response is None:
        response = asyncio.run(_fetch(brand, source_id, unattended))
    channels = {chat['id']: chat for chat in response['chats']
                if chat.get('broadcast') and chat.get('username')}
    _schema(db)
    db.execute('''CREATE TABLE IF NOT EXISTS telegram_posts (
        domain TEXT, post_id INTEGER, url TEXT, PRIMARY KEY(domain,post_id))''')
    sources = matches = 0
    with db:
        for post in response['messages']:
            channel = channels.get((post.get('peer_id') or {}).get('channel_id'))
            text = post.get('message') or ''
            if not channel or not _matches(pattern, text, exclusions):
                continue
            domain = f"telegram:{channel['id']}"
            if source_id and domain != source_id:
                continue
            url = f"https://t.me/{channel['username']}/{post['id']}"
            published = post.get('date')
            if isinstance(published, datetime):
                published = published.isoformat()
            sources += db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                                  (domain, channel['title'])).rowcount
            previous = db.execute('SELECT url FROM telegram_posts WHERE domain=? AND post_id=?',
                                  (domain, post['id'])).fetchone()
            if previous and previous[0] != url:
                db.execute('UPDATE mentions SET url=? WHERE domain=? AND url=?', (url, domain, previous[0]))
            db.execute('INSERT OR REPLACE INTO telegram_posts(domain,post_id,url) VALUES(?,?,?)',
                       (domain, post['id'], url))
            matches += db.execute(
                'INSERT OR IGNORE INTO mentions(brand,url,domain,title,published) VALUES(?,?,?,?,?)',
                (key, url, domain, text, published),
            ).rowcount
    logging.getLogger('telegram').info('telegram.completed', extra={
        'new_sources': sources, 'new_mentions': matches,
    })
    return sources, matches


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brand')
    parser.add_argument('--db', default='discovery.sqlite3')
    parser.add_argument('--fixture', type=Path)
    args = parser.parse_args()
    try:
        fixture = json.loads(args.fixture.read_text(encoding='utf-8')) if args.fixture else None
        with closing(sqlite3.connect(args.db)) as db:
            new, added = discover_telegram(db, args.brand, fixture)
            print(f'telegram.completed new_sources={new} new_mentions={added}')
            for name, _, text, url in history(db, args.brand, 'telegram'):
                print(f'{name} | {text}\n{url}')
    except (ImportError, KeyError, OSError, EOFError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'Поиск Telegram не завершён — {error}\n')


if __name__ == '__main__':
    _main()
