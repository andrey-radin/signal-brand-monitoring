import logging
import tempfile
import unittest
from pathlib import Path

from anchor7.runtime import EvidenceHandler, attach
from src.browser_profiles import (clear_profile, enroll_profile, profile_directory,
                                  profile_root, profile_status, record_profile_check,
                                  run_with_profile)


class BrowserProfilesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'profiles'
        logger = logging.getLogger('browser_profiles')
        attach(logger, expectation='EXP-DISC-049',
               anchor='src/browser_profiles.py#enroll_profile')
        if not any(isinstance(handler, EvidenceHandler) and handler.expectation == 'EXP-DISC-049'
                   for handler in logger.handlers):
            logger.addHandler(EvidenceHandler(
                expectation='EXP-DISC-049', anchor='src/browser_profiles.py#enroll_profile'))

    def opener(self, profile_dir, source):
        self.assertTrue(profile_dir.exists())
        self.assertEqual(source['key'], profile_dir.name.split('-')[0])
        (profile_dir / 'Cookies').write_text('secret-cookie-value', encoding='utf-8')
        return None

    def test_enroll_requires_opener_success_and_hides_cookie_contents(self):
        with self.assertLogs('browser_profiles', level='INFO') as captured:
            status = enroll_profile('rutube', root=self.root, now=1000, expires_at=5000,
                                    opener=self.opener)
        self.assertEqual((status['platform'], status['state'], status['enrolled_at'],
                          status['expires_at']), ('rutube', 'ready', 1000, 5000))
        self.assertEqual(status['profile_dir'], str(profile_root(self.root) / 'rutube'))
        self.assertNotIn('secret-cookie-value', str(status))
        meta = (profile_directory('rutube', root=self.root) / 'session.json').read_text(encoding='utf-8')
        self.assertNotIn('secret-cookie-value', meta)
        log = captured.records[-1]
        self.assertEqual(log.getMessage(), 'browser.profile.changed')
        self.assertEqual((log.action, log.state, log.platform), ('enroll', 'ready', 'rutube'))

    def test_opener_failure_leaves_profile_not_ready(self):
        def broken(profile_dir, source):
            raise RuntimeError('user cancelled login')

        with self.assertRaises(RuntimeError):
            enroll_profile('tenchat', root=self.root, opener=broken)
        status = profile_status('tenchat', root=self.root, now=1000)
        self.assertEqual(status['state'], 'needs_login')

    def test_missing_needs_login_expired_and_blocked_cannot_run(self):
        launched = []
        def starter(directory, headless):
            launched.append(directory)
            return object(), lambda: None
        self.assertEqual(profile_status('ok', root=self.root, now=1000)['state'], 'missing')
        with self.assertRaises(ValueError) as missing:
            run_with_profile('ok', lambda context: 'never', root=self.root, now=1000, starter=starter)
        self.assertIn('missing', str(missing.exception))
        self.assertEqual(launched, [])

        directory = profile_directory('rutube', root=self.root)
        directory.mkdir(parents=True)
        self.assertEqual(profile_status('rutube', root=self.root, now=1000)['state'], 'needs_login')
        with self.assertRaises(ValueError) as needs:
            run_with_profile('rutube', lambda context: 'never', root=self.root, now=1000, starter=starter)
        self.assertIn('needs_login', str(needs.exception))

        enroll_profile('rutube', root=self.root, now=1000, expires_at=1500,
                       opener=lambda path, source: None)
        self.assertEqual(profile_status('rutube', root=self.root, now=1500)['state'], 'expired')
        with self.assertRaises(ValueError) as expired:
            run_with_profile('rutube', lambda context: 'never', root=self.root, now=1500, starter=starter)
        self.assertIn('expired', str(expired.exception))

        with self.assertLogs('browser_profiles', level='INFO') as captured:
            blocked = record_profile_check('tenchat', 'blocked', detail='нужна капча',
                                           root=self.root, now=2000)
        self.assertEqual((blocked['state'], blocked['message']), ('blocked', 'нужна капча'))
        self.assertEqual(captured.records[-1].action, 'check')
        with self.assertRaises(ValueError) as blocked_error:
            run_with_profile('tenchat', lambda context: 'never', root=self.root, now=2000, starter=starter)
        self.assertIn('blocked', str(blocked_error.exception))
        with self.assertRaises(ValueError):
            record_profile_check('tenchat', 'mystery', root=self.root, now=2000)
        self.assertEqual(launched, [])

    def test_ready_profile_runs_injected_action_and_records_check(self):
        enroll_profile('tenchat', root=self.root, now=100, opener=self.opener)
        calls = []

        def starter(directory, headless):
            calls.append(('start', directory, headless))
            return 'context', lambda: calls.append(('cleanup',))

        def action(context):
            calls.append(('action', context))
            return {'items': 3}

        with self.assertLogs('browser_profiles', level='INFO') as captured:
            result = run_with_profile('tenchat', action, root=self.root, now=700,
                                      headless=True, starter=starter)
        self.assertEqual(result, {'items': 3})
        self.assertEqual(calls[0], ('start', self.root / 'tenchat', True))
        self.assertEqual(calls[1], ('action', 'context'))
        self.assertEqual(calls[2], ('cleanup',))
        self.assertEqual(profile_status('tenchat', root=self.root, now=700)['last_checked_at'], 700)
        self.assertEqual((captured.records[-1].action, captured.records[-1].platform),
                         ('run', 'tenchat'))

        cleaned = []
        def bad_starter(directory, headless):
            return 'context', lambda: cleaned.append(True)
        with self.assertRaises(RuntimeError):
            run_with_profile('tenchat', lambda context: (_ for _ in ()).throw(RuntimeError('boom')),
                             root=self.root, now=800, starter=bad_starter)
        self.assertEqual(cleaned, [True])

    def test_clear_requires_confirmation_and_rejects_unknown_or_unsafe_keys(self):
        enroll_profile('rutube', root=self.root, now=100, opener=self.opener)
        with self.assertRaises(ValueError):
            clear_profile('rutube', root=self.root)
        self.assertEqual(profile_status('rutube', root=self.root, now=100)['state'], 'ready')
        self.assertTrue(clear_profile('rutube', root=self.root, confirm=True))
        self.assertEqual(profile_status('rutube', root=self.root, now=100)['state'], 'missing')
        self.assertFalse(clear_profile('rutube', root=self.root, confirm=True))
        for bad in ('../vk', 'unknown', '', 'rutube/../ok'):
            with self.assertRaises(ValueError):
                profile_directory(bad, root=self.root)
        with self.assertRaises(ValueError):
            profile_status('news', root=self.root, now=100)
        self.assertFalse((self.root.parent / 'vk').exists())


if __name__ == '__main__':
    unittest.main()
