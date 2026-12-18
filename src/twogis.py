# <anchor7 module="twogis" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="twogis.reviews"
#          summary="Read public 2GIS organization reviews for a brand.">
#   <invariant id="INV-DISC-036" requirement="REQ-DISC-036" checks="EXP-DISC-036"
#              accepts="collect_twogis" proof="log" logs="twogis.completed">EXP-DISC-036 A 2GIS organization fixture saves each review once with its dated unique link, replay adds zero, pagination is bounded, an unrelated organization is ignored and a missing API key or blocked response fails explicitly</invariant>
# </anchor7>
"""Публичные отзывы организаций 2ГИС по названию бренда.

Fixture повторяет ответ catalog/api: ``{'organizations': [...]}``. У организации
может быть одна страница отзывов в ``reviews`` или несколько в ``pages``.
"""

import json
import logging
import os
import sqlite3
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

from src.discovery import _normalize, _query, _schema

CATALOG = 'https://catalog.api.2gis.com/3.0/items'
PAGE_SIZE = 50
PAGE_LIMIT = 5
REVIEW_URL = 'https://2gis.ru/{org}/reviews/{review}'


def _failure(payload: dict) -> str:
    """Явная ошибка API вместо обхода блокировки или капчи."""
    error = payload.get('error')
    if error:
        if isinstance(error, dict):
            parts = [str(error[name]) for name in ('code', 'error_code', 'message') if error.get(name)]
            return ' '.join(parts) or 'Ошибка 2ГИС'
        return str(error)
    meta = payload.get('meta') or {}
    code = meta.get('code')
    if code not in (None, 0, 200):
        detail = meta.get('error')
        message = detail.get('message') if isinstance(detail, dict) else str(detail or '')
        return f'HTTP {code}' + (f' — {message}' if message else '')
    if payload.get('captcha'):
        return '2ГИС запросил капчу'
    return ''


def _request(url: str) -> dict:
    try:
        with urlopen(url, timeout=20) as response:
            raw = response.read(2_000_000)
    except HTTPError as exc:
        blocked = ' — 2ГИС ограничил доступ' if exc.code in (403, 429) else ''
        raise ValueError(f'HTTP {exc.code}{blocked}') from exc
    try:
        payload = json.loads(raw.decode('utf-8', 'replace'))
    except ValueError as exc:
        if b'captcha' in raw.lower():
            raise ValueError('2ГИС запросил капчу') from exc
        raise ValueError('Неверный ответ 2ГИС') from exc
    if not isinstance(payload, dict):
        raise ValueError('Неверный ответ 2ГИС')
    message = _failure(payload)
    if message:
        raise ValueError(message)
    return payload


def _organizations(token: str, queries: list[str]) -> list[dict]:
    found: dict[str, dict] = {}
    for query in queries:
        url = f'{CATALOG}?q={quote(query)}&key={quote(token)}&page_size=10'
        for item in (_request(url).get('result') or {}).get('items') or []:
            if isinstance(item, dict) and item.get('id'):
                found.setdefault(str(item['id']), {
                    'id': str(item['id']), 'name': str(item.get('name') or ''),
                })
    return list(found.values())[:5]


def _organization_reviews(token: str, org_id: str, pages: int) -> list[list[dict]]:
    result = []
    for page in range(1, pages + 1):
        url = (f'{CATALOG}/{quote(org_id)}/reviews'
               f'?key={quote(token)}&page={page}&page_size={PAGE_SIZE}')
        body = _request(url).get('result') or {}
        items = body.get('items') or body.get('reviews') or []
        if not isinstance(items, list) or not items:
            break
        result.append([item for item in items if isinstance(item, dict)])
        if len(items) < PAGE_SIZE:
            break
    return result


def _fixture_pages(org: dict) -> list[list[dict]]:
    pages = org.get('pages')
    if isinstance(pages, list):
        return [page if isinstance(page, list) else [] for page in pages]
    reviews = org.get('reviews')
    return [reviews if isinstance(reviews, list) else []]


def collect_twogis(db: sqlite3.Connection, key: str, queries: list[str],
                   exclusions: tuple[str, ...] = (), fixture: dict | None = None,
                   pages: int = 1) -> str:
    """Сохранить отзывы подходящих организаций и вернуть явные ошибки."""
    patterns = [_query(term)[1] for term in queries]
    pages = max(1, min(int(pages), PAGE_LIMIT))
    token = '' if fixture is not None else os.getenv('TWOGIS_KEY', '').strip()
    if fixture is None and not token:
        raise ValueError('Задайте TWOGIS_KEY для запросов к 2ГИС')
    errors = []
    organizations = []
    if fixture is not None:
        message = _failure(fixture)
        if message:
            errors.append(message)
        found = fixture.get('organizations')
        organizations = [org for org in found if isinstance(org, dict)] if isinstance(found, list) else []
    else:
        try:
            organizations = _organizations(token, queries)
        except (OSError, ValueError) as exc:
            errors.append(str(exc) or type(exc).__name__)
    scanned = added = matched = 0
    _schema(db)
    for org in organizations:
        org_id = str(org.get('id') or '')
        name = ' '.join(str(org.get('name') or '').split())
        if not org_id or not any(pattern.search(_normalize(name)) for pattern in patterns):
            continue
        if fixture is not None:
            review_pages = _fixture_pages(org)[:pages]
        else:
            try:
                review_pages = _organization_reviews(token, org_id, pages)
            except (OSError, ValueError) as exc:
                errors.append(f'{org_id} — {exc}')
                continue
        matched += 1
        domain = f'2gis:{org_id}'
        with db:
            db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)', (domain, name))
            for review_page in review_pages:
                for review in review_page:
                    review_id = review.get('id')
                    text = ' '.join((review.get('text') or '').split())
                    if not review_id or not text or any(term in _normalize(text) for term in exclusions):
                        continue
                    scanned += 1
                    added += db.execute(
                        'INSERT OR IGNORE INTO mentions(brand,url,domain,title,published) VALUES(?,?,?,?,?)',
                        (key, REVIEW_URL.format(org=org_id, review=review_id), domain, text, review.get('date')),
                    ).rowcount
    logging.getLogger('twogis').info('twogis.completed', extra={
        'organizations': matched, 'scanned': scanned, 'new_mentions': added, 'failed': bool(errors),
    })
    return ' · '.join(errors)
