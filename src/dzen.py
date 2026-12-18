# <anchor7 module="dzen" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="dzen.search"
#          summary="Search public Dzen articles and videos through a browser session or offline fixture.">
#   <invariant id="INV-DISC-057" requirement="REQ-DISC-053" checks="EXP-DISC-053"
#              accepts="discover_dzen" proof="log" logs="dzen.completed">EXP-DISC-053 Public Dzen search saves matching articles and videos once with title, author, relative publication time, canonical URL, native id, metadata and provenance, skips excluded text and duplicates, bounds scrolling, reports empty or blocked results explicitly, supports an offline fixture and uses a ready Dzen profile</invariant>
# </anchor7>
"""Публичный поиск статей и видео Дзена через браузер или офлайн-фикстуру."""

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

SEARCH = 'https://dzen.ru/search?query='
_URL = re.compile(r'^https://dzen\.ru/(?:a|video/watch)/[A-Za-z0-9_-]+$')
_RELATIVE = re.compile(
    r'(?:\d+\s*(?:секунд|минут|час|дн|дней|недел|мес|месяц|год|лет)[а-я]*\s+назад'
    r'|\b\d{1,2}\s+[а-яё]+\s+\d{4}\b)', re.I)
_VIEWS = re.compile(r'([\d\s\u00a0.,]+(?:тыс\.?|млн)?)\s*(?:смотрели|читали|просмотр\w*)', re.I)
_DURATION = re.compile(r'^\d{1,2}:\d{2}(?::\d{2})?$')

_EXTRACT = r'''() => {
  const result = new Map();
  for (const anchor of document.querySelectorAll('a[href]')) {
    let parsed;
    try { parsed = new URL(anchor.href, location.href); } catch { continue; }
    if (parsed.protocol !== 'https:' || parsed.hostname !== 'dzen.ru') continue;
    if (!/^\/(?:a|video\/watch)\/[A-Za-z0-9_-]+\/?$/.test(parsed.pathname)) continue;
    let card = anchor.closest('article');
    if (!card) {
      let node = anchor.parentElement;
      for (let depth = 0; node && depth < 8; depth++, node = node.parentElement) {
        const cls = (node.className || '').toString();
        if (/card-part-wrapper|cardWrapper|feed__item/.test(cls)) { card = node; break; }
      }
    }
    if (!card) continue;
    const key = parsed.origin + parsed.pathname.replace(/\/$/, '');
    const linkText = (anchor.innerText || anchor.textContent || '').replace(/\s+/g, ' ').trim();
    const cardText = (card.innerText || '').trim().slice(0, 1600);
    const previous = result.get(key);
    if (!previous || linkText.length > previous.title.length) {
      result.set(key, {
        url: key,
        title: linkText || (previous ? previous.title : ''),
        kind: parsed.pathname.startsWith('/video/watch/') ? 'video' : 'article',
        card_text: cardText || (previous ? previous.card_text : ''),
      });
    }
  }
  return [...result.values()].filter((item) => item.title.length >= 8);
}'''


def _canonical_url(value: object) -> str:
    text = str(value or '').strip()
    if not text:
        return ''
    try:
        parsed = urlsplit(text)
    except ValueError:
        return ''
    if parsed.scheme != 'https' or parsed.netloc != 'dzen.ru':
        return ''
    canonical = f'https://dzen.ru{parsed.path.rstrip("/")}'
    return canonical if _URL.fullmatch(canonical) else ''


def _lines(raw: dict) -> list[str]:
    return [line.strip() for line in str(raw.get('card_text') or '').splitlines() if line.strip()]


def _date_line(lines: list[str]) -> str | None:
    for line in lines:
        match = _RELATIVE.search(line)
        if match:
            return ' '.join(match.group(0).split())[:120]
    return None


def _author(lines: list[str], title: str, published: str | None) -> str:
    for line in lines:
        if line == title or line == published or _RELATIVE.search(line) \
                or _DURATION.fullmatch(line) or line in ('1,0×', '1,0x') \
                or _VIEWS.search(line) or re.fullmatch(r'\d+:\d+/\d+:\d+', line):
            continue
        return ' '.join(line.split())[:200]
    return 'Дзен'


def _metrics(lines: list[str]) -> dict:
    values = {}
    text = '\n'.join(lines)
    view = _VIEWS.search(text)
    if view:
        values['views_text'] = ' '.join(view.group(1).strip().split())
    for line in lines:
        if _DURATION.fullmatch(line):
            values['duration'] = line
            break
    return values


