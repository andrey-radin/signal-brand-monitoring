# <anchor7 module="google_maps" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="google.maps"
#          summary="Collect public Google Maps place cards for a brand through a browser session or offline fixture.">
#   <invariant id="INV-DISC-069" requirement="REQ-DISC-065" checks="EXP-DISC-065"
#              accepts="discover_google_maps" proof="log" logs="google_maps.completed">EXP-DISC-065 Google Maps place search saves matching place cards once with name, rating, address, category, phone, native id, canonical URL and provenance, skips duplicates and excluded text, bounds places and scrolling, reports consent, captcha, blocked or empty pages explicitly, supports an offline fixture and uses a ready Google Maps profile</invariant>
# </anchor7>
"""Карточки организаций из публичного поиска Google Maps.

Ограниченная версия Google Maps в headless-браузере отдаёт карточки мест,
но не отзывы: для отзывов нужен вход в аккаунт или официальный API.
Модуль не обходит согласие, капчу или ограничение доступа и сообщает о них
явной ошибкой.
"""

import hashlib
import logging
import re
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit

from src.browser_profiles import _playwright_start, profile_status, run_with_profile
from src.discovery import _matches, _query, _schema
from src.records import save_record

BASE = 'https://www.google.com'
_URL = re.compile(r'^https://www\.google\.com/maps/place/[^\s]+$')
_RATING = re.compile(r'^(\d(?:[.,]\d)?)$')

_EXTRACT = r'''() => {
  const places = new Map();
  for (const anchor of document.querySelectorAll('a[href*="/maps/place/"]')) {
    let parsed;
    try { parsed = new URL(anchor.href, location.href); } catch { continue; }
    if (parsed.hostname !== 'www.google.com') continue;
    if (!parsed.pathname.startsWith('/maps/place/')) continue;
    const key = parsed.origin + parsed.pathname;
    if (places.has(key)) continue;
    let card = anchor.closest('.Nv2PK') || anchor.closest('[role="feed"] > div');
    if (!card) {
      let node = anchor.parentElement;
      for (let depth = 0; node && depth < 12; depth++, node = node.parentElement) {
        if ((node.innerText || '').length > anchor.innerText.length + 20) { card = node; break; }
      }
    }
    places.set(key, {
      href: key,
      title: (anchor.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 200),
      text: ((card || anchor).innerText || '').slice(0, 3000),
    });
  }
  const body = document.body.innerText || '';
  return {
    title: document.title,
    places: [...places.values()].slice(0, 40),
    consent: /прежде чем перейти|before you continue/i.test(body),
    captcha: /подтвердите, что вы не робот|captcha/i.test(body),
    blocked: /доступ ограничен|заблокирован/i.test(body),
  };
}'''


def _canonical_url(value: object) -> str:
    text = str(value or '').strip()
    if not text:
        return ''
    try:
        parsed = urlsplit(text)
    except ValueError:
        return ''
    if parsed.netloc and parsed.netloc != 'www.google.com':
        return ''
    canonical = f'https://www.google.com{parsed.path}'
    return canonical if _URL.fullmatch(canonical) else ''


def _native_id(url: str) -> str:
    match = re.search(r'!19s([^!?]+)', url) or re.search(r'!16s([^!?]+)', url)
    if match:
        return match.group(1)[:200]
    return hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]


def _domain(value: object) -> str:
    digest = hashlib.sha1(str(value or '').encode('utf-8')).hexdigest()[:12]
    return f'google_maps:{digest}'


def _parse_place(block: dict) -> dict | None:
    url = _canonical_url(block.get('href'))
    if not url:
        return None
    lines = [line.strip() for line in str(block.get('text') or '').splitlines()]
    lines = [line for line in lines if line]
    name = ' '.join(str(block.get('title') or '').split())
    if not name and lines:
        name = lines[0]
    rating = None
    body_lines = []
    for line in lines:
        if rating is None and _RATING.fullmatch(line):
            rating = float(line.replace(',', '.'))
            continue
        if line == name:
            continue
        body_lines.append(line)
    return {
        'url': url,
        'native_id': _native_id(url),
        'name': name[:200] or 'Google Maps',
        'rating': rating,
        'body': '\n'.join(body_lines)[:4000],
    }


