# <anchor7 module="vkauth" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="vk.auth"
#          summary="Authorize VK ID locally and refresh short-lived user tokens.">
#   <invariant id="INV-DISC-023" requirement="REQ-DISC-023" checks="EXP-DISC-023"
#              accepts="callback, exchange, refresh, access_token, has_token" proof="log" logs="vkauth.completed">EXP-DISC-023 A local callback rejects a wrong state, exchanges the code once, stores tokens outside the repository and refreshes an expiring access token while keeping a valid one</invariant>
# </anchor7>
"""Локальная авторизация VK ID и обновление токена."""

import argparse
import base64
import hashlib
import json
import logging
import os
import secrets
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread, Timer
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

AUTHORIZE = 'https://id.vk.ru/authorize'
TOKEN = 'https://id.vk.ru/oauth2/auth'
TOKENS = Path(os.getenv('VK_ID_TOKENS', '.anchor7/vk_id_tokens.json'))
REDIRECT = 'http://localhost'


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode('ascii')).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')


def _read(path: Path | None = None) -> dict:
    path = Path(path or TOKENS)
    try:
        data = json.loads(path.read_text(encoding='utf8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(data: dict, path: Path | None = None) -> None:
    path = Path(path or TOKENS)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding='utf8')


def has_token() -> bool:
    return bool(_read().get('refresh_token'))


def _post(params: dict) -> dict:
    with urlopen(TOKEN, data=urlencode(params).encode(), timeout=20) as response:
        payload = json.load(response)
    if 'error' in payload:
        raise ValueError(f"VK ID — {payload['error']} {payload.get('error_description', '')}".strip())
    return payload


def exchange(client_id: str, code: str, verifier: str, device_id: str, state: str,
             redirect: str = REDIRECT) -> dict:
    payload = _post(dict(client_id=client_id, grant_type='authorization_code', code=code,
                        code_verifier=verifier, device_id=device_id, redirect_uri=redirect, state=state))
    tokens = {**payload, 'client_id': client_id, 'device_id': device_id,
              'expires_at': int(time.time()) + int(payload.get('expires_in') or 0)}
    _write(tokens)
    logging.getLogger('vkauth').info('vkauth.completed', extra={'action': 'login', 'ok': True})
    return tokens


def refresh(tokens: dict, now: int | None = None) -> dict:
    if tokens.get('access_token') and int(tokens.get('expires_at') or 0) > (now or int(time.time())) + 60:
        return tokens
    payload = _post(dict(client_id=tokens['client_id'], grant_type='refresh_token',
                        refresh_token=tokens['refresh_token'], device_id=tokens['device_id'],
                        state=secrets.token_urlsafe(32)))
    updated = {**tokens, **payload, 'expires_at': int(time.time()) + int(payload.get('expires_in') or 0)}
    _write(updated)
    logging.getLogger('vkauth').info('vkauth.completed', extra={'action': 'refresh', 'ok': True})
    return updated


def access_token() -> str:
    tokens = _read()
    if not tokens.get('refresh_token'):
        return ''
    return refresh(tokens).get('access_token', '')


PAGE = '''<!doctype html><meta charset="utf-8"><title>VK ID</title>
<p id="status">Получаем ответ VK…</p>
<script>
function read() {
  const query = new URLSearchParams(location.search);
  if (query.get('payload')) return JSON.parse(query.get('payload'));
  const hash = location.hash.slice(1);
  if (hash.startsWith('payload=')) return JSON.parse(decodeURIComponent(hash.slice(8)));
  return Object.fromEntries(new URLSearchParams(hash));
}
const status = document.getElementById('status');
try {
  fetch('/payload', {method: 'POST', body: JSON.stringify(read())})
    .then(r => r.ok ? 'Авторизация получена. Окно можно закрыть.' : 'Не удалось завершить вход.')
    .then(text => status.textContent = text)
    .catch(() => status.textContent = 'Не удалось завершить вход.');
} catch (error) {
  status.textContent = 'Не удалось разобрать ответ VK.';
}
</script>'''


class _Callback(BaseHTTPRequestHandler):
    result = None
    state = ''

    def _reply(self, body: bytes, kind: str = 'text/plain; charset=utf-8') -> None:
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _accept(self, raw: str) -> None:
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict) or not data.get('code') or not data.get('state'):
            self._reply(PAGE.encode('utf8'), 'text/html; charset=utf-8')
            return
        if data['state'] != _Callback.state:
            self._reply('Ссылка устарела. Откройте последнюю ссылку входа.'.encode('utf8'))
            return
        _Callback.result = data
        self._reply('Авторизация получена. Окно можно закрыть.'.encode('utf8'))
        Thread(target=self.server.shutdown, daemon=True).start()

    def do_GET(self):
        self._accept(parse_qs(urlsplit(self.path).query).get('payload', [''])[0])

    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        if urlsplit(self.path).path != '/payload' or not 0 < length <= 20_000:
            self.send_error(404 if urlsplit(self.path).path != '/payload' else 413)
            return
        self._accept(self.rfile.read(length).decode('utf8', 'replace'))

    def log_message(self, *args):
        pass


def callback(client_id: str, redirect: str = REDIRECT, port: int = 80, timeout: int = 300) -> dict:
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(32)
    query = urlencode(dict(response_type='code', client_id=client_id, redirect_uri=redirect,
                           state=state, code_challenge=_challenge(verifier),
                           code_challenge_method='S256'))
    _Callback.result = None
    _Callback.state = state
    server = HTTPServer(('localhost', port), _Callback)
    timer = Timer(timeout, server.shutdown)
    timer.start()
    print('Откройте в браузере и войдите в VK:\n'
          f'{AUTHORIZE}?{query}', flush=True)
    try:
        server.serve_forever()
    finally:
        timer.cancel()
        server.server_close()
    result = _Callback.result or {}
    if result.get('state') != state:
        raise ValueError('Ответ VK ID не совпал с запросом')
    if not result.get('code'):
        raise ValueError('VK ID не вернул код')
    return exchange(client_id, result['code'], verifier, result.get('device_id', ''), state, redirect)


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    login = commands.add_parser('login', help='Войти в VK ID и сохранить токены')
    login.add_argument('--client-id', default=os.getenv('VK_ID_CLIENT_ID', ''))
    login.add_argument('--redirect', default=REDIRECT)
    login.add_argument('--port', type=int, default=80)
    commands.add_parser('status', help='Показать сохранённый токен')
    args = parser.parse_args()
    if args.command == 'login':
        if not args.client_id:
            parser.error('Укажите --client-id или VK_ID_CLIENT_ID')
        tokens = callback(args.client_id, args.redirect, args.port)
        until = datetime.fromtimestamp(int(tokens['expires_at']), timezone.utc).astimezone()
        print(f"Токен сохранён для пользователя {tokens.get('user_id')} до {until:%d.%m %H:%M:%S %z}.")
        return
    tokens = _read()
    if not tokens:
        print('Токены VK ID не найдены.')
        return
    until = datetime.fromtimestamp(int(tokens.get('expires_at') or 0), timezone.utc).astimezone()
    print(f"Пользователь {tokens.get('user_id')}, токен до {until:%d.%m %H:%M:%S %z}.")


if __name__ == '__main__':
    _main()
