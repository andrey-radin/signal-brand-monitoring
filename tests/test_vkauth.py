import io
import json
import logging
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src import vkauth


class VKAuthTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'tokens.json'
        start = patch.object(vkauth, 'TOKENS', self.path)
        start.start()
        self.addCleanup(start.stop)
        attach(logging.getLogger('vkauth'), expectation='EXP-DISC-023', anchor='src/vkauth.py#callback')

    def test_callback_state(self):
        class Server:
            def __init__(self, address, handler):
                self.handler = handler

            def serve_forever(self):
                self.handler.result = {'state': 'other', 'code': 'code'}

            def shutdown(self):
                pass

            def server_close(self):
                pass

        with patch('src.vkauth.HTTPServer', Server), patch('src.vkauth.Timer'), \
                patch('src.vkauth.exchange') as exchange, patch('builtins.print'):
            with self.assertRaisesRegex(ValueError, 'не совпал'):
                vkauth.callback('123')
            exchange.assert_not_called()

    def test_callback_success(self):
        class Server:
            def __init__(self, address, handler):
                self.handler = handler

            def serve_forever(self):
                self.handler.result = {'state': 'state', 'code': 'code', 'device_id': 'device'}

            def shutdown(self):
                pass

            def server_close(self):
                pass

        with patch('src.vkauth.HTTPServer', Server), patch('src.vkauth.Timer'), \
                patch('src.vkauth.secrets.token_urlsafe', side_effect=['verifier', 'state']), \
                patch('src.vkauth.exchange', return_value={'access_token': 'a'}) as exchange, \
                patch('builtins.print'):
            self.assertEqual(vkauth.callback('123', 'http://localhost', 80), {'access_token': 'a'})
            exchange.assert_called_once_with('123', 'code', 'verifier', 'device', 'state', 'http://localhost')

    def test_pkce_and_refresh(self):
        self.assertEqual(vkauth._challenge('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'),
                         'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM')
        replies = [{'access_token': 'a', 'refresh_token': 'r', 'expires_in': 3600, 'user_id': 1},
                   {'access_token': 'b', 'refresh_token': 'r2', 'expires_in': 3600}]
        with patch('src.vkauth.urlopen', side_effect=[io.BytesIO(json.dumps(reply).encode()) for reply in replies]) as request:
            tokens = vkauth.exchange('123', 'code', 'verifier', 'device', 'state')
            self.assertEqual(json.loads(self.path.read_text(encoding='utf8'))['refresh_token'], 'r')
            self.assertEqual(vkauth.access_token(), 'a')
            self.assertEqual(request.call_count, 1)
            self.path.write_text(json.dumps({**tokens, 'expires_at': 0}), encoding='utf8')
            self.assertEqual(vkauth.access_token(), 'b')
            self.assertEqual(json.loads(self.path.read_text(encoding='utf8'))['refresh_token'], 'r2')
        evidence.assert_ok('EXP-DISC-023', predicate=lambda r: r['proof']['action'] == 'refresh')
