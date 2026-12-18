# <anchor7 module="tenchat" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="tenchat.search"
#          summary="Search TenChat publications through a ready browser profile or offline fixture.">
#   <invariant id="INV-DISC-060" requirement="REQ-DISC-056" checks="EXP-DISC-056"
#              accepts="discover_tenchat" proof="log" logs="tenchat.completed">EXP-DISC-056 TenChat search saves matching publications once with title, author, date, native id, canonical URL and provenance, skips excluded text and duplicates, isolates topics, bounds scrolling, requires a ready TenChat profile, reports empty or blocked results explicitly and supports an offline fixture</invariant>
# </anchor7>
"""Поиск публикаций TenChat через готовый браузерный профиль или офлайн-фикстуру.

Публичный поиск TenChat без входа не отдаёт результаты, поэтому живой сбор
разрешён только в готовом профиле пользователя. Модуль не читает cookies,
не обходит капчу и возвращает явную ошибку, если профиль не готов.
"""

import hashlib
import logging
import re
import sqlite3
from urllib.parse import quote, urlsplit

from src.browser_profiles import profile_status, run_with_profile
from src.discovery import _matches, _normalize, _query, _schema
from src.records import save_record

SEARCH = 'https://tenchat.ru/search?query='
_URL = re.compile(r'^https://tenchat\.ru/(?:post|story)/[A-Za-z0-9_-]+$')
_DATE = re.compile(
    r'^(?:сегодня|вчера|\d+\s+(?:минут|минуту|час|часа|часов|день|дня|дней|неделю|недели|недель|'
    r'месяц|месяца|месяцев|год|года|лет)[а-я]*\s+назад|\d{1,2}\s+[а-яё]+\s+\d{4})$', re.I)

_EXTRACT = r'''() => {
  const out = [];
  const seen = new Set();
  for (const anchor of document.querySelectorAll('a[href]')) {
    let parsed;
    try { parsed = new URL(anchor.href, location.href); } catch { continue; }
    if (parsed.protocol !== 'https:' || parsed.hostname !== 'tenchat.ru') continue;
    if (!/^\/(?:post|story)\/[A-Za-z0-9_-]+$/.test(parsed.pathname)) continue;
    if (seen.has(parsed.pathname)) continue;
    seen.add(parsed.pathname);
    let card = anchor.closest('article');
    if (!card) {
      let node = anchor.parentElement;
      for (let depth = 0; node && depth < 10; depth++, node = node.parentElement) {
        const cls = (node.className || '').toString();
        if (/post|card|feed|publication/.test(cls) && (node.innerText || '').length > 40) {
          card = node; break;
        }
      }
    }
    out.push({
      href: parsed.pathname,
      title: (anchor.innerText || '').replace(/\s+/g, ' ').trim(),
      text: ((card || anchor).innerText || '').slice(0, 4000),
    });
  }
  const body = document.body.innerText || '';
  return {
    title: document.title,
    captcha: /подтвердите, что вы не робот/i.test(body),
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
        if parsed.scheme != 'https' or parsed.netloc != 'tenchat.ru':
            return ''
    canonical = f'https://tenchat.ru{parsed.path.rstrip("/")}'
    return canonical if _URL.fullmatch(canonical) else ''


def _parse_block(block: dict) -> dict | None:
    url = _canonical_url(block.get('href'))
    if not url:
        return None
    lines = [line.strip() for line in str(block.get('text') or '').splitlines()]
    lines = [line for line in lines if line]
    title = ' '.join(str(block.get('title') or '').split()) or (lines[0] if lines else '')
    if lines and title and (lines[0] == title or lines[0].startswith(title)
                            or title.startswith(lines[0])):
        lines.pop(0)
    author = 'TenChat'
    for index, line in enumerate(lines):
        if line.startswith('@') and len(line) > 1:
            author = line[1:][:200]
            lines.pop(index)
            break
    published = next((line for line in lines if _DATE.fullmatch(line)), None)
    if published in lines:
        lines.remove(published)
    body = '\n'.join(lines).strip()[:4000]
    return {
        'url': url,
        'native_id': url.rsplit('/', 1)[-1],
        'title': ' '.join(title.split())[:200] or 'TenChat',
        'author': author,
        'published': published,
        'body': body,
    }


def _domain(author: str) -> str:
    slug = hashlib.sha1(_normalize(author).encode('utf-8')).hexdigest()[:12]
    return f'tenchat:{slug}'


def _live_page(context, query: str, scrolls: int) -> list[dict]:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(SEARCH + quote(query, safe=''), wait_until='domcontentloaded', timeout=30000)
    try:
        page.wait_for_selector('a[href*="/post/"], a[href*="/story/"]', timeout=8000)
    except PlaywrightTimeoutError:
        pass
    if 'captcha' in page.url.lower() or 'auth/sign-in' in page.url:
        raise ValueError('TenChat требует вход в браузерный профиль')
    for _ in range(max(0, int(scrolls) - 1)):
        page.mouse.wheel(0, 1600)
        page.wait_for_timeout(500)
    raw = page.evaluate(_EXTRACT)
    if not isinstance(raw, dict):
        raise ValueError('Неверный ответ страницы TenChat')
    if raw.get('captcha'):
        raise ValueError('TenChat запросил капчу')
    blocks = [block for block in raw.get('blocks') or [] if isinstance(block, dict)]
    if not blocks:
        raise ValueError('TenChat не вернул результаты поиска; проверьте вход в профиль')
    return blocks


def _live_blocks(query: str, scrolls: int) -> list[dict]:
    status = profile_status('tenchat')
    if status['state'] != 'ready':
        raise ValueError(
            'TenChat: требуется вход в браузерный профиль tenchat; '
            'откройте раздел «Подключения» и выполните вход')
    return run_with_profile(
        'tenchat', lambda context: _live_page(context, query, scrolls))


def discover_tenchat(db: sqlite3.Connection, brand: str, fixture: dict | None = None,
                     *, queries: list[str] | None = None, exclusions: tuple[str, ...] = (),
                     scrolls: int = 1, topic: str | None = None) -> tuple[int, int]:
    """Сохранить совпавшие публикации TenChat; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    scrolls = max(0, min(int(scrolls), 5))
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict) or not isinstance(fixture.get('items'), list):
            raise ValueError('В фикстуре TenChat нет списка items')
        raw = fixture['items']
        method = 'fixture'
        provenance = {'platform': 'tenchat', 'access': 'browser_profile', 'fixture': True}
    else:
        from playwright.sync_api import Error as PlaywrightError
        query = (queries or [brand])[0]
        try:
            raw = _live_blocks(query, scrolls)
        except ValueError:
            raise
        except (PlaywrightError, OSError, RuntimeError) as exc:
            raise ValueError(f'TenChat — {exc}') from None
        method = 'browser_profile'
        provenance = {'platform': 'tenchat', 'access': 'browser_profile',
                      'engine': 'playwright', 'query': query}
    items = [item for block in raw if isinstance(block, dict)
             if (item := _parse_block(block)) is not None]
    if fixture is not None and not items:
        raise ValueError('В фикстуре TenChat нет корректных записей')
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
            body=item['body'], source_method=method, provenance=provenance,
        )
        sources += int(source_added)
        mentions += 1
    logging.getLogger('tenchat').info('tenchat.completed', extra={
        'scanned': scanned, 'new_sources': sources, 'new_mentions': mentions, 'failed': False,
    })
    return sources, mentions
