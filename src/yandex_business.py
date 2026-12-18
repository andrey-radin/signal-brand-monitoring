# <anchor7 module="yandex_business" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="yandex.business"
#          summary="Read the Yandex Business review inbox and publish replies through a ready browser profile.">
#   <invariant id="INV-DISC-067" requirement="REQ-DISC-063" checks="EXP-DISC-063"
#              accepts="collect_business_reviews, publish_business_reply" proof="log" logs="yandex.replied">EXP-DISC-063 Business reviews are saved once with author, date, rating, body, native id, canonical URL and provenance, replies require confirmation, a ready profile and an existing mention, publish once through an injected replier or the browser, mark the record with a timestamp and published provenance, refuse repeats and invalid input, and report unavailable or failed publication explicitly</invariant>
# </anchor7>
"""Ответы на отзывы Яндекс.Карт через кабинет Яндекс Бизнеса.

Живой сбор и публикация выполняются только в готовом браузерном профиле
``yandex_business``: без него модуль возвращает явную ошибку. Публичная
страница отзывов и селекторы кабинета могут меняться, поэтому адрес кабинета
настраивается переменной ``YANDEX_BUSINESS_URL``, а неудачная публикация
никогда не помечается успешной.
"""

import argparse
import json
import logging
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from src.browser_profiles import profile_status, run_with_profile
from src.discovery import _query, _schema
from src.records import get_record, init_records, save_record

INBOX_URL = 'https://business.yandex.ru/sprav/reviews/'
_URL = re.compile(r'^https://(?:www\.)?yandex\.ru/[^\s]*(?:review|otzyv)[^\s]*$', re.I)
_DATE = re.compile(
    r'^(?:сегодня|вчера|\d{1,2}[.\s][а-яё0-9]+[.\s]\d{2,4}|\d{1,2}\s+[а-яё]+\s+\d{4}|'
    r'\d{4}-\d{2}-\d{2})$', re.I)
_RATING = re.compile(r'^([1-5](?:[.,]\d)?)(?:\s*(?:из\s*5|/5|звезд\w*))?$', re.I)
_LIMIT = 50
REPLY_LIMIT = 2000

_EXTRACT = r'''() => {
  const items = [];
  const seen = new Set();
  const nodes = document.querySelectorAll(
    '[data-qa*="review"], [class*="review-item"], [class*="reviewItem"], article');
  for (const node of nodes) {
    const text = (node.innerText || '').trim();
    if (text.length < 40) continue;
    let url = '';
    for (const anchor of node.querySelectorAll('a[href]')) {
      const href = anchor.href || '';
      if (/review|otzyv|feedback/i.test(href)) { url = href; break; }
    }
    const key = url || text.slice(0, 120);
    if (seen.has(key)) continue;
    seen.add(key);
    const ratingNode = node.querySelector(
      '[class*="rating"], [data-qa*="rating"], [aria-label*="звезд"]');
    items.push({
      url: url,
      rating: ratingNode ? (ratingNode.innerText || ratingNode.getAttribute('aria-label') || '').trim().slice(0, 30) : '',
      text: text.slice(0, 4000),
    });
    if (items.length >= 100) break;
  }
  const body = document.body.innerText || '';
  return {
    title: document.title,
    url: location.href,
    login: /войти|вход в аккаунт|sign in/i.test(body) && items.length === 0,
    captcha: /подтвердите, что вы не робот|captcha/i.test(body),
    items: items,
  };
}'''


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _profile_ready() -> None:
    status = profile_status('yandex_business')
    if status['state'] != 'ready':
        raise ValueError(
            'Яндекс Бизнес: требуется вход в браузерный профиль yandex_business; '
            'откройте раздел «Подключения» и выполните вход')


def _rating(value: object) -> float | None:
    match = re.search(r'\d(?:[.,]\d)?', str(value or ''))
    if not match:
        return None
    try:
        number = float(match.group(0).replace(',', '.'))
    except ValueError:
        return None
    return number if 0 <= number <= 5 else None


