import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from tests.support import evidence
from scripts.verify_release import verify_release


@unittest.skipUnless(shutil.which('powershell.exe'), 'Windows release tooling')
class ReleaseTest(unittest.TestCase):
    def test_source_archive_excludes_acceptance_state_and_preserves_review(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for relative in ('scripts/New-Release.ps1', 'anchor/review-template.xml'):
                destination = root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(project / relative, destination)
            fixtures = {
                'src/api.py': '# fixture API\n',
                'web/package-lock.json': '{}\n',
                'anchor.toml': '[project]\nname="fixture"\n',
                'anchor/tests.toml': '[tests]\n',
                'anchor/review.xml': '<review><verdict target="OLD" /></review>\n',
                'anchor/evidence.jsonl': '{"private_history": true}\n',
                'anchor/regression.json': '{}\n',
                'anchor/review_final.json': '{}\n',
                'anchor/graph.json': '{}\n',
                '.anchor7/attestation.json': '{}\n',
                'src/private.sqlite3': 'private database',
                'src/.env': 'PRIVATE=value\n',
            }
            for relative, content in fixtures.items():
                destination = root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(content, encoding='utf-8')
            subprocess.run(['git', 'init', '-q'], cwd=root, check=True, capture_output=True)
            subprocess.run(['git', 'add', 'anchor.toml'], cwd=root, check=True, capture_output=True)
            subprocess.run(['git', '-c', 'user.name=ReleaseTest', '-c',
                            'user.email=release-test@localhost', 'commit', '-qm', 'fixture'],
                           cwd=root, check=True, capture_output=True)
            review_before = (root / 'anchor/review.xml').read_bytes()
            command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                       '-File', str(root / 'scripts/New-Release.ps1'), '-Name', 'fixture']
            with evidence('EXP-DISC-031', anchor='scripts/verify_release.py#verify_release',
                          proof={'event': 'release.verified', 'historical_state_excluded': True,
                                 'empty_template': True, 'source_review_unchanged': True}):
                completed = subprocess.run(command, cwd=root, capture_output=True, text=True)
                if completed.returncode != 0:
                    self.fail(f'New-Release.ps1 failed: {completed.stderr}{completed.stdout}')
                bundle = root / '.anchor7/releases/fixture'
                manifest = json.loads((bundle / 'fixture.manifest.json').read_text(encoding='utf-8'))
                self.assertTrue(verify_release(bundle / 'fixture.manifest.json')['empty_template'])
                archive = bundle / manifest['archive']['path']
                self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),
                                 manifest['archive']['sha256'])
                with zipfile.ZipFile(archive) as zipped:
                    names = set(zipped.namelist())
                    self.assertEqual(names, {item['path'] for item in manifest['files']})
                    self.assertFalse(names.intersection(fixtures.keys() - {
                        'src/api.py', 'web/package-lock.json', 'anchor.toml', 'anchor/tests.toml'}))
                    template = ET.fromstring(zipped.read('anchor/review-template.xml'))
                    self.assertEqual(template.tag, 'review')
                    self.assertEqual(template.get('role'), 'review')
                    self.assertEqual(list(template), [])
                    self.assertIsNone(template.get('candidate_id'))
                    self.assertIsNone(template.get('run'))
                    for item in manifest['files']:
                        data = zipped.read(item['path'])
                        self.assertEqual(hashlib.sha256(data).hexdigest(), item['sha256'])
                        self.assertEqual(len(data), item['bytes'])
                self.assertEqual((root / 'anchor/review.xml').read_bytes(), review_before)
                archive_before = archive.read_bytes()
                repeated = subprocess.run(command, cwd=root, capture_output=True)
                self.assertNotEqual(repeated.returncode, 0)
                self.assertEqual(archive.read_bytes(), archive_before)
            evidence.assert_ok('EXP-DISC-031')
