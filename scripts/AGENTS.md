# Folder map: release tooling

`New-Release.ps1` creates source snapshots; `verify_release` in
`verify_release.py` validates the manifest and archive. Follow the root
AGENTS.md. Keep historical review and evidence out of the ZIP; extracted
installations initialize `anchor/review.xml` from the empty template using
docs/release.md. Test packaging with tests/test_release.py and verify a new
archive in a separate folder before claiming release readiness.

<!-- ANCHOR7-GENERATED:BEGIN -->
<!-- ANCHOR7-MAP: generated from module headers; run `anchor7 maps --write` after editing a header -->
| Module | File | Layer | Invariants | Summary |
| --- | --- | --- | --- | --- |
| `verify_release` | `scripts/verify_release.py` | delivery | `INV-DISC-031` | Verify source archives without historical acceptance state. |
<!-- ANCHOR7-GENERATED:END -->
