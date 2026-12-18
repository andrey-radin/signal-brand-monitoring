# <anchor7 module="browser_profiles" layer="data" domain="discovery"
#          classifiers="LAYER-DATA, DOMAIN-DISCOVERY" tools="browser.profiles, browser.controls"
#          summary="Store dedicated browser profiles and run read-only collection only after explicit login.">
#   <invariant id="INV-DISC-052" requirement="REQ-DISC-049" checks="EXP-DISC-049"
#              accepts="profile_root, profile_directory, profile_status, enroll_profile, record_profile_check, run_with_profile, clear_profile, login_browser" proof="log" logs="browser.profile.changed">EXP-DISC-049 A platform gets a separate profile directory with metadata only, enrollment marks it ready only after the injected login succeeds, expired, blocked and missing profiles do not launch, a ready profile runs the action through an injected starter and records the check without cookie exposure, clearing requires confirmation, and unsafe keys are rejected</invariant>
#   <invariant id="INV-DISC-054" requirement="REQ-DISC-050" checks="EXP-DISC-050"
#              accepts="profile_overview, main" proof="log" logs="browser.profile.changed">EXP-DISC-050 CLI and API list browser-capable profiles without cookie contents or paths, show connector status separately, log in through an injected opener, report failures explicitly and require confirmation to clear</invariant>
# </anchor7>
"""Отдельные браузерные профили для авторизованного сбора.

Профиль — обычный каталог Chromium user data внутри ``.anchor7`` вне Git;
здесь не хранятся и не читаются пароли или содержимое cookies. Метаданные
``session.json`` содержат только платформу, состояние, время входа и проверки.
Playwright импортируется лениво только при реальном запуске браузера.
"""

import argparse
import json
import logging
import os
import shutil
import sys
import threading
import time
from pathlib import Path

from src.sources import get_source, sources

_LOGGER = logging.getLogger('browser_profiles')
_STATES = ('missing', 'needs_login', 'ready', 'expired', 'blocked')
_CHECK_STATES = ('ready', 'needs_login', 'expired', 'blocked')
_META = 'session.json'


def profile_root(root: str | Path | None = None) -> Path:
    """Корень хранения профилей; переопределяется для тестов и настроек."""
    if root is not None:
        return Path(root)
    configured = os.getenv('SIGNAL_BROWSER_PROFILES', '').strip()
    return Path(configured) if configured else Path('.anchor7') / 'browser_profiles'


def _source(platform: str) -> dict:
    source = get_source(platform)
    if not source.get('login_url'):
        raise ValueError(f'У площадки {source["key"]} нет браузерного адреса входа')
    return source


def profile_directory(platform: str, *, root: str | Path | None = None) -> Path:
    """Каталог профиля платформы; ключ проверяется по каталогу источников."""
    source = _source(platform)
    return profile_root(root) / source['key']


