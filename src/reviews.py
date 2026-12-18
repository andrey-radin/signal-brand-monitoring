# <anchor7 module="reviews" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="maps.reviews"
#          summary="Read public Yandex Maps organization reviews for a brand.">
#   <invariant id="INV-DISC-024" requirement="REQ-DISC-024" checks="EXP-DISC-024"
#              accepts="collect_maps" proof="log" logs="reviews.completed">EXP-DISC-024 A brand search resolves one organization and each review text is saved once with a dated unique link. A captcha page fails explicitly, replay adds zero and an unrelated organization is ignored</invariant>
# </anchor7>
"""Публичные отзывы организации на Яндекс.Картах."""

import json
import logging
import re
import sqlite3
from html import unescape
from urllib.parse import quote

from src.discovery import _normalize, _publisher_bytes, _query, _schema

MAPS = 'https://yandex.ru/maps/'
ORG = re.compile(r'https://yandex\.ru/maps/org/([a-z0-9_]+)/(\d+)/?')


def _page(url: str) -> str:
    return _publisher_bytes('yandex.ru', url, 8_000_000).decode('utf8', 'replace')


def _title(page: str) -> str:
    match = re.search(r'"h1"\s*:\s*"((?:[^"\\]|\\.)*)"', page)
    if match:
        try:
            return re.sub(r'^Отзывы об? ', '', json.loads(f'"{match[1]}"')).strip()
        except ValueError:
            pass
    match = re.search(r'<meta property="og:title" content="([^"]+)"', page)
    return unescape(match[1]).strip() if match else ''


def _reviews(page: str) -> list[dict]:
    for blob in re.findall(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(blob)
        except ValueError:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if isinstance(node.get('reviews'), list):
                    return node['reviews']
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    return []


def collect_maps(db: sqlite3.Connection, key: str, queries: list[str],
                 exclusions: tuple[str, ...]) -> str:
    patterns = [_query(term)[1] for term in queries]
    errors = []
    organizations = []
    try:
        search = _page(MAPS + '?text=' + quote(queries[0], safe=''))
        organizations = list(dict.fromkeys(ORG.findall(search)))[:2]
    except (OSError, ValueError) as exc:
        errors.append(str(exc) or type(exc).__name__)
    if not organizations and not errors:
        errors.append('Организация не найдена')
    added = scanned = 0
    _schema(db)
    for slug, org_id in organizations:
        org_url = f'{MAPS}org/{slug}/{org_id}/'
        try:
            page = _page(org_url + 'reviews/')
        except (OSError, ValueError) as exc:
            errors.append(f'{org_id} — {exc}')
            continue
        title = _title(page)
        if 'showcaptcha' in page:
            errors.append(f'{org_id} — Яндекс.Карты запросили капчу')
            continue
        if not any(pattern.search(_normalize(title)) for pattern in patterns):
            continue
        rows = _reviews(page)
        if not rows:
            errors.append(f'{org_id} — Отзывы не найдены')
            continue
        domain = f'yandex:{org_id}'
        name = title.split(':')[0] if title else slug.replace('_', ' ')
        with db:
            db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)', (domain, name))
            for review in rows:
                text = ' '.join((review.get('text') or '').split())
                if not text or any(term in _normalize(text) for term in exclusions):
                    continue
                scanned += 1
                url = f'{org_url}reviews/#review-{review.get("reviewId")}'
                added += db.execute(
                    'INSERT OR IGNORE INTO mentions(brand,url,domain,title,published) VALUES(?,?,?,?,?)',
                    (key, url, domain, text, review.get('updatedTime')),
                ).rowcount
    logging.getLogger('reviews').info('reviews.completed', extra={
        'platform': 'yandex', 'organizations': len(organizations), 'scanned': scanned,
        'new_mentions': added, 'failed': bool(errors),
    })
    return ' · '.join(errors)
