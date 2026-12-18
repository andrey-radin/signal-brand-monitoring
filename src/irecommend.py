# <anchor7 module="irecommend" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="irecommend.reviews"
#          summary="Collect public IRecommend review teasers for a brand through a browser session or offline fixture.">
#   <invariant id="INV-DISC-063" requirement="REQ-DISC-059" checks="EXP-DISC-059"
#              accepts="discover_irecommend" proof="log" logs="irecommend.completed">EXP-DISC-059 IRecommend search saves matching review teasers once with product, author, rating, date, title, body, native id, canonical URL and provenance, skips excluded text and duplicates, bounds products and reviews, reports blocked or empty pages explicitly, supports an offline fixture and uses a ready IRecommend profile</invariant>
# </anchor7>
"""Публичные отзывы IRecommend по бренду через браузер или офлайн-фикстуру."""

import logging
import re
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit

from src.browser_profiles import _playwright_start, profile_status, run_with_profile
from src.discovery import _matches, _query, _schema
from src.records import save_record

SEARCH = 'https://irecommend.ru/srch?query='
_URL = re.compile(r'^https://irecommend\.ru/content/[A-Za-z0-9_-]+$')
_DATE = re.compile(r'\b\d{2}\.\d{2}\.\d{4}\b')

_EXTRACT_SEARCH = r'''() => {
  const products = new Map();
  for (const anchor of document.querySelectorAll('a[href]')) {
    let parsed;
    try { parsed = new URL(anchor.href, location.href); } catch { continue; }
    if (parsed.hostname !== 'irecommend.ru') continue;
    if (!/^\/content\/[A-Za-z0-9_-]+$/.test(parsed.pathname)) continue;
    let text = (anchor.innerText || '').replace(/\s+/g, ' ').trim();
    if (!text) {
      const card = anchor.closest('[class*="teaser"], [class*="item"], li, div');
      text = card ? (card.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 200) : '';
    }
    const previous = products.get(parsed.pathname);
    if (!previous || (!previous.title && text)) {
      products.set(parsed.pathname, {href: parsed.pathname, title: text.slice(0, 200)});
    }
  }
  const body = document.body.innerText || '';
  return {title: document.title, products: [...products.values()],
          blocked: /доступ ограничен|заблокирован/i.test(body),
          captcha: /подтвердите, что вы не робот/i.test(body)};
}'''