def _normalize_items(raw: object) -> list[dict]:
    if not isinstance(raw, list):
        return []
    items = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        url = _canonical_url(entry.get('url'))
        title = ' '.join(str(entry.get('title') or '').split())
        if not url or len(title) < 3:
            continue
        lines = _lines(entry)
        published = entry.get('published') or _date_line(lines)
        published = ' '.join(str(published).split())[:120] if published else None
        author = ' '.join(str(entry.get('author') or '').split()) or _author(lines, title, published)
        kind = entry.get('kind')
        if kind not in ('article', 'video'):
            kind = 'video' if '/video/watch/' in url else 'article'
        metrics = entry.get('metrics') if isinstance(entry.get('metrics'), dict) else _metrics(lines)
        body = str(entry.get('body') or entry.get('card_text') or title).strip()[:4000]
        items.append({
            'url': url,
            'title': title,
            'kind': kind,
            'native_id': url.rsplit('/', 1)[-1],
            'author': author,
            'published': published,
            'metrics': metrics,
            'body': body,
        })
    return items


def _domain(author: str) -> str:
    slug = hashlib.sha1(_normalize(author).encode('utf-8')).hexdigest()[:12]
    return f'dzen:{slug}'


def _collect_live_page(context, query: str, scrolls: int) -> list[dict]:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    page = context.pages[0] if context.pages else context.new_page()
    url = SEARCH + quote(query, safe='')
    page.goto(url, wait_until='domcontentloaded', timeout=30000)
    try:
        page.wait_for_selector('a[href*="/a/"], a[href*="/video/watch/"]', timeout=8000)
    except PlaywrightTimeoutError:
        pass
    if 'captcha' in page.url.lower():
        raise ValueError('Дзен запросил капчу')
    for _ in range(max(0, int(scrolls) - 1)):
        page.mouse.wheel(0, 1400)
        page.wait_for_timeout(400)
    raw = page.evaluate(_EXTRACT)
    if not isinstance(raw, list) or not raw:
        raise ValueError('Дзен не вернул результаты поиска')
    return raw


def _live_items(query: str, scrolls: int) -> tuple[list[dict], str]:
    status = profile_status('dzen')
    if status['state'] == 'ready':
        raw = run_with_profile('dzen', lambda context: _collect_live_page(context, query, scrolls))
        return raw, 'browser_profile'
    with tempfile.TemporaryDirectory(prefix='signal-dzen-') as folder:
        context, cleanup = _playwright_start(Path(folder), True)
        try:
            raw = _collect_live_page(context, query, scrolls)
        finally:
            cleanup()
    return raw, 'public_web'


def discover_dzen(db: sqlite3.Connection, brand: str, fixture: dict | None = None,
                  *, queries: list[str] | None = None, exclusions: tuple[str, ...] = (),
                  scrolls: int = 1, topic: str | None = None,
                  page_loader=None) -> tuple[int, int]:
    """Сохранить совпавшие статьи и видео Дзена; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    scrolls = max(0, min(int(scrolls), 5))
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict) or not isinstance(fixture.get('items'), list):
            raise ValueError('В фикстуре Дзена нет списка items')
        raw = fixture['items']
        method = 'fixture'
        provenance = {'platform': 'dzen', 'access': 'public_web', 'fixture': True}
    else:
        from playwright.sync_api import Error as PlaywrightError
        query = (queries or [brand])[0]
        try:
            if page_loader is not None:
                raw = page_loader(query, scrolls)
                method = 'public_web'
                provenance = {'platform': 'dzen', 'access': 'public_web', 'engine': 'playwright'}
            else:
                raw, method = _live_items(query, scrolls)
                provenance = {'platform': 'dzen', 'access': method, 'engine': 'playwright',
                              'query': query}
        except ValueError:
            raise
        except (PlaywrightError, OSError, RuntimeError) as exc:
            raise ValueError(f'Дзен — {exc}') from None
        if not isinstance(raw, list) or not raw:
            raise ValueError('Дзен не вернул результаты поиска')
    items = _normalize_items(raw)
    if fixture is not None and not items:
        raise ValueError('В фикстуре Дзена нет корректных записей')
    sources = mentions = articles = videos = scanned = 0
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
            kind=item['kind'], native_id=item['native_id'], author=item['author'],
            body=item['body'], metrics=item['metrics'], source_method=method,
            provenance=provenance,
        )
        sources += int(source_added)
        mentions += 1
        if item['kind'] == 'video':
            videos += 1
        else:
            articles += 1
    logging.getLogger('dzen').info('dzen.completed', extra={
        'scanned': scanned, 'new_sources': sources, 'new_articles': articles,
        'new_videos': videos, 'new_mentions': mentions, 'failed': False,
    })
    return sources, mentions
