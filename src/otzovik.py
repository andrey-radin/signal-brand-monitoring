# <anchor7 module="otzovik" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="otzovik.reviews"
#          summary="Collect public Otzovik reviews for a brand through a browser session or offline fixture.">
#   <invariant id="INV-DISC-062" requirement="REQ-DISC-058" checks="EXP-DISC-058"
#              accepts="discover_otzovik" proof="log" logs="otzovik.completed">EXP-DISC-058 Otzovik search saves matching reviews once with product, author, rating, date, title, body, native id, canonical URL and provenance, skips excluded text and duplicates, bounds products and reviews, reports blocked or empty pages explicitly, supports an offline fixture and uses a ready Otzovik profile</invariant>
# </anchor7>
"""Публичные отзывы Отзовика по бренду через браузер или офлайн-фикстуру."""

import logging
import re
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit

from src.browser_profiles import _playwright_start, profile_status, run_with_profile
from src.discovery import _matches, _query, _schema
from src.records import save_record

SEARCH = 'https://otzovik.com/?search_text='
_URL = re.compile(r'^https://otzovik\.com/review_\d+\.html$')
_PRODUCT = re.compile(r'^https://otzovik\.com/reviews/[A-Za-z0-9_+%-]+/$')

_EXTRACT_SEARCH = r'''() => {
  const products = new Map();
  for (const anchor of document.querySelectorAll('a[href]')) {
    let parsed;
    try { parsed = new URL(anchor.href, location.href); } catch { continue; }
    if (parsed.hostname !== 'otzovik.com') continue;
    if (!/^\/reviews\/[A-Za-z0-9_+%-]+\/$/.test(parsed.pathname)) continue;
    let text = (anchor.innerText || '').replace(/\s+/g, ' ').trim();
    if (!text) {
      const card = anchor.closest('[class*="item"], [class*="card"], li, div');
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

_EXTRACT_LINKS = r'''() => {
  const links = [];
  const seen = new Set();
  for (const anchor of document.querySelectorAll('a[href]')) {
    let parsed;
    try { parsed = new URL(anchor.href, location.href); } catch { continue; }
    if (parsed.hostname !== 'otzovik.com') continue;
    if (!/^\/review_\d+\.html$/.test(parsed.pathname)) continue;
    if (seen.has(parsed.pathname)) continue;
    seen.add(parsed.pathname);
    links.push(parsed.pathname);
  }
  return links;
}'''

_EXTRACT_REVIEW = r'''() => {
  const read = (selector) => {
    const node = document.querySelector(selector);
    return node ? (node.innerText || '').trim() : '';
  };
  const header = document.querySelector('.review-header');
  return {
    title: read('span.summary'),
    author: header ? (header.innerText || '').split('\n')[0].trim() : read('.fn.name'),
    rating: read('.rating-wrap .rating-score') || read('.rating-score'),
    date: read('span.review-postdate'),
    pros: read('.review-plus'),
    cons: read('.review-minus'),
    text: read('.review-body'),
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
        if parsed.scheme != 'https' or parsed.netloc != 'otzovik.com':
            return ''
    canonical = f'https://otzovik.com{parsed.path.rstrip("/")}'
    return canonical if _URL.fullmatch(canonical) else ''


def _product(value: object) -> str:
    text = str(value or '').strip()
    parsed = urlsplit(text)
    if parsed.netloc and parsed.netloc != 'otzovik.com':
        return ''
    path = parsed.path if parsed.path else text
    canonical = f'https://otzovik.com{path.rstrip("/")}/'
    return canonical if _PRODUCT.fullmatch(canonical) else ''


def _rating(value: object) -> float | None:
    match = re.search(r'\d+(?:[.,]\d+)?', str(value or ''))
    if not match:
        return None
    try:
        return float(match.group(0).replace(',', '.'))
    except ValueError:
        return None


def _item(block: dict) -> dict | None:
    url = _canonical_url(block.get('href'))
    if not url:
        return None
    product = _product(block.get('product')) or 'https://otzovik.com/reviews/unknown/'
    text = str(block.get('text') or '').strip()
    title = ' '.join(str(block.get('title') or '').split())[:300]
    body = text[:4000]
    return {
        'url': url,
        'native_id': re.search(r'review_(\d+)', url).group(1),
        'product': product,
        'product_name': ' '.join(str(block.get('product_name') or 'Отзовик').split())[:200],
        'author': ' '.join(str(block.get('author') or 'Отзовик').split())[:200] or 'Отзовик',
        'rating': _rating(block.get('rating')),
        'published': ' '.join(str(block.get('date') or '').split())[:120] or None,
        'title': title or (body.splitlines()[0][:200] if body else 'Отзыв Отзовика'),
        'body': body,
        'pros': str(block.get('pros') or '')[:500],
        'cons': str(block.get('cons') or '')[:500],
    }


def _open(context, url: str):
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(url, wait_until='domcontentloaded', timeout=30000)
    return page


def _collect(context, queries: list[str], max_products: int, max_reviews: int) -> list[dict]:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    products = []
    for query in queries[:3]:
        page = _open(context, SEARCH + quote(query, safe=''))
        try:
            page.wait_for_selector('a[href^="/reviews/"]', timeout=8000)
        except PlaywrightTimeoutError:
            pass
        page.wait_for_timeout(300)
        search = page.evaluate(_EXTRACT_SEARCH)
        if not isinstance(search, dict):
            raise ValueError('Неверный ответ поиска Отзовика')
        if search.get('captcha'):
            raise ValueError('Отзовик запросил капчу')
        if search.get('blocked'):
            raise ValueError('Отзовик ограничил доступ')
        products = [row for row in search.get('products') or [] if isinstance(row, dict)][:max_products]
        if products:
            break
    if not products:
        raise ValueError('Отзовик не вернул товары для бренда')
    items = []
    for product in products:
        product_url = _product(product.get('href'))
        if not product_url:
            continue
        page = _open(context, product_url)
        page.wait_for_timeout(500)
        links = page.evaluate(_EXTRACT_LINKS) or []
        for link in links[:max_reviews]:
            url = _canonical_url(link)
            if not url:
                continue
            review_page = _open(context, url)
            try:
                review_page.wait_for_selector('.review-body', timeout=8000)
            except PlaywrightTimeoutError:
                pass
            review_page.wait_for_timeout(200)
            review = review_page.evaluate(_EXTRACT_REVIEW)
            if not isinstance(review, dict):
                continue
            items.append({'href': url, 'product': product_url,
                          'product_name': product.get('title') or 'Отзовик', **review})
    return items


def _live(queries: list[str], max_products: int,
          max_reviews: int) -> tuple[list[dict], str]:
    status = profile_status('otzovik')
    if status['state'] == 'ready':
        items = run_with_profile(
            'otzovik', lambda context: _collect(context, queries, max_products, max_reviews))
        return items, 'browser_profile'
    with tempfile.TemporaryDirectory(prefix='signal-otzovik-') as folder:
        context, cleanup = _playwright_start(Path(folder), True)
        try:
            items = _collect(context, queries, max_products, max_reviews)
        finally:
            cleanup()
    return items, 'public_web'


def discover_otzovik(db: sqlite3.Connection, brand: str, fixture: dict | None = None,
                     *, queries: list[str] | None = None, exclusions: tuple[str, ...] = (),
                     max_products: int = 3, max_reviews: int = 3,
                     topic: str | None = None) -> tuple[int, int]:
    """Сохранить совпавшие отзывы Отзовика; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    patterns = [_query(term)[1] for term in (queries or [brand])]
    max_products = max(1, min(int(max_products), 5))
    max_reviews = max(1, min(int(max_reviews), 10))
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict) or not isinstance(fixture.get('items'), list):
            raise ValueError('В фикстуре Отзовика нет списка items')
        raw = fixture['items']
        method = 'fixture'
        provenance = {'platform': 'otzovik', 'access': 'public_web', 'fixture': True}
    else:
        from playwright.sync_api import Error as PlaywrightError
        query = (queries or [brand])[0]
        try:
            raw, method = _live(queries or [brand], max_products, max_reviews)
        except ValueError:
            raise
        except (PlaywrightError, OSError, RuntimeError) as exc:
            raise ValueError(f'Отзовик — {exc}') from None
        provenance = {'platform': 'otzovik', 'access': method, 'engine': 'playwright',
                      'query': query}
    items = [entry for block in raw if isinstance(block, dict)
             if (entry := _item(block)) is not None]
    if not items:
        raise ValueError('Отзовик не вернул отзывы')
    sources = mentions = scanned = 0
    for item in items:
        scanned += 1
        text = f"{item['title']}\n{item['body']}\n{item['pros']}\n{item['cons']}"
        if not any(_matches(pattern, text, exclusions) for pattern in patterns):
            continue
        if db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?',
                      (key, item['url'])).fetchone():
            continue
        domain = f"otzovik:{item['product'].rstrip('/').rsplit('/', 1)[-1]}"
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
    logging.getLogger('otzovik').info('otzovik.completed', extra={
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
            sources, mentions = discover_otzovik(
                db, args.brand, fixture, queries=[args.brand, *args.alias],
                exclusions=tuple(args.exclude))
        print(f'otzovik.completed new_sources={sources} new_mentions={mentions}')
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    _main()
