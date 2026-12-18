# <anchor7 module="pikabu" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="pikabu.search"
#          summary="Collect public Pikabu stories by brand through a browser session or offline fixture.">
#   <invariant id="INV-DISC-059" requirement="REQ-DISC-055" checks="EXP-DISC-055"
#              accepts="discover_pikabu" proof="log" logs="pikabu.completed">EXP-DISC-055 Public Pikabu search saves matching stories once with title, author, date, rating, views, native id, canonical URL and provenance, skips excluded text and duplicates, bounds scrolling, reports empty or blocked results explicitly, supports an offline fixture and uses a ready Pikabu profile</invariant>
# </anchor7>
"""Публичный поиск историй Пикабу через браузер или офлайн-фикстуру."""

import hashlib
import logging
import re
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit

from src.browser_profiles import _playwright_start, profile_status, run_with_profile
from src.discovery import _matches, _normalize, _query, _schema
from src.records import save_record

SEARCH = 'https://pikabu.ru/search?q='
_URL = re.compile(r'^https://pikabu\.ru/story/[A-Za-z0-9_%.-]+$')
_DATE = re.compile(
    r'^(?:сегодня|вчера|\d+\s+(?:минут|минуту|час|часа|часов|день|дня|дней|неделю|недели|недель|'
    r'месяц|месяца|месяцев|год|года|лет)[а-я]*\s+назад|\d{1,2}\s+[а-яё]+\s+\d{4})$', re.I)
_RATING = re.compile(r'^[+-]?\d+$')
_VIEWS = re.compile(r'^[\d.,]+\s*[KkMm]?$')

