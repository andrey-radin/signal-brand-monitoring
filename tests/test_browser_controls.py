import io
import logging
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from anchor7.runtime import EvidenceHandler, attach
from fastapi.testclient import TestClient

from src.api import app
from src.browser_profiles import main, profile_status


class BrowserControlsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'profiles'
        logger = logging.getLogger('browser_profiles')
        attach(logger, expectation='EXP-DISC-050',
               anchor='src/browser_profiles.py#main')
        if not any(isinstance(handler, EvidenceHandler) and handler.expectation == 'EXP-DISC-050'
                   for handler in logger.handlers):
            logger.addHandler(EvidenceHandler(
                expectation='EXP-DISC-050', anchor='src/browser_profiles.py#main'))

    def opener(self, profile_dir, source):
        self.assertTrue(Path(profile_dir).exists())
        self.assertEqual(source['key'], 'rutube')
        (Path(profile_dir) / 'Cookies').write_text('cookie-secret-do-not-expose', encoding='utf-8')

    def test_cli_status_login_json_and_clear(self):
        with patch('src.browser_profiles.login_browser', self.opener):
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(['--root', str(self.root), 'login', 'rutube'])
        self.assertEqual(code, 0)
        self.assertIn('готов', out.getvalue().lower())
        self.assertEqual(profile_status('rutube', root=self.root)['state'], 'ready')

        out = io.StringIO()
        with redirect_stdout(out):
            code = main(['--root', str(self.root), '--json', 'status'])
        self.assertEqual(code, 0)
        payload = out.getvalue()
        self.assertIn('"key": "rutube"', payload)
        self.assertIn('"state": "ready"', payload)
        self.assertNotIn('profile_dir', payload)
        self.assertNotIn('cookie-secret-do-not-expose', payload)

        out = io.StringIO()
        with redirect_stdout(out):
            code = main(['--root', str(self.root), 'status', 'rutube'])
        self.assertEqual(code, 0)
        self.assertIn('ready', out.getvalue())

        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['--root', str(self.root), 'clear', 'rutube'])
        self.assertEqual(code, 2)
        self.assertIn('--yes', err.getvalue())
        self.assertEqual(profile_status('rutube', root=self.root)['state'], 'ready')

        out = io.StringIO()
        with redirect_stdout(out):
            code = main(['--root', str(self.root), 'clear', 'rutube', '--yes'])
        self.assertEqual(code, 0)
        self.assertIn('удалён', out.getvalue())
        self.assertEqual(profile_status('rutube', root=self.root)['state'], 'missing')

    def test_cli_reports_login_failure_and_unknown_platform(self):
        def broken(profile_dir, source):
            raise RuntimeError('playwright не установлен')

        err = io.StringIO()
        with patch('src.browser_profiles.login_browser', broken), redirect_stderr(err):
            code = main(['--root', str(self.root), 'login', 'ok'])
        self.assertEqual(code, 1)
        self.assertIn('playwright', err.getvalue())
        self.assertEqual(profile_status('ok', root=self.root)['state'], 'needs_login')

        err = io.StringIO()
        with redirect_stderr(err):
            code = main(['--root', str(self.root), 'status', '../vk'])
        self.assertEqual(code, 1)
        self.assertIn('Неизвестная', err.getvalue())

    def test_api_lists_profiles_logs_in_and_clears_with_confirmation(self):
        with patch.dict(os.environ, {'SIGNAL_BROWSER_PROFILES': str(self.root)}), \
                patch('src.browser_profiles.login_browser', self.opener):
            client = TestClient(app)
            response = client.get('/api/browser-profiles')
            self.assertEqual(response.status_code, 200, response.text)
            rows = response.json()
            self.assertGreater(len(rows), 40)
            by_key = {row['key']: row for row in rows}
            self.assertIn('rutube', by_key)
            self.assertEqual(by_key['rutube']['profile']['state'], 'missing')
            self.assertNotIn('profile_dir', by_key['rutube']['profile'])
            self.assertNotIn('cookie-secret-do-not-expose', response.text)
            self.assertEqual(by_key['rutube']['status'], 'connected')
            self.assertEqual(by_key['vk']['status'], 'connected')

            response = client.post('/api/browser-profiles/rutube/login')
            self.assertEqual(response.status_code, 200, response.text)
            logged_in = response.json()
            self.assertEqual(logged_in['profile']['state'], 'ready')
            self.assertNotIn('profile_dir', logged_in['profile'])
            self.assertNotIn('cookie-secret-do-not-expose', response.text)
            refreshed = {row['key']: row for row in client.get('/api/browser-profiles').json()}
            self.assertEqual(refreshed['rutube']['profile']['state'], 'ready')

            response = client.delete('/api/browser-profiles/rutube')
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(profile_status('rutube')['state'], 'ready')
            response = client.delete('/api/browser-profiles/rutube', params={'confirm': 'true'})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {'cleared': True})
            self.assertEqual(profile_status('rutube')['state'], 'missing')

            self.assertEqual(client.post('/api/browser-profiles/unknown/login').status_code, 422)
            self.assertEqual(client.delete('/api/browser-profiles/unknown?confirm=true').status_code, 422)

    def test_api_login_failure_is_explicit(self):
        with patch.dict(os.environ, {'SIGNAL_BROWSER_PROFILES': str(self.root)}), \
                patch('src.browser_profiles.login_browser',
                      side_effect=RuntimeError('playwright не установлен')):
            client = TestClient(app)
            response = client.post('/api/browser-profiles/tenchat/login')
            self.assertEqual(response.status_code, 503)
            self.assertIn('playwright', response.text)


if __name__ == '__main__':
    unittest.main()
