# <anchor7 module="yell" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="yell.reviews"
#          summary="Collect public Yell company reviews for a brand through a browser session or offline fixture.">
#   <invariant id="INV-DISC-068" requirement="REQ-DISC-064" checks="EXP-DISC-064"
#              accepts="discover_yell" proof="log" logs="yell.completed">EXP-DISC-064 Yell company search saves matching reviews once with company, author, rating, date, title, body, native id, canonical company URL and provenance, skips excluded text and unrelated companies, bounds companies and reviews, reports blocked or empty pages explicitly, supports an offline fixture and uses a ready Yell profile</invariant>
# </anchor7>
"""Публичные отзывы Yell по бренду через браузер или офлайн-фикстуру.

Поиск выполняется по городу (по умолчанию Москва, переопределяется
``YELL_CITY``). Отзывы читаются со страниц компаний; вход не требуется.
"""

import hashlib
import logging
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit

from src.browser_profiles import _playwright_start, profile_status, run_with_profile
from src.discovery import _matches, _query, _schema
from src.records import save_record

BASE = 'https://www.yell.ru'
_COMPANY = re.compile(r'^https://www\.yell\.ru/([a-z-]+)/com/([A-Za-z0-9_-]+)_(\d+)/reviews/$')
_DATE = re.compile(
    r'^(?:\d{1,2}\s+[а-яё]+\s+\d{4}(?:\s+\d{1,2}:\d{2})?|\d+\s+(?:год|года|лет|месяц|месяца|месяцев|'
    r'день|дня|дней|час|часа|часов|минуту|минуты|минут)[а-я]*\s+назад|сегодня|вчера)$', re.I)
_NOISE = re.compile(
    r'^(?:Показать полностью|Полезно(?:\s*\(\d+\))?|Ответить|Поделиться|Нравится|'
    r'Пожаловаться|Ещё|\d+)$', re.I)
_RATING = re.compile(r'^([1-5](?:[.,]\d)?)$')

_EXTRACT_SEARCH = r'''() => {
  const companies = new Map();
  for (const anchor of document.querySelectorAll('a[href]')) {
    let parsed;
    try { parsed = new URL(anchor.href, location.href); } catch { continue; }
    if (parsed.hostname !== 'www.yell.ru') continue;
    if (!/^\/[a-z-]+\/com\/[A-Za-z0-9_-]+_\d+\/reviews\/$/.test(parsed.pathname)) continue;
    const text = (anchor.innerText || '').replace(/\s+/g, ' ').trim();
    const previous = companies.get(parsed.pathname);
    if (!previous || (!previous.title && text)) {
      companies.set(parsed.pathname, {href: parsed.pathname, title: text.slice(0, 120)});
    }
  }
  const body = document.body.innerText || '';
  return {title: document.title, companies: [...companies.values()],
          blocked: /доступ ограничен|заблокирован/i.test(body),
          captcha: /подтвердите, что вы не робот/i.test(body)};
}'''

_EXTRACT_REVIEWS = r'''() => {
  const blocks = [];
  for (const node of document.querySelectorAll('.reviews__item')) {
    const text = (node.innerText || '').trim();
    if (text.length < 40) continue;
    const rating = node.querySelector('.rating__value');
    const date = node.querySelector('.reviews__item-added');
    blocks.push({
      text: text.slice(0, 4000),
      rating: rating ? (rating.innerText || '').trim() : '',
      date: date ? (date.getAttribute('datetime') || (date.innerText || '').trim()) : '',
    });
  }
  const heading = document.querySelector('h1');
  const body = document.body.innerText || '';
  return {
    name: heading ? (heading.innerText || '').trim().slice(0, 200) : '',
    blocks: blocks,
    blocked: /доступ ограничен|заблокирован/i.test(body),
    captcha: /подтвердите, что вы не робот/i.test(body),
  };
}'''


def _city() -> str:
    city = os.getenv('YELL_CITY', 'moscow').strip().lower() or 'moscow'
    if not re.fullmatch(r'[a-z-]{2,40}', city):
        raise ValueError(f'Недопустимый город Yell: {city!r}')
    return city


def _company(value: object) -> str:
    text = str(value or '').strip()
    if text.startswith('/'):
        text = BASE + text
    parsed = urlsplit(text)
    if parsed.netloc and parsed.netloc not in ('www.yell.ru', 'yell.ru'):
        return ''
    canonical = f'https://www.yell.ru{parsed.path.rstrip("/")}/'
    return canonical if _COMPANY.fullmatch(canonical) else ''


def _native_id(author: str, date: str | None, body: str) -> str:
    digest = hashlib.sha1(f'{author}|{date or ""}|{body}'.encode('utf-8')).hexdigest()
    return digest[:16]


def _rating(value: object) -> float | None:
    match = re.search(r'\d(?:[.,]\d)?', str(value or ''))
    if not match:
        return None
    try:
        number = float(match.group(0).replace(',', '.'))
    except ValueError:
        return None
    return number if 0 <= number <= 5 else None