_EXTRACT_CARDS = r'''() => {
  const cards = [];
  for (const node of document.querySelectorAll('.smTeaser')) {
    const link = node.querySelector('a[href^="/content/"]');
    if (!link) continue;
    let parsed;
    try { parsed = new URL(link.href, location.href); } catch { continue; }
    if (!/^\/content\/[A-Za-z0-9_-]+$/.test(parsed.pathname)) continue;
    const users = [...node.querySelectorAll('a[href^="/users/"]')];
    let authorText = '';
    for (const user of users) {
      const text = (user.innerText || '').trim();
      if (text) { authorText = text; break; }
    }
    if (!authorText) {
      authorText = (node.innerText || '').split('\n').map((line) => line.trim()).find(Boolean) || '';
    }
    const title = node.querySelector('.reviewTitle') ||
      node.querySelector('a.reviewTextSnippet');
    const teaser = node.querySelector('.reviewTeaserText');
    cards.push({
      href: parsed.pathname,
      author: authorText,
      title: title ? (title.innerText || '').trim() : '',
      teaser: teaser ? (teaser.innerText || '').trim() : '',
      text: (node.innerText || '').slice(0, 4000),
    });
  }
  const unique = new Map();
  for (const card of cards) {
    if (!unique.has(card.href)) unique.set(card.href, card);
  }
  return [...unique.values()];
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
        if parsed.scheme != 'https' or parsed.netloc != 'irecommend.ru':
            return ''
    canonical = f'https://irecommend.ru{parsed.path.rstrip("/")}'
    return canonical if _URL.fullmatch(canonical) else ''


def _product(value: object) -> str:
    text = str(value or '').strip()
    parsed = urlsplit(text)
    if parsed.netloc and parsed.netloc not in ('irecommend.ru', 'www.irecommend.ru'):
        return ''
    path = parsed.path if parsed.path else text
    canonical = f'https://irecommend.ru{path.rstrip("/")}'
    return canonical if _URL.fullmatch(canonical) else ''


def _rating(text: str, date: str | None) -> float | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if date and date in lines:
        index = lines.index(date)
        for line in lines[index + 1:index + 3]:
            if re.fullmatch(r'[1-5](?:[.,]\d)?', line):
                return float(line.replace(',', '.'))
    return None


def _item(block: dict) -> dict | None:
    url = _canonical_url(block.get('href'))
    if not url:
        return None
    text = str(block.get('text') or '')
    date_match = _DATE.search(text)
    date = date_match.group(0) if date_match else None
    title = ' '.join(str(block.get('title') or '').split())[:300]
    teaser = ' '.join(str(block.get('teaser') or '').split())[:4000]
    product = _product(block.get('product')) or 'https://irecommend.ru/content/unknown'
    return {
        'url': url,
        'native_id': url.rsplit('/', 1)[-1],
        'product': product,
        'product_name': ' '.join(str(block.get('product_name') or 'IRecommend').split())[:200],
        'author': ' '.join(str(block.get('author') or 'IRecommend').split())[:200] or 'IRecommend',
        'rating': _rating(text, date),
        'published': date,
        'title': title or (teaser[:200] if teaser else 'Отзыв IRecommend'),
        'body': teaser or text.strip()[:4000],
    }


def _collect(context, query: str, max_products: int, max_reviews: int) -> list[dict]:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(SEARCH + quote(query, safe=''), wait_until='domcontentloaded', timeout=30000)
    try:
        page.wait_for_selector('a[href^="/content/"]', timeout=8000)
    except PlaywrightTimeoutError:
        pass
    search = page.evaluate(_EXTRACT_SEARCH)
    if not isinstance(search, dict):
        raise ValueError('Неверный ответ поиска IRecommend')
    if search.get('captcha'):
        raise ValueError('IRecommend запросил капчу')
    if search.get('blocked'):
        raise ValueError('IRecommend ограничил доступ')
    products = [row for row in search.get('products') or [] if isinstance(row, dict)][:max_products]
    if not products:
        raise ValueError('IRecommend не вернул товары для бренда')
    items = []
    for product in products:
        product_url = _product(product.get('href'))
        if not product_url:
            continue
        page.goto(product_url, wait_until='domcontentloaded', timeout=30000)
        try:
            page.wait_for_selector('.smTeaser', timeout=8000)
        except PlaywrightTimeoutError:
            pass
        cards = page.evaluate(_EXTRACT_CARDS) or []
        for card in cards[:max_reviews]:
            if not isinstance(card, dict):
                continue
            items.append({'product': product_url,
                          'product_name': product.get('title') or 'IRecommend', **card})
    return items


def _live(query: str, max_products: int, max_reviews: int) -> tuple[list[dict], str]:
    status = profile_status('irecommend')
    if status['state'] == 'ready':
        items = run_with_profile(
            'irecommend', lambda context: _collect(context, query, max_products, max_reviews))
        return items, 'browser_profile'
    with tempfile.TemporaryDirectory(prefix='signal-irecommend-') as folder:
        context, cleanup = _playwright_start(Path(folder), True)
        try:
            items = _collect(context, query, max_products, max_reviews)
        finally:
            cleanup()
    return items, 'public_web'


def discover_irecommend(db: sqlite3.Connection, brand: str, fixture: dict | None = None,
                        *, queries: list[str] | None = None, exclusions: tuple[str, ...] = (),
                        max_products: int = 3, max_reviews: int = 5,
                        topic: str | None = None) -> tuple[int, int]:
    """Сохранить совпавшие отзывы IRecommend; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    max_products = max(1, min(int(max_products), 5))
    max_reviews = max(1, min(int(max_reviews), 10))
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict) or not isinstance(fixture.get('items'), list):
            raise ValueError('В фикстуре IRecommend нет списка items')
        raw = fixture['items']
        method = 'fixture'
        provenance = {'platform': 'irecommend', 'access': 'public_web', 'fixture': True}
    else:
        from playwright.sync_api import Error as PlaywrightError
        query = (queries or [brand])[0]
        try:
            raw, method = _live(query, max_products, max_reviews)
        except ValueError:
            raise
        except (PlaywrightError, OSError, RuntimeError) as exc:
            raise ValueError(f'IRecommend — {exc}') from None
        provenance = {'platform': 'irecommend', 'access': method, 'engine': 'playwright',
                      'query': query}
    items = [entry for block in raw if isinstance(block, dict)
             if (entry := _item(block)) is not None]
    if not items:
        raise ValueError('IRecommend не вернул отзывы')
    sources = mentions = scanned = 0
    for item in items:
        scanned += 1
        if not any(_matches(pattern, f"{item['title']}\n{item['body']}", exclusions)
                   for pattern in patterns):
            continue
        if db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?',
                      (key, item['url'])).fetchone():
            continue
        domain = f"irecommend:{item['product'].rstrip('/').rsplit('/', 1)[-1]}"
        source_added = db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                                  (domain, item['product_name'])).rowcount
        save_record(
            db, key, item['url'], domain, title=item['title'],
            published=item['published'], kind='review', native_id=item['native_id'],
            author=item['author'], body=item['body'], rating=item['rating'],
            source_method=method,
            provenance={**provenance, 'product': item['product']},
        )
        sources += int(source_added)
        mentions += 1
    logging.getLogger('irecommend').info('irecommend.completed', extra={
        'scanned': scanned, 'new_sources': sources, 'new_mentions': mentions, 'failed': False,
    })
    return sources, mentions


def _main() -> None:
    import argparse
    import json
    from contextlib import closing
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brand')
    parser.add_argument('--alias', action='append', default=[])
    parser.add_argument('--exclude', action='append', default=[])
    parser.add_argument('--fixture', type=Path)
    parser.add_argument('--db', default='discovery.sqlite3')
    args = parser.parse_args()
    fixture = json.loads(args.fixture.read_text(encoding='utf-8')) if args.fixture else None
    try:
        with closing(sqlite3.connect(args.db)) as db:
            sources, mentions = discover_irecommend(
                db, args.brand, fixture, queries=[args.brand, *args.alias],
                exclusions=tuple(args.exclude))
        print(f'irecommend.completed new_sources={sources} new_mentions={mentions}')
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    _main()
