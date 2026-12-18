# ANCHOR7 project workflow

Read anchor.toml and the closest folder map before editing. Register requirements in anchor/codes.xml and observable expectations in anchor/expectations.xml. Keep acceptance criteria stable during implementation.

Run all `anchor7` commands below from the project root as `.\.venv\Scripts\python.exe -m anchor7` (0.5.0), including handoff. See README.md for installation.

Update XML headers, code and tests. Assert the business result and fresh evidence. Check that anchor/tests.toml runs the actual test suite from the project root. Run `anchor7 doctor` before checks and when troubleshooting dependencies. It validates launchers and plans without importing project dependencies. Run `anchor7 maps --write`, `anchor7 regression`, `anchor7 smoke`, then `anchor7 --strict check`. Stop on failure. If an earlier check reports CY02, refresh stale stages in this order and repeat the check.

Use `anchor7 --strict --format json accept --compact` by default. Compare `candidate_id` and `review_id` with `review.candidate_id` and `review.run`. For CY05 inspect `citations[target].cited`, `events` and `latest_regression`. Keep the proof of the behavior (e.g. `acquired=false`) and also cite the latest applicable regression entry. For recurring failures use `anchor7 diagnostics --summary` and inspect recent outcomes with `anchor7 diagnostics --limit 10`.

The reviewer checks the actual diff and fresh evidence before writing reasoned verdicts in anchor/review.xml. Request full JSON with `anchor7 --strict --format json accept` only when needed for detailed review, diff, evidence or deeper diagnosis. Extract relevant sections rather than loading large reports into context. Set `candidate_id` and `run` to the reviewed candidate and review IDs, then repeat compact acceptance. For independent acceptance restore the CI receipts and log, set candidate_id on the review and use `anchor7 accept --require-attestation` with ANCHOR7_TRUST_GITHUB pinned outside the project. Require exit 0.

Use ANCHOR7 Handoff for every task, not only when switching sessions. At the start of resumed work, run `anchor7 handoff list` and `anchor7 handoff resume [name]`; reconcile stale notes with live files. Before every final response, save a concise summary with goal, completed work, decisions, changed files, blockers/open questions and a concrete next step using `anchor7 handoff save [name] ...`. Then run `anchor7 handoff resume [name]`; reconcile and save again if it reports STALE. Keep notes actionable, not a transcript, so the next session need not reread the conversation.
