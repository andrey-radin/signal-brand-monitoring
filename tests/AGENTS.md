# Folder map: workspace acceptance

`workspace_browser` in `tests/workspace-browser.js` exercises the interface in
`web/app/app.vue`. Run against a freshly built frontend on the isolated
fixture API at 8001. Current browser checks cover the workspace, analytics, comparison and
connections sections as described in `README.md` and `docs/operations.md`.
Follow the root AGENTS.md.
The ordinary Python regression suite remains governed by anchor/tests.toml.

<!-- ANCHOR7-GENERATED:BEGIN -->
<!-- ANCHOR7-MAP: generated from module headers; run `anchor7 maps --write` after editing a header -->
| Module | File | Layer | Invariants | Summary |
| --- | --- | --- | --- | --- |
| `workspace_browser` | `tests/workspace-browser.js` | testing | `INV-DISC-030`, `INV-DISC-033`, `INV-DISC-048`, `INV-DISC-049`, `INV-DISC-055` | Verify topic-bound workspace analytics and mobile table containment. |
<!-- ANCHOR7-GENERATED:END -->
