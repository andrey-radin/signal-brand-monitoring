# <anchor7 module="ok" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="ok.search"
#          summary="Read public OK group walls through a browser session or offline fixture.">
#   <invariant id="INV-DISC-058" requirement="REQ-DISC-054" checks="EXP-DISC-054"
#              accepts="discover_ok" proof="log" logs="ok.completed">EXP-DISC-054 Public OK group posts are saved once with group author, date, text, metrics, native id and provenance, excluded text and foreign groups are skipped, replay adds zero, groups and scrolling are bounded, missing groups, captcha and empty pages fail explicitly, an offline fixture works and a ready OK profile is used</invariant>
# </anchor7>
"""Публичная лента групп OK через браузер или офлайн-фикстуру.

Группа находится по ссылке ok.ru на сайте бренда, по сохранённым источникам
или по явно переданному ``--group``. Сбор читает только открытые страницы
групп; капча и ограничение доступа возвращаются явной ошибкой. Если для
площадки готов браузерный профиль OK, страницы читаются в нём, иначе во
временном публичном профиле Chromium.
"""

import argparse
import json
import logging
import re
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from src.browser_profiles import _playwright_start, profile_status, run_with_profile
from src.discovery import _matches, _publisher_bytes, _query, _schema
from src.records import save_record

HOME = 'https://ok.ru/'
_RESERVED = {'search', 'video', 'groups', 'people', 'profile', 'topic', 'dk', 'help',
             'games', 'gifts', 'pozdravleniya', 'discovery', 'ok', 'mail', 'settings',
             'login', 'reg', 'anonymMain'}
_HANDLE = re.compile(r'^(?:group/\d+|[A-Za-z0-9._-]{2,64})$')
_TOPIC = re.compile(r'^/((?:group/\d+|[A-Za-z0-9._-]+))/topic/(\d+)$')
_DATE = re.compile(
    r'^(?:сегодня|вчера|\d{1,2}\s+[а-яё]{3,}\.?(?:\s+\d{4})?|\d{1,2}\s+[а-яё]{3,}\s+\d{4}|\d{2}:\d{2})$',
    re.I)
_NOISE = re.compile(
    r'^(?:Поделились:|\d[\d\s\u00a0]*\s*(?:класс\w*|лайк\w*|просмотр\w*|коммент\w*)|'
    r'\d+|Ответить|Нравится|Комментировать|Показать ещё|Показать еще|Ещё)$', re.I)
_VIEWS = re.compile(r'([\d \t\u00a0]+)\s*просмотр', re.I)
_LIKES = re.compile(r'([\d \t\u00a0]+)\s*класс', re.I)
_SHARES = re.compile(r'Поделились:[ \t\u00a0]*([\d \t\u00a0]+)', re.I)

_EXTRACT = r'''() => {
  const seen = new Set();
  const blocks = [];
  for (const anchor of document.querySelectorAll('a[href*="/topic/"]')) {
    let parsed;
    try { parsed = new URL(anchor.href, location.href); } catch { continue; }
    if (parsed.protocol !== 'https:' || parsed.hostname !== 'ok.ru') continue;
    if (!/^\/(?:group\/\d+|[A-Za-z0-9._-]+)\/topic\/\d+$/.test(parsed.pathname)) continue;
    if (seen.has(parsed.pathname)) continue;
    seen.add(parsed.pathname);
    let card = anchor.closest('.feed-w');
    if (!card) {
      let node = anchor.parentElement;
      for (let depth = 0; node && depth < 8; depth++, node = node.parentElement) {
        const cls = (node.className || '').toString();
        if (/feed-w|feed_cnt|feed_b/.test(cls)) { card = node; break; }
      }
    }
    if (!card) continue;
    blocks.push({href: parsed.pathname, text: (card.innerText || '').slice(0, 4000)});
  }
  return {
    title: document.title,
    missing: document.body.innerText.includes('Этой страницы нет в OK'),
    captcha: document.body.innerText.toLowerCase().includes('подтвердите, что вы не робот'),
    blocks: blocks,
  };
}'''