def _parse_review(block: dict, company_url: str, company_name: str) -> dict | None:
    lines = [line.strip() for line in str(block.get('text') or '').splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return None
    author = lines[0]
    rating = _rating(block.get('rating'))
    date = ' '.join(str(block.get('date') or '').split()) or None
    body_lines = []
    for index, line in enumerate(lines[1:], 1):
        next_line = lines[index + 1] if index + 1 < len(lines) else ''
        if _RATING.fullmatch(line) and _DATE.fullmatch(next_line):
            if rating is None:
                rating = float(line.replace(',', '.'))
            continue
        if _NOISE.fullmatch(line):
            continue
        if _DATE.fullmatch(line):
            date = date or line
            continue
        body_lines.append(line)
    body = '\n'.join(body_lines).strip()[:4000]
    if not body:
        return None
    native_id = _native_id(author, date, body)
    return {
        'url': f'{company_url}#review-{native_id}',
        'native_id': native_id,
        'company': company_url,
        'company_name': company_name,
        'author': author[:200],
        'rating': rating,
        'published': date,
        'title': ' '.join(body_lines[0].split())[:200],
        'body': body,
    }


def _read_company(page, company_url: str, max_reviews: int, scrolls: int) -> tuple[str, list[dict]]:
    page.goto(company_url, wait_until='domcontentloaded', timeout=30000)
    try:
        page.wait_for_selector('.reviews__item', timeout=8000)
    except Exception:
        pass
    for _ in range(max(0, int(scrolls) - 1)):
        page.mouse.wheel(0, 1800)
        page.wait_for_timeout(600)
    raw = page.evaluate(_EXTRACT_REVIEWS)
    if not isinstance(raw, dict):
        raise ValueError('Неверный ответ страницы Yell')
    if raw.get('captcha'):
        raise ValueError('Yell запросил капчу')
    if raw.get('blocked'):
        raise ValueError('Yell ограничил доступ')
    blocks = [block for block in raw.get('blocks') or [] if isinstance(block, dict)][:max_reviews]
    if not blocks:
        raise ValueError(f'Yell не вернул отзывы компании {company_url}')
    name = ' '.join(str(raw.get('name') or '').split()) or company_url
    return name, blocks


def _collect(context, query: str, max_companies: int, max_reviews: int,
             scrolls: int) -> list[dict]:
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(f'{BASE}/{_city()}/top/?text={quote(query, safe="")}',
              wait_until='domcontentloaded', timeout=30000)
    page.wait_for_timeout(800)
    search = page.evaluate(_EXTRACT_SEARCH)
    if not isinstance(search, dict):
        raise ValueError('Неверный ответ поиска Yell')
    if search.get('captcha'):
        raise ValueError('Yell запросил капчу')
    if search.get('blocked'):
        raise ValueError('Yell ограничил доступ')
    companies = [row for row in search.get('companies') or [] if isinstance(row, dict)]
    companies = companies[:max_companies]
    if not companies:
        raise ValueError('Yell не вернул компании для бренда')
    items = []
    for company in companies:
        company_url = _company(company.get('href'))
        if not company_url:
            continue
        name, blocks = _read_company(page, company_url, max_reviews, scrolls)
        for block in blocks:
            parsed = _parse_review(block, company_url, name)
            if parsed is not None:
                items.append(parsed)
    return items


def _live(query: str, max_companies: int, max_reviews: int,
          scrolls: int) -> tuple[list[dict], str]:
    status = profile_status('yell')
    if status['state'] == 'ready':
        items = run_with_profile(
            'yell', lambda context: _collect(context, query, max_companies, max_reviews, scrolls))
        return items, 'browser_profile'
    with tempfile.TemporaryDirectory(prefix='signal-yell-') as folder:
        context, cleanup = _playwright_start(Path(folder), True)
        try:
            items = _collect(context, query, max_companies, max_reviews, scrolls)
        finally:
            cleanup()
    return items, 'public_web'


def discover_yell(db: sqlite3.Connection, brand: str, fixture: dict | None = None,
                  *, queries: list[str] | None = None, exclusions: tuple[str, ...] = (),
                  max_companies: int = 3, max_reviews: int = 20, scrolls: int = 2,
                  topic: str | None = None) -> tuple[int, int]:
    """Сохранить совпавшие отзывы Yell; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    max_companies = max(1, min(int(max_companies), 5))
    max_reviews = max(1, min(int(max_reviews), 50))
    scrolls = max(1, min(int(scrolls), 5))
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict) or not isinstance(fixture.get('items'), list):
            raise ValueError('В фикстуре Yell нет списка items')
        items = []
        for block in fixture['items']:
            if not isinstance(block, dict):
                continue
            company = _company(block.get('company'))
            if not company:
                continue
            parsed = _parse_review(block, company,
                                   ' '.join(str(block.get('company_name') or 'Yell').split())[:200])
            if parsed is not None:
                items.append(parsed)
        method = 'fixture'
        provenance = {'platform': 'yell', 'access': 'public_web', 'fixture': True}
    else:
        query = (queries or [brand])[0]
        try:
            items, method = _live(query, max_companies, max_reviews, scrolls)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f'Yell — {exc}') from None
        provenance = {'platform': 'yell', 'access': method, 'engine': 'playwright',
                      'query': query}
    if not items:
        raise ValueError('Yell не вернул отзывы')
    sources = mentions = scanned = 0
    for item in items:
        scanned += 1
        if not any(_matches(pattern, f"{item['company_name']}\n{item['body']}", exclusions)
                   for pattern in patterns):
            continue
        if db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?',
                      (key, item['url'])).fetchone():
            continue
        match = _COMPANY.fullmatch(item['company'])
        company_id = match.group(3) if match else item['company']
        domain = f'yell:{company_id}'
        source_added = db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                                  (domain, item['company_name'])).rowcount
        save_record(
            db, key, item['url'], domain, title=item['title'],
            published=item['published'], kind='review', native_id=item['native_id'],
            author=item['author'], body=item['body'], rating=item['rating'],
            source_method=method,
            provenance={**provenance, 'company': item['company']},
        )
        sources += int(source_added)
        mentions += 1
    logging.getLogger('yell').info('yell.completed', extra={
        'scanned': scanned, 'new_sources': sources, 'new_mentions': mentions, 'failed': False,
    })
    return sources, mentions