def _parse_item(block: dict) -> dict | None:
    url = str(block.get('url') or '').strip()
    if not _URL.fullmatch(url):
        return None
    noise = {'Ответить', 'Нравится', 'Пожаловаться', 'Ещё', 'Показать полностью'}
    lines = [line.strip() for line in str(block.get('text') or '').splitlines()]
    lines = [line for line in lines if line and line not in noise]
    date_index = next((index for index, line in enumerate(lines) if _DATE.fullmatch(line)), None)
    if date_index is not None:
        author = lines[date_index - 1] if date_index > 0 else 'Яндекс.Карты'
        body_lines = lines[date_index + 1:]
        published = lines[date_index]
    else:
        published = None
        author = next((line for line in lines if len(line) <= 120 and ' ' in line),
                      'Яндекс.Карты')
        body_lines = lines
    rating = _rating(block.get('rating'))
    if rating is None:
        rating = next((_rating(line) for line in lines if _RATING.fullmatch(line)), None)
    title = ' '.join(body_lines[0].split())[:200] if body_lines else 'Отзыв Яндекс.Карт'
    return {
        'url': url,
        'native_id': url.split('reviewId=')[-1].split('&')[0][:100] if 'reviewId=' in url
                     else url.rstrip('/').rsplit('/', 1)[-1][:100],
        'title': title,
        'author': ' '.join(author.split())[:200] or 'Яндекс.Карты',
        'published': published,
        'rating': rating,
        'body': '\n'.join(body_lines)[:4000],
    }


def _read_inbox(context) -> list[dict]:
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(INBOX_URL, wait_until='domcontentloaded', timeout=30000)
    try:
        page.wait_for_selector('[data-qa*="review"], [class*="review"]', timeout=10000)
    except Exception:
        pass
    page.wait_for_timeout(500)
    raw = page.evaluate(_EXTRACT)
    if not isinstance(raw, dict):
        raise ValueError('Неверный ответ кабинета Яндекс Бизнеса')
    if raw.get('captcha'):
        raise ValueError('Яндекс Бизнес запросил капчу')
    if raw.get('login'):
        raise ValueError('Сессия Яндекс Бизнеса истекла — войдите заново в «Подключениях»')
    items = [block for block in raw.get('items') or [] if isinstance(block, dict)]
    if not items:
        raise ValueError('Яндекс Бизнес не вернул отзывы; проверьте вход и адрес кабинета')
    return items


def collect_business_reviews(db: sqlite3.Connection, brand: str,
                             fixture: dict | None = None, *, topic: str | None = None,
                             reader=None) -> tuple[int, int]:
    """Сохранить отзывы кабинета в тему; вернуть (sources, mentions)."""
    key, _ = _query(brand, topic)
    _schema(db)
    if fixture is not None:
        if not isinstance(fixture, dict) or not isinstance(fixture.get('items'), list):
            raise ValueError('В фикстуре Яндекс Бизнеса нет списка items')
        raw = fixture['items']
        method = 'fixture'
        provenance = {'platform': 'yandex_business', 'access': 'browser_profile',
                      'fixture': True}
    else:
        _profile_ready()
        action = reader or _read_inbox
        try:
            raw = run_with_profile('yandex_business', action)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f'Яндекс Бизнес — {exc}') from None
        method = 'browser_profile'
        provenance = {'platform': 'yandex_business', 'access': 'browser_profile',
                      'engine': 'playwright'}
    items = [item for block in raw[:_LIMIT] if isinstance(block, dict)
             if (item := _parse_item(block)) is not None]
    if not items:
        raise ValueError('Яндекс Бизнес не вернул корректных отзывов')
    sources = mentions = 0
    for item in items:
        if db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?',
                      (key, item['url'])).fetchone():
            continue
        domain = 'yandex_business:inbox'
        source_added = db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)',
                                  (domain, 'Яндекс Бизнес')).rowcount
        save_record(
            db, key, item['url'], domain, title=item['title'],
            published=item['published'], kind='review', native_id=item['native_id'],
            author=item['author'], body=item['body'], rating=item['rating'],
            source_method=method, provenance=provenance,
        )
        sources += int(source_added)
        mentions += 1
    logging.getLogger('yandex_business').info('yandex.inbox', extra={
        'scanned': len(raw), 'new_mentions': mentions, 'failed': False})
    return sources, mentions