def _handle(value: object) -> str:
    """Проверить и нормализовать идентификатор группы без обхода путей."""
    text = str(value or '').strip()
    if text.lower().startswith(('https://ok.ru/', 'http://ok.ru/', 'https://m.ok.ru/',
                               'http://m.ok.ru/')):
        text = urlsplit(text).path.strip('/')
    text = text.strip('/')
    if not _HANDLE.fullmatch(text):
        raise ValueError(f'Недопустимая группа OK: {value!r}')
    return text


def _group_url(handle: str) -> str:
    return HOME + _handle(handle)


def _number(value: str) -> int:
    return int(re.sub(r'\D', '', value) or 0)


def _metrics(text: str) -> dict:
    values = {}
    if match := _LIKES.search(text):
        values['likes'] = _number(match.group(1))
    if match := _SHARES.search(text):
        values['shares'] = _number(match.group(1))
    if match := _VIEWS.search(text):
        values['views'] = _number(match.group(1))
    return values


def _canonical(href: object) -> tuple[str, str, str] | None:
    """Вернуть (url, группа, native id) для ссылки на тему OK."""
    text = str(href or '').strip()
    try:
        parsed = urlsplit(text)
    except ValueError:
        return None
    if parsed.scheme or parsed.netloc:
        if parsed.scheme != 'https' or parsed.netloc != 'ok.ru':
            return None
    match = _TOPIC.fullmatch(parsed.path.rstrip('/'))
    if not match:
        return None
    group, topic_id = match.group(1), match.group(2)
    return f'{HOME}{group}/topic/{topic_id}', group, topic_id