def _read_meta(directory: Path) -> dict:
    try:
        data = json.loads((directory / _META).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_meta(directory: Path, meta: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    target = directory / _META
    temporary = directory / f'{_META}.tmp'
    temporary.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, target)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass


def profile_status(platform: str, *, root: str | Path | None = None,
                   now: int | None = None) -> dict:
    """Вернуть состояние входа, не открывая браузер и не читая cookies."""
    source = _source(platform)
    directory = profile_root(root) / source['key']
    timestamp = int(time.time()) if now is None else int(now)
    base = {'platform': source['key'], 'profile_dir': str(directory),
            'enrolled_at': None, 'last_checked_at': None, 'expires_at': None}
    if not directory.exists():
        return {**base, 'state': 'missing', 'message': 'Профиль ещё не создан'}
    meta = _read_meta(directory)
    if not meta:
        return {**base, 'state': 'needs_login',
                'message': 'Профиль создан, но вход ещё не подтверждён'}
    base.update({'enrolled_at': meta.get('enrolled_at'),
                 'last_checked_at': meta.get('last_checked_at'),
                 'expires_at': meta.get('expires_at')})
    state = meta.get('state')
    if state not in _STATES or state == 'missing':
        state = 'needs_login'
    if state == 'ready' and isinstance(meta.get('expires_at'), (int, float)):
        if int(meta['expires_at']) <= timestamp:
            state = 'expired'
    messages = {
        'ready': 'Профиль готов к сбору',
        'needs_login': 'Требуется вход в аккаунт площадки',
        'expired': 'Сессия истекла — войдите заново',
        'blocked': meta.get('message') or 'Площадка ограничила доступ; требуется действие пользователя',
        'missing': 'Профиль ещё не создан',
    }
    return {**base, 'state': state, 'message': messages[state]}


def _channel_candidates() -> list[str | None]:
    configured = os.getenv('SIGNAL_BROWSER_CHANNEL', '').strip()
    if configured:
        return [None if configured.lower() in ('chromium', 'bundled') else configured]
    candidates: list[str | None] = []
    if os.name == 'nt':
        chrome = (r'C:\Program Files\Google\Chrome\Application\chrome.exe',
                  r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe')
        edge = (r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
                r'C:\Program Files\Microsoft\Edge\Application\msedge.exe')
        if any(Path(path).exists() for path in chrome):
            candidates.append('chrome')
        if any(Path(path).exists() for path in edge):
            candidates.append('msedge')
    return candidates + [None]


def _playwright_start(profile_dir: Path, headless: bool):
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        raise RuntimeError(
            'Для браузерного сбора установите playwright: '
            'uv pip install playwright; при отсутствии Chrome/Edge выполните playwright install chromium'
        ) from None
    manager = sync_playwright().start()
    last_error: Exception | None = None
    try:
        context = None
        for channel in _channel_candidates():
            options = {'user_data_dir': str(profile_dir), 'headless': bool(headless)}
            if channel:
                options['channel'] = channel
            try:
                context = manager.chromium.launch_persistent_context(**options)
                break
            except (PlaywrightError, OSError) as exc:  # try installed Chrome/Edge, then bundled Chromium
                last_error = exc
        if context is None:
            raise last_error or RuntimeError('Не удалось запустить браузер Playwright')
    except Exception:  # stop the driver on any failure, then re-raise it
        manager.stop()
        raise

    def cleanup() -> None:
        try:
            context.close()
        except (PlaywrightError, OSError):
            pass
        finally:
            manager.stop()
    return context, cleanup


def login_browser(profile_dir: Path, source: dict) -> None:
    """Открыть видимый браузер для ручного входа и дождаться закрытия окна."""
    from playwright.sync_api import Error as PlaywrightError
    context, cleanup = _playwright_start(Path(profile_dir), headless=False)
    try:
        page = context.pages[0] if context.pages else context.new_page()
        try:
            page.goto(source['login_url'], wait_until='domcontentloaded', timeout=30000)
        except (PlaywrightError, OSError):
            pass
        print(f'Открыт браузер для входа в {source["name"]}. '
              'Войдите в аккаунт и закройте окно браузера.')
        closed = threading.Event()
        try:
            context.on('close', lambda *_: closed.set())
        except PlaywrightError:
            pass
        while not closed.is_set():
            try:
                if hasattr(context, 'is_closed') and context.is_closed():
                    break
            except PlaywrightError:
                break
            closed.wait(0.5)
    finally:
        cleanup()


def profile_overview(*, root: str | Path | None = None,
                     now: int | None = None) -> list[dict]:
    """Список местных профилей и их состояний без раскрытия путей и cookies."""
    rows = []
    for source in sources():
        if 'browser_profile' not in source['access'] or not source.get('login_url'):
            continue
        status = profile_status(source['key'], root=root, now=now)
        status.pop('profile_dir', None)
        rows.append({**source, 'profile': status})
    return rows


def enroll_profile(platform: str, *, root: str | Path | None = None,
                   now: int | None = None, expires_at: int | None = None,
                   opener=None) -> dict:
    """Создать отдельный профиль и отметить вход после успешного opener.

    ``opener(profile_dir, source)`` инъектируется в тестах; по умолчанию
    открывается видимый браузер для ручного входа. Cookies не читаются.
    """
    source = _source(platform)
    directory = profile_root(root) / source['key']
    directory.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    opener = opener or login_browser
    opener(directory, source)
    timestamp = int(time.time()) if now is None else int(now)
    meta = {'platform': source['key'], 'state': 'ready', 'enrolled_at': timestamp,
            'last_checked_at': None, 'expires_at': expires_at,
            'message': 'Вход выполнен пользователем'}
    _write_meta(directory, meta)
    _LOGGER.info('browser.profile.changed', extra={
        'action': 'enroll', 'state': 'ready', 'platform': source['key'],
    })
    return profile_status(platform, root=root, now=timestamp)


def record_profile_check(platform: str, state: str, *, detail: str = '',
                         root: str | Path | None = None, now: int | None = None) -> dict:
    """Сохранить результат проверки сессии или явную блокировку площадки."""
    source = _source(platform)
    if state not in _CHECK_STATES:
        raise ValueError(f'Недопустимое состояние профиля: {state!r}')
    directory = profile_root(root) / source['key']
    timestamp = int(time.time()) if now is None else int(now)
    meta = _read_meta(directory)
    meta.update({'platform': source['key'], 'state': state,
                 'last_checked_at': timestamp, 'message': str(detail or '')})
    meta.setdefault('enrolled_at', None)
    meta.setdefault('expires_at', None)
    _write_meta(directory, meta)
    _LOGGER.info('browser.profile.changed', extra={
        'action': 'check', 'state': state, 'platform': source['key'],
    })
    return profile_status(platform, root=root, now=timestamp)


def run_with_profile(platform: str, action, *, root: str | Path | None = None,
                     now: int | None = None, headless: bool = True, starter=None):
    """Выполнить read-only действие только в готовом профиле.

    ``starter(profile_dir, headless)`` возвращает ``(context, cleanup)`` и
    подменяется в тестах; по умолчанию запускается Playwright persistent
    context. Действие получает context и отвечает за чтение страниц.
    """
    status = profile_status(platform, root=root, now=now)
    if status['state'] != 'ready':
        raise ValueError(
            f'Браузерный профиль {status["platform"]} недоступен: '
            f'{status["state"]} — {status["message"]}')
    starter = starter or _playwright_start
    context, cleanup = starter(Path(status['profile_dir']), bool(headless))
    try:
        result = action(context)
    finally:
        cleanup()
    timestamp = int(time.time()) if now is None else int(now)
    directory = profile_root(root) / status['platform']
    meta = _read_meta(directory)
    if meta:
        meta['last_checked_at'] = timestamp
        _write_meta(directory, meta)
    _LOGGER.info('browser.profile.changed', extra={
        'action': 'run', 'state': 'ready', 'platform': status['platform'],
    })
    return result


def clear_profile(platform: str, *, root: str | Path | None = None,
                  confirm: bool = False) -> bool:
    """Удалить готовый профиль только при явном подтверждении пользователя."""
    if confirm is not True:
        raise ValueError('Удаление браузерного профиля требует confirm=True')
    directory = profile_directory(platform, root=root)
    existed = directory.exists()
    if existed:
        shutil.rmtree(directory)
    _LOGGER.info('browser.profile.changed', extra={
        'action': 'clear', 'state': 'missing', 'platform': _source(platform)['key'],
    })
    return existed


def main(argv: list[str] | None = None) -> int:
    """CLI: status/login/clear для отдельных браузерных профилей."""
    parser = argparse.ArgumentParser(
        prog='python -m src.browser_profiles',
        description='Отдельные браузерные профили для авторизованного сбора.')
    parser.add_argument('--root', type=Path, default=None,
                        help='Каталог профилей (по умолчанию .anchor7/browser_profiles)')
    parser.add_argument('--json', action='store_true', dest='as_json',
                        help='Вывести результат в JSON')
    commands = parser.add_subparsers(dest='command', required=True)
    status_parser = commands.add_parser('status', help='Показать состояние профилей')
    status_parser.add_argument('platform', nargs='?')
    login_parser = commands.add_parser('login', help='Открыть браузер и выполнить вход')
    login_parser.add_argument('platform')
    login_parser.add_argument('--expires-at', type=int, default=None,
                              help='Unix-время истечения сессии (необязательно)')
    clear_parser = commands.add_parser('clear', help='Удалить профиль платформы')
    clear_parser.add_argument('platform')
    clear_parser.add_argument('--yes', action='store_true', help='Подтвердить удаление')
    args = parser.parse_args(argv)
    try:
        if args.command == 'status':
            if args.platform:
                source = get_source(args.platform)
                status = profile_status(source['key'], root=args.root)
                payload = {**source, 'profile': {key: value for key, value in status.items()
                                                  if key != 'profile_dir'}}
                if args.as_json:
                    print(json.dumps(payload, ensure_ascii=False, indent=2))
                else:
                    print(f'{source["key"]}: {status["state"]} — {status["message"]}')
            else:
                rows = profile_overview(root=args.root)
                if args.as_json:
                    print(json.dumps(rows, ensure_ascii=False, indent=2))
                else:
                    for row in rows:
                        profile = row['profile']
                        print(f'{row["key"]:<16} {profile["state"]:<12} '
                              f'{row["name"]} — {profile["message"]}')
            return 0
        if args.command == 'login':
            status = enroll_profile(args.platform, root=args.root,
                                    expires_at=args.expires_at)
            payload = {**get_source(status['platform']),
                       'profile': {key: value for key, value in status.items()
                                   if key != 'profile_dir'}}
            if args.as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f'Профиль {status["platform"]} готов к сбору.')
            return 0
        if args.command == 'clear':
            if not args.yes:
                print('Подтвердите удаление: добавьте --yes', file=sys.stderr)
                return 2
            existed = clear_profile(args.platform, root=args.root, confirm=True)
            print('Профиль удалён.' if existed else 'Профиль не найден.')
            return 0
    except (ValueError, RuntimeError, OSError) as exc:
        print(f'Ошибка: {exc}', file=sys.stderr)
        return 1
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