def _publish_reply(context, url: str, text: str) -> dict:
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(url, wait_until='domcontentloaded', timeout=30000)
    page.wait_for_timeout(800)
    button = page.get_by_role('button', name=re.compile('Ответить|Написать ответ|Оставить ответ', re.I))
    if not button.count():
        raise ValueError('Не найдена кнопка ответа на отзыв')
    button.first.click()
    textarea = page.locator('textarea').first
    textarea.fill(text)
    submit = page.get_by_role('button', name=re.compile('Отправить|Опубликовать', re.I)).first
    submit.click()
    page.wait_for_timeout(1200)
    body = page.locator('body').inner_text()
    if not re.search(r'опубликован|ответ отправлен|ответ добавлен', body, re.I):
        raise ValueError('Не удалось подтвердить публикацию ответа')
    return {'published': True}


def publish_business_reply(db: sqlite3.Connection, brand: str, url: str, text: str,
                           *, confirm: bool = False, replier=None,
                           topic: str | None = None) -> dict:
    """Опубликовать ответ один раз и отметить запись; без confirm не работает."""
    if confirm is not True:
        raise ValueError('Публикация ответа требует confirm=True')
    key, _ = _query(brand, topic)
    url = str(url or '').strip()
    reply = ' '.join(str(text or '').split())
    if not reply:
        raise ValueError('Введите текст ответа')
    if len(reply) > REPLY_LIMIT:
        raise ValueError(f'Ответ длиннее {REPLY_LIMIT} символов')
    init_records(db)
    record = get_record(db, key, url)
    if record is None:
        raise ValueError('Упоминание не найдено в проекте')
    if record.get('reply_at'):
        raise ValueError('Ответ уже отмечен как сохранённый; повторная публикация запрещена')
    if replier is None:
        _profile_ready()
        try:
            result = run_with_profile(
                'yandex_business', lambda context: _publish_reply(context, url, reply))
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f'Яндекс Бизнес — {exc}') from None
    else:
        result = replier(None, url, reply)
    if not isinstance(result, dict) or result.get('published') is not True:
        raise ValueError('Публикация ответа не подтверждена')
    stamp = _stamp()
    provenance = dict(record.get('provenance') or {})
    provenance.update({'reply_published': True, 'reply_at': stamp})
    with db:
        db.execute('UPDATE mentions SET reply_text=?, reply_at=?, provenance=? '
                   'WHERE brand=? AND url=?',
                   (reply, stamp, json.dumps(provenance, ensure_ascii=False), key, url))
    logging.getLogger('yandex_business').info('yandex.replied', extra={
        'brand': key, 'published': True, 'length': len(reply)})
    return {'brand': key, 'url': url, 'reply': reply, 'reply_at': stamp,
            'published': True}


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default='discovery.sqlite3')
    commands = parser.add_subparsers(dest='action', required=True)
    inbox = commands.add_parser('inbox', help='Загрузить отзывы из кабинета')
    inbox.add_argument('brand')
    inbox.add_argument('--fixture', type=Path)
    reply = commands.add_parser('reply', help='Опубликовать ответ на отзыв')
    reply.add_argument('brand')
    reply.add_argument('url')
    reply.add_argument('--text', required=True)
    reply.add_argument('--confirm', action='store_true')
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(args.db)) as db:
            if args.action == 'inbox':
                fixture = json.loads(args.fixture.read_text(encoding='utf-8')) if args.fixture else None
                sources, mentions = collect_business_reviews(db, args.brand, fixture)
                print(f'yandex.inbox new_sources={sources} new_mentions={mentions}')
            else:
                result = publish_business_reply(db, args.brand, args.url, args.text,
                                                confirm=args.confirm)
                print(f"yandex.replied url={result['url']} at={result['reply_at']}")
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    _main()