def _parse_block(block: dict, group_name: str, handle: str) -> dict | None:
    """Разобрать текст карточки поста в запись темы."""
    canonical = _canonical(block.get('href'))
    if canonical is None:
        return None
    url, group, topic_id = canonical
    lines = [line.strip() for line in str(block.get('text') or '').splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return None
    date = lines[1] if len(lines) > 1 and _DATE.fullmatch(lines[1]) else None
    body_lines = lines[2:] if date else lines[1:]
    body_lines = [line for line in body_lines if not _NOISE.fullmatch(line)]
    body = '\n'.join(body_lines).strip()[:4000]
    text = '\n'.join(lines)
    title = ' '.join(body_lines[0].split())[:200] if body_lines else group_name
    return {
        'url': url,
        'group': group,
        'handle': handle,
        'native_id': topic_id,
        'author': group_name,
        'published': date,
        'title': title or group_name,
        'body': body,
        'metrics': _metrics(text),
    }


def _group_name(title: str, blocks: list[dict], handle: str) -> str:
    name = ' '.join(str(title or '').split('|')[0].split())
    if name and name.lower() not in ('одноклассники', 'ok'):
        return name[:200]
    for block in blocks:
        lines = [line.strip() for line in str(block.get('text') or '').splitlines() if line.strip()]
        if len(lines) > 1 and _DATE.fullmatch(lines[1]):
            return lines[0][:200]
    return handle


def _parse_page(handle: str, name: str, blocks: list[dict]) -> dict:
    """Оставить блоки основной группы страницы и разобрать посты."""
    valid = [block for block in blocks if isinstance(block, dict) and _canonical(block.get('href'))]
    if not valid:
        return {'handle': handle, 'name': name, 'posts': []}
    primary = Counter(_canonical(block['href'])[1] for block in valid).most_common(1)[0][0]
    posts = []
    for block in valid:
        if _canonical(block['href'])[1] != primary:
            continue
        item = _parse_block(block, name, handle)
        if item is not None:
            posts.append(item)
    return {'handle': handle, 'name': name, 'posts': posts}


def _site_handles(queries: list[str]) -> list[str]:
    """Найти группы OK по ссылкам на сайте бренда."""
    found = []
    domains = [q for q in queries if re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,}', q)][:2]
    pattern = re.compile(r'https?://(?:m\.)?ok\.ru/(group/\d+|[A-Za-z0-9._-]+)', re.I)
    for domain in domains:
        try:
            page = _publisher_bytes(domain, f'https://{domain}/', 5_000_000).decode('utf8', 'replace')
        except (OSError, ValueError, HTTPException):
            continue
        for value in pattern.findall(page):
            value = value.rstrip('.')
            if value.lower().split('/')[0] in _RESERVED or value in found:
                continue
            found.append(value)
    return found


def _saved_handles(db: sqlite3.Connection, key: str) -> list[str]:
    return [row[0] for row in db.execute(
        'SELECT source FROM social_sources WHERE brand=? AND platform=? ORDER BY rowid', (key, 'ok'))]


def _saved_sites(db: sqlite3.Connection, key: str) -> list[str]:
    """Домены бренда из карточек компаний, если таблица карточек уже есть."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cards'").fetchone():
        return []
    sites = []
    for (website,) in db.execute('SELECT DISTINCT website FROM cards WHERE brand=?', (key,)):
        text = str(website or '').strip()
        host = urlsplit(text).hostname if text else None
        if host and host not in sites:
            sites.append(host)
    return sites


def _handles(db: sqlite3.Connection, key: str, queries: list[str],
             groups: list[str] | None, sites: list[str] | None = None) -> list[str]:
    """Собрать до трёх групп: явные, с сайта бренда, сохранённые и похожие на ник."""
    db.execute('''CREATE TABLE IF NOT EXISTS social_sources (
        brand TEXT, platform TEXT, source TEXT, PRIMARY KEY(brand, platform, source))''')
    explicit = [_handle(value) for value in (groups or [])]
    if explicit:
        unique = list(dict.fromkeys(explicit))[:3]
    else:
        domains = [*queries, *(sites or []), *_saved_sites(db, key)]
        candidates = [*_site_handles(domains), *_saved_handles(db, key)]
        candidates += [q for q in queries
                       if re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{2,63}', q)]
        unique = list(dict.fromkeys(_handle(value) for value in candidates))[:3]
    if not unique:
        raise ValueError('OK: не найдена группа бренда; укажите --group или ссылку ok.ru на сайте бренда')
    with db:
        for handle in unique:
            db.execute('INSERT OR IGNORE INTO social_sources VALUES(?,?,?)', (key, 'ok', handle))
    return unique


def _read_pages(context, handles: list[str], scrolls: int) -> list[dict]:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    page = context.pages[0] if context.pages else context.new_page()
    pages = []
    for handle in handles:
        page.goto(_group_url(handle), wait_until='domcontentloaded', timeout=30000)
        try:
            page.wait_for_selector('.feed-w', timeout=8000)
        except PlaywrightTimeoutError:
            pass
        if 'captcha' in page.url.lower():
            raise ValueError(f'OK запросил капчу для группы {handle}')
        for _ in range(max(0, int(scrolls) - 1)):
            page.mouse.wheel(0, 1600)
            page.wait_for_timeout(500)
        raw = page.evaluate(_EXTRACT)
        if not isinstance(raw, dict):
            raise ValueError('Неверный ответ страницы OK')
        if raw.get('missing'):
            raise ValueError(f'Группа OK {handle} не найдена')
        if raw.get('captcha'):
            raise ValueError(f'OK запросил капчу для группы {handle}')
        blocks = [block for block in raw.get('blocks') or [] if isinstance(block, dict)]
        name = _group_name(str(raw.get('title') or ''), blocks, handle)
        parsed = _parse_page(handle, name, blocks)
        if not parsed['posts']:
            raise ValueError(f'OK не вернул публикации группы {handle}')
        pages.append(parsed)
    return pages


def _live_pages(handles: list[str], scrolls: int) -> tuple[list[dict], str]:
    status = profile_status('ok')
    if status['state'] == 'ready':
        pages = run_with_profile('ok', lambda context: _read_pages(context, handles, scrolls))
        return pages, 'browser_profile'
    with tempfile.TemporaryDirectory(prefix='signal-ok-') as folder:
        context, cleanup = _playwright_start(Path(folder), True)
        try:
            pages = _read_pages(context, handles, scrolls)
        finally:
            cleanup()
    return pages, 'public_web'


def discover_ok(db: sqlite3.Connection, brand: str, fixture: dict | None = None,
                *, queries: list[str] | None = None, exclusions: tuple[str, ...] = (),
                groups: list[str] | None = None, sites: list[str] | None = None,
                scrolls: int = 1, topic: str | None = None) -> tuple[int, int]:
    """Сохранить совпавшие посты групп OK; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    scrolls = max(0, min(int(scrolls), 5))
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict) or not isinstance(fixture.get('pages'), list):
            raise ValueError('В фикстуре OK нет списка pages')
        pages = []
        for entry in fixture['pages']:
            if not isinstance(entry, dict):
                continue
            handle = _handle(entry.get('handle') or '')
            blocks = [block for block in entry.get('blocks') or [] if isinstance(block, dict)]
            name = ' '.join(str(entry.get('name') or handle).split())[:200]
            parsed = _parse_page(handle, name, blocks)
            if parsed['posts']:
                pages.append(parsed)
        method = 'fixture'
        provenance = {'platform': 'ok', 'access': 'public_web', 'fixture': True}
    else:
        from playwright.sync_api import Error as PlaywrightError
        handles = _handles(db, key, queries or [brand], groups, sites)
        try:
            pages, method = _live_pages(handles, scrolls)
        except ValueError:
            raise
        except (PlaywrightError, OSError, RuntimeError) as exc:
            raise ValueError(f'OK — {exc}') from None
        provenance = {'platform': 'ok', 'access': method, 'engine': 'playwright'}
    if not pages:
        raise ValueError('OK не вернул публикации')
    sources = mentions = scanned = 0
    for entry in pages:
        for item in entry['posts']:
            scanned += 1
            if not any(_matches(pattern, f"{item['title']}\n{item['body']}", exclusions)
                       for pattern in patterns):
                continue
            if db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?',
                          (key, item['url'])).fetchone():
                continue
            domain = f"ok:{item['handle']}"
            source_added = db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                                      (domain, item['author'])).rowcount
            save_record(
                db, key, item['url'], domain, title=item['title'],
                published=item['published'], kind='post', native_id=item['native_id'],
                author=item['author'], body=item['body'], metrics=item['metrics'],
                source_method=method,
                provenance={**provenance, 'group': item['group']},
            )
            sources += int(source_added)
            mentions += 1
    logging.getLogger('ok').info('ok.completed', extra={
        'groups': len(pages), 'scanned': scanned, 'new_sources': sources,
        'new_mentions': mentions, 'failed': False,
    })
    return sources, mentions


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brand')
    parser.add_argument('--group', action='append', default=[], help='Группа OK или ссылка ok.ru')
    parser.add_argument('--site', action='append', default=[], help='Сайт бренда для поиска ссылки на OK')
    parser.add_argument('--alias', action='append', default=[])
    parser.add_argument('--exclude', action='append', default=[])
    parser.add_argument('--fixture', type=Path, help='JSON-фикстура вместо браузера')
    parser.add_argument('--scrolls', type=int, default=1)
    parser.add_argument('--db', default='discovery.sqlite3')
    args = parser.parse_args()
    queries = [args.brand, *args.alias]
    fixture = None
    if args.fixture:
        fixture = json.loads(args.fixture.read_text(encoding='utf-8'))
    try:
        with closing(sqlite3.connect(args.db)) as db:
            sources, mentions = discover_ok(
                db, args.brand, fixture, queries=queries,
                exclusions=tuple(args.exclude), groups=args.group, sites=args.site,
                scrolls=args.scrolls)
        print(f'ok.completed new_sources={sources} new_mentions={mentions}')
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    _main()
