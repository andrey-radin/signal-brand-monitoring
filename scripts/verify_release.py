# <anchor7 module="verify_release" layer="delivery" domain="discovery"
#          classifiers="LAYER-DELIVERY, DOMAIN-DISCOVERY"
#          summary="Verify source archives without historical acceptance state.">
#   <invariant id="INV-DISC-031" requirement="REQ-DISC-031" checks="EXP-DISC-031" accepts="verify_release" proof="log" logs="release.verified">EXP-DISC-031 Source releases carry an empty review template, exclude historical review and evidence, preserve source files and match manifest hashes before fresh isolated verification</invariant>
# </anchor7>
"""Validate a source release before extraction without importing project dependencies."""

import hashlib
import json
import logging
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


def verify_release(manifest_path: Path) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    archive_name = manifest['archive']['path']
    if Path(archive_name).name != archive_name:
        raise ValueError('Archive path must be a filename')
    archive_path = manifest_path.parent / archive_name
    if hashlib.sha256(archive_path.read_bytes()).hexdigest() != manifest['archive']['sha256']:
        raise ValueError('ZIP checksum mismatch')
    excluded = {'anchor/review.xml', 'anchor/evidence.jsonl', 'anchor/regression.json',
                'anchor/review_final.json', 'anchor/graph.json'}
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        expected = {item['path'] for item in manifest['files']}
        if len(names) != len(set(names)) or len(expected) != len(manifest['files']) or set(names) != expected:
            raise ValueError('Archive membership differs from manifest')
        for name in names:
            parts = name.replace('\\', '/').split('/')
            if (name in excluded or '\\' in name or ':' in name
                    or any(part in ('.anchor7', '..', '') for part in parts)):
                raise ValueError(f'Historical state or unsafe archive path: {name}')
        for item in manifest['files']:
            data = archive.read(item['path'])
            if len(data) != item['bytes'] or hashlib.sha256(data).hexdigest() != item['sha256']:
                raise ValueError(f'File checksum mismatch: {item["path"]}')
        template = ET.fromstring(archive.read('anchor/review-template.xml'))
        if (template.tag != 'review' or template.get('role') != 'review' or list(template)
                or template.get('candidate_id') is not None or template.get('run') is not None):
            raise ValueError('Review template must contain no acceptance state')
    result = {'files': len(names), 'historical_state_excluded': True, 'empty_template': True}
    logging.getLogger('release').info('release.verified', extra=result)
    return result


if __name__ == '__main__':
    print(json.dumps(verify_release(Path(sys.argv[1]))))