def _read(context, query: str, scrolls: int, max_places: int) -> list[dict]:
    page = context.pages[0] if context.pages else context.new_page()
    url = f'{BASE}/maps/search/?api=1&query={quote(query, safe="")}&hl=ru'
    page.goto(url, wait_until='domcontentloaded', timeout=45000)
    try:
        page.wait_for_selector('a[href*="/maps/place/"]', timeout=10000)
    except Exception:
        pass
    for _ in range(max(0, int(scrolls) - 1)):
        page.mouse.wheel(0, 1600)
        page.wait_for_timeout(700)
    raw = page.evaluate(_EXTRACT)
    if not isinstance(raw, dict):
        raise ValueError('Неверный ответ Google Maps')
    if raw.get('consent'):
        raise ValueError('Google Maps требует согласие на cookies')
    if raw.get('captcha'):
        raise ValueError('Google Maps запросил капчу')
    if raw.get('blocked'):
        raise ValueError('Google Maps ограничил доступ')
    places = [place for place in raw.get('places') or [] if isinstance(place, dict)][:max_places]
    if not places:
        raise ValueError('Google Maps не вернул организации')
    return places


def _live(query: str, scrolls: int, max_places: int) -> tuple[list[dict], str]:
    status = profile_status('google_maps')
    if status['state'] == 'ready':
        places = run_with_profile(
            'google_maps', lambda context: _read(context, query, scrolls, max_places))
        return places, 'browser_profile'
    with tempfile.TemporaryDirectory(prefix='signal-google-maps-') as folder:
        context, cleanup = _playwright_start(Path(folder), True)
        try:
            places = _read(context, query, scrolls, max_places)
        finally:
            cleanup()
    return places, 'public_web'


def discover_google_maps(db: sqlite3.Connection, brand: str, fixture: dict | None = None,
                         *, queries: list[str] | None = None,
                         exclusions: tuple[str, ...] = (), scrolls: int = 2,
                         max_places: int = 20,
                         topic: str | None = None) -> tuple[int, int]:
    """Сохранить совпавшие карточки Google Maps; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    scrolls = max(1, min(int(scrolls), 5))
    max_places = max(1, min(int(max_places), 40))
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict) or not isinstance(fixture.get('items'), list):
            raise ValueError('В фикстуре Google Maps нет списка items')
        raw = fixture['items']
        method = 'fixture'
        provenance = {'platform': 'google_maps', 'access': 'public_web', 'fixture': True}
    else:
        query = (queries or [brand])[0]
        try:
            raw, method = _live(query, scrolls, max_places)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f'Google Maps — {exc}') from None
        provenance = {'platform': 'google_maps', 'access': method, 'engine': 'playwright',
                      'query': query}
    items = [item for block in raw if isinstance(block, dict)
             if (item := _parse_place(block)) is not None]
    if not items:
        raise ValueError('Google Maps не вернул корректных организаций')
    sources = mentions = scanned = 0
    for item in items:
        scanned += 1
        if not any(_matches(pattern, f"{item['name']}\n{item['body']}", exclusions)
                   for pattern in patterns):
            continue
        if db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?',
                      (key, item['url'])).fetchone():
            continue
        domain = _domain(item['native_id'])
        source_added = db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                                  (domain, item['name'])).rowcount
        save_record(
            db, key, item['url'], domain, title=item['name'], kind='listing',
            native_id=item['native_id'], author=item['name'], body=item['body'],
            rating=item['rating'], source_method=method,
            provenance={**provenance, 'place': item['url']},
        )
        sources += int(source_added)
        mentions += 1
    logging.getLogger('google_maps').info('google_maps.completed', extra={
        'scanned': scanned, 'new_sources': sources, 'new_mentions': mentions, 'failed': False,
    })
    return sources, mentions