_EXTRACT = r'''() => {
  const out = [];
  const seen = new Set();
  for (const card of document.querySelectorAll('article.story')) {
    const links = [...card.querySelectorAll('a[href*="/story/"]')];
    if (!links.length) continue;
    let parsed;
    try { parsed = new URL(links[0].href, location.href); } catch { continue; }
    if (parsed.protocol !== 'https:' || parsed.hostname !== 'pikabu.ru') continue;
    if (!/^\/story\/[A-Za-z0-9_%.-]+$/.test(parsed.pathname)) continue;
    if (seen.has(parsed.pathname)) continue;
    seen.add(parsed.pathname);
    let title = '';
    for (const link of links) {
      const text = (link.innerText || '').replace(/\s+/g, ' ').trim();
      if (text.length > title.length) title = text;
    }
    out.push({href: parsed.pathname, title: title, text: (card.innerText || '').slice(0, 4000)});
  }
  const body = document.body.innerText || '';
  return {
    title: document.title,
    captcha: /подтвердите, что вы не робот/i.test(body),
    blocked: /доступ ограничен/i.test(body),
    blocks: out,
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
    if parsed.scheme or parsed.netloc:
        if parsed.scheme != 'https' or parsed.netloc != 'pikabu.ru':
            return ''
    canonical = f'https://pikabu.ru{parsed.path.rstrip("/")}'
    return canonical if _URL.fullmatch(canonical) else ''


def _native_id(url: str) -> str:
    slug = url.rsplit('/', 1)[-1]
    match = re.search(r'_(\d+)$', slug)
    return match.group(1) if match else slug


def _domain(author: str) -> str:
    slug = hashlib.sha1(_normalize(author).encode('utf-8')).hexdigest()[:12]
    return f'pikabu:{slug}'


def _parse_block(block: dict) -> dict | None:
    url = _canonical_url(block.get('href'))
    if not url:
        return None
    lines = [line.strip() for line in str(block.get('text') or '').splitlines()]
    lines = [line for line in lines if line]
    rating = None
    if lines and _RATING.fullmatch(lines[0]):
        rating = float(lines.pop(0))
    date_index = next((index for index, line in enumerate(lines) if _DATE.fullmatch(line)), None)
    title = ' '.join(str(block.get('title') or '').split())
    author = 'Пикабу'
    views = None
    if date_index is not None:
        published = lines[date_index]
        before = lines[:date_index]
        if before:
            if not title:
                title = before[-1]
            if len(before) > 1:
                author = before[-2]
        after = lines[date_index + 1:]
        if after and _VIEWS.fullmatch(after[0]):
            views = after[0]
            after = after[1:]
        body_lines = after
    else:
        published = None
        body_lines = lines
        if not title and lines:
            title = lines[0]
            body_lines = lines[1:]
    if not title and body_lines:
        title = body_lines[0]
    body = '\n'.join(body_lines).strip()[:4000]
    metrics = {'views_text': views} if views else {}
    return {
        'url': url,
        'native_id': _native_id(url),
        'title': ' '.join(title.split())[:200] or 'Пикабу',
        'author': ' '.join(author.split())[:200] or 'Пикабу',
        'published': published,
        'rating': rating,
        'body': body,
        'metrics': metrics,
    }


def _live_page(context, query: str, scrolls: int) -> list[dict]:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(SEARCH + quote(query, safe=''), wait_until='domcontentloaded', timeout=30000)
    try:
        page.wait_for_selector('article.story', timeout=8000)
    except PlaywrightTimeoutError:
        pass
    if 'captcha' in page.url.lower():
        raise ValueError('Пикабу запросил капчу')
    for _ in range(max(0, int(scrolls) - 1)):
        page.mouse.wheel(0, 1600)
        page.wait_for_timeout(500)
    raw = page.evaluate(_EXTRACT)
    if not isinstance(raw, dict):
        raise ValueError('Неверный ответ страницы Пикабу')
    if raw.get('captcha'):
        raise ValueError('Пикабу запросил капчу')
    if raw.get('blocked'):
        raise ValueError('Пикабу ограничил доступ')
    blocks = [block for block in raw.get('blocks') or [] if isinstance(block, dict)]
    if not blocks:
        raise ValueError('Пикабу не вернул результаты поиска')
    return blocks


def _live_blocks(query: str, scrolls: int) -> tuple[list[dict], str]:
    status = profile_status('pikabu')
    if status['state'] == 'ready':
        blocks = run_with_profile('pikabu', lambda context: _live_page(context, query, scrolls))
        return blocks, 'browser_profile'
    with tempfile.TemporaryDirectory(prefix='signal-pikabu-') as folder:
        context, cleanup = _playwright_start(Path(folder), True)
        try:
            blocks = _live_page(context, query, scrolls)
        finally:
            cleanup()
    return blocks, 'public_web'


def discover_pikabu(db: sqlite3.Connection, brand: str, fixture: dict | None = None,
                    *, queries: list[str] | None = None, exclusions: tuple[str, ...] = (),
                    scrolls: int = 1, topic: str | None = None,
                    page_loader=None) -> tuple[int, int]:
    """Сохранить совпавшие истории Пикабу; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    scrolls = max(0, min(int(scrolls), 5))
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict) or not isinstance(fixture.get('items'), list):
            raise ValueError('В фикстуре Пикабу нет списка items')
        raw = fixture['items']
        method = 'fixture'
        provenance = {'platform': 'pikabu', 'access': 'public_web', 'fixture': True}
    else:
        from playwright.sync_api import Error as PlaywrightError
        query = (queries or [brand])[0]
        try:
            if page_loader is not None:
                raw = page_loader(query, scrolls)
                method = 'public_web'
                provenance = {'platform': 'pikabu', 'access': 'public_web', 'engine': 'playwright'}
            else:
                raw, method = _live_blocks(query, scrolls)
                provenance = {'platform': 'pikabu', 'access': method, 'engine': 'playwright',
                              'query': query}
        except ValueError:
            raise
        except (PlaywrightError, OSError, RuntimeError) as exc:
            raise ValueError(f'Пикабу — {exc}') from None
        if not isinstance(raw, list) or not raw:
            raise ValueError('Пикабу не вернул результаты поиска')
    items = [item for block in raw if isinstance(block, dict)
             if (item := _parse_block(block)) is not None]
    if fixture is not None and not items:
        raise ValueError('В фикстуре Пикабу нет корректных записей')
    sources = mentions = scanned = 0
    for item in items:
        scanned += 1
        if not any(_matches(pattern, f"{item['title']}\n{item['body']}", exclusions)
                   for pattern in patterns):
            continue
        if db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?',
                      (key, item['url'])).fetchone():
            continue
        domain = _domain(item['author'])
        source_added = db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                                  (domain, item['author'])).rowcount
        save_record(
            db, key, item['url'], domain, title=item['title'], published=item['published'],
            kind='post', native_id=item['native_id'], author=item['author'],
            body=item['body'], metrics=item['metrics'], rating=item['rating'],
            source_method=method, provenance=provenance,
        )
        sources += int(source_added)
        mentions += 1
    logging.getLogger('pikabu').info('pikabu.completed', extra={
        'scanned': scanned, 'new_sources': sources, 'new_mentions': mentions, 'failed': False,
    })
    return sources, mentions
