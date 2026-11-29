# Runtime QA fixes — validation

Date: November 29, 2026

Baseline: `6e77f9746526632b94983d42a57d66412b576246` (175 passing tests).
The baseline findings are in report-only PR #1. This fix branch is based on
`main` independently of that report branch; neither PR needs to be merged first.

## Changes

| Report finding | Fix | Regression evidence |
|---|---|---|
| 1. Disconnected inventory editor | Actions now read/write the visible Dataframe; confirm clears it | UI wiring/callback test plus Chromium add/edit/confirm/reconfirm/clear |
| 2. Unknown/zero stock hides grocery needs | Only usable positive finite quantities subtract from requirements | Parameterized unknown/zero/negative/non-finite/unsupported-unit tests |
| 3. Unavailable checks reported VERIFIED | All three checks must be `ok`; missing prerequisites are actionable errors | Verifier regressions, selected-store missing-key case, generation/revision early-stop tests |
| 4. Revisions drop constraints | Swap and Remove pass the saved macro targets and budget | Both real UI callbacks tested with intercepted revision boundary |
| 5. Duplicate stock not combined | Canonical/alias inventory rows are aggregated before subtraction | Duplicate, alias, partial, and mixed-known/unknown stock tests |
| 6. Saved selector stale | Choice updates run on load/tab selection/plan completion/deletion | Callback/component update tests and Chromium view/delete checks |
| 7. Saved recipes incomplete | Render instructions; persist report snapshots with additive SQLite migration | Snapshot round-trip/reopen, legacy schema migration, legacy display, generation persistence |
| 8. Saved targets invisible | Initialize and refresh controls from saved target settings | Callback/control tests and Chromium save/reload assertions |

## Actual execution

```text
.venv/bin/pytest -q
226 passed in 3.72s

.venv/bin/python -m compileall -q pantry tests
exit 0

git diff --check
git diff --cached --check
exit 0
```

Chromium exercised the app launched with its actual `run.py` on loopback port
7861. Seven browser checks passed:

1. Add produces a visible row and preserves manual edits when another is added.
2. Confirm persists the entered row and clears the visible editor.
3. Repeating Confirm does not duplicate saved rows.
4. Clear editor updates the visible table.
5. Saved macro-target mode and values survive browser reload and display correctly.
6. Saved selector lists a persisted plan; viewing shows its instructions and legacy snapshot warning.
7. Deleting the plan updates selector choices.

No uncaught browser page errors were recorded in this run. Screenshots and the
browser-check JSON remain in the local QA evidence directory, not the repo.

The new behavior tests were observed failing before their corresponding fixes.
An additional legacy-schema migration test verifies the additive migration is
idempotent and preserves existing recipes. Existing expectations that unavailable
checks could pass were deliberately changed to the stricter documented policy.

## Security/configuration checks

- Added-line scan found no hardcoded-secret assignments, `os.system`,
  `shell=True`, `eval`/`exec`, pickle deserialization, or SQL f-string execution.
- New SQL values are parameterized; migration SQL is static.
- Credential sweep printed `OK`, but collected 0 secrets in this environment;
  this is not an exhaustive credential audit.
- No credentials, QA databases, uploaded photos, local screenshots, or disposable
  repro scripts are part of the change.

## Limits and policy notes

- No live Qwen/Nemotron, USDA, or Kroger validation: the isolated clone has no
  endpoint handout or API keys. Service-dependent tests use explicit test fixtures.
- Browser testing covered desktop Chromium, not all browsers/mobile sizes.
- VERIFIED now requires all three checks to succeed. Without configured services,
  generated recipes remain UNVERIFIED; the model is not retried to fix missing
  verification configuration.
- Saved reports are labeled dated snapshots, not current stock/price checks.
  Pre-existing plans have instructions but no historical report to recover.
- This change addresses the eight reported findings, not an exhaustive audit of
  every application behavior or a claim of production readiness.
