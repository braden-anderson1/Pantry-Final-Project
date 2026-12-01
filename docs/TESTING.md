# Testing

Methodology:

- Automated tests use pytest with **mocked external services** — no real
  network calls, no real keys. Run with `.venv/bin/pytest -q` from the repo
  root.
- There is a separate, clearly labeled **live smoke-test script** that uses
  the real class endpoints, USDA, and Kroger (added in Milestone 2, run only
  with real keys present and never as part of CI or the unit suite).
- The matrix below records actual results only for things that were actually
  run. Anything not yet run is marked "not run yet" and never claimed as
  passed.

## Feature matrix

| Feature | Inputs | Expected behavior | Actual result |
|---------|--------|-------------------|---------------|
| 1. Inventory scan | fridge/pantry photos (multi-upload) | structured editable list; only confirmed items saved; resize before sending | **RUN**: 6 unit tests (db + scan + UI helpers); live e2e through the UI API: 1x1 PNG → "Found 0 item(s)" (correct), manual row → confirmed → saved, cleared. Photos never written to disk. |
| 2. Cook Now | inventory + heat slider + use-soon toggle + substitutions | recipes from inventory+staples ONLY; verify before showing; regenerate on failure | **RUN**: 16 unit tests (prompt, verification loop, scaling, substitutions); live: VERIFIED recipe via API with real USDA macros + Kroger total; impossible-target case honestly UNVERIFIED after 3 attempts. |
| 3. Reverse Engineer | restaurant dish photo | dish id + home recipe + have/missing/to-buy | **RUN**: 7 unit tests; live: synthetic dish image → identified ("Soup with Dumplings"), recipe written, alias-aware comparison + to-buy produced; price check correctly flagged UNVERIFIED for no-price items. |
| 4. Macros | recipe with gram quantities | USDA-computed macros/serving; targets with tolerance | **RUN**: 14 unit tests (verify) + scaling tests; live: macros/serving shown as USDA-computed (e.g. 805 kcal); target 700±15% → VERIFIED after deterministic scaling; target violations reported with exact numbers. |
| 5. Grocery planning | 1–7 days of meals | merged, normalized, inventory-subtracted, section-grouped; drop-check | **RUN**: 26 unit tests (units, aggregate/merge/alias, subtraction, sections, drop-check); live: 12 needs → 3 lines, 9 covered, section-grouped. Staple drop-check bug found live, fixed, regression-tested. |
| 6. Budget | recipes + budget + store ZIP | Kroger cost, out-of-pocket, over-budget flags, re-verified swaps | **RUN**: 8 unit tests (prices, swaps, verification gating); live: over-budget flag shown in reports ($16.02 > $15); swaps offered only when verified+cheaper (USDA rate-limit bursts surface as recoverable messages). |
| 7. Verification layer | any generated recipe | inventory/macros/price checks, regenerate ≤3×, UNVERIFIED fallback | **RUN**: 14 unit tests; live: VERIFIED and UNVERIFIED paths both observed; report shows attempts, per-check status, sources, unresolved errors; UNVERIFIED never shown as verified (asserted by design + tests). |

## Failure cases

| Failure case | Inputs | Expected behavior | Actual result |
|--------------|--------|-------------------|---------------|
| Bad/unreadable image | corrupt or empty upload | clear recoverable error; app keeps running | **RUN**: unit test (ScanError "Could not read image"); live: 1x1 non-food image scanned without crash ("Found 0 item(s)"), scan handler returns friendly message on any exception. |
| Missing API key | no USDA/Kroger key configured | macros/prices say "unavailable", never invented numbers | **RUN**: unit tests (USDAMissingKeyError, KrogerMissingKeyError → check status "unavailable", recipe still passes as not-failed); UI shows unavailable messages in reports, the main-screen banner and the ⚙️ Help status. |
| Recipe fails verification | inventory-missing ingredient, macro/price violation | regenerate with specific errors; UNVERIFIED after attempts exhausted | **RUN**: unit tests (feedback loop, 3 attempts, UNVERIFIED report with errors); live: target violations regenerated 3× then shown UNVERIFIED with exact errors ("energy kcal is 1848.4 kcal, target is 700.0 kcal /- 70.0"); ingredient-missing path exercised in the same live runs. |

## Unit-test coverage so far

| Area | Tests | Result |
|------|-------|--------|
| Config: .env loading, env precedence, missing file | 6 | 6 passed |
| Config: secret redaction (repr, redacted(), redact()) | 5 | 5 passed |
| Config: class-endpoints parsing, missing port/file | 4 | 4 passed |
| SQLite cache: roundtrip, TTL, namespaces, persistence, clear | 10 | 10 passed |
| Qwen client: JSON+schema validation, repair/retry, temp clamp, thinking off, vision parts, 429/timeout recovery, redacted errors | 11 | 11 passed |
| Embeddings client: shape, retry, redacted errors | 3 | 3 passed |
| USDA client: search mapping, caching, per-100g macros, 429 retry, missing key, redacted errors | 6 | 6 passed |
| Kroger client: token reuse, OAuth2 shape, location cache, products, cheapest price, missing creds, 429 retry | 8 | 8 passed |
| Client factory: wiring, missing endpoints file | 2 | 2 passed |
| Ingredient matching: normalization, exact/alias/plural, staples, embedding fallback + batching, threshold | 12 | 12 passed |
| Verification: pass, inventory failures, alias resolution, macro targets ±tolerance, missing USDA data, unavailable keys, budget, unpriced ingredients, error aggregation | 14 | 14 passed |
| Cook Now: prompt, heat/use-soon, verification loop + feedback, scaling math, substitutions | 16 | 16 passed |
| Reverse Engineer: identification, comparison (aliases), to-buy, full flow | 7 | 7 passed |
| Grocery planning + units: merging, subtraction, sections, drop-check, conversions | 26 | 26 passed |
| Budget & swaps: prices, mechanical swap, re-verified cheaper swaps (macro + price gating) | 8 | 8 passed |
| Targets: MacroTargets, DB settings (targets/budget/zip), saved plans | 11 | 11 passed |
| **Total** | **175** | **175 passed** (final run 2026-11-25) |

Run: `.venv/bin/pytest -q` → 175 passed (final run 2026-11-25), no network, no real keys.

## Live smoke test (Milestone 2, 2026-11-24)

`scripts/smoke_test.py` against the REAL class endpoints, USDA, and Kroger
(real keys, nothing printed): **8/8 passed** — qwen chat_json ({"ok": true},
thinking off), qwen vision (1x1 red PNG → "red"), embeddings (2 vectors,
dim 2048), USDA search "milk", USDA nutrients fdc 169999, Kroger location
(ZIP 80202 → King Soopers Union Station), products, best price ($2.59 milk).

## Runtime QA follow-up (2026-11-29)

The milestone results above are historical. Subsequent runtime QA found eight
issues; the report-only PR is #1. Fix validation and the remaining live-service
limitations are documented in `docs/QA_FIX_VALIDATION.md`.

**Verification policy change:** unavailable USDA/Kroger checks now produce
UNVERIFIED, not a passing verdict. VERIFIED requires inventory, macros, and
price checks to all be `ok`. Missing prerequisites are shown as actionable
errors; generation/revision does not repeatedly ask the LLM to fix missing
service configuration. The older failure-case row describing unavailable
checks as passing no longer describes the current behavior.

Saved-plan verification is a dated snapshot, not a fresh check against current
stock or prices. Legacy plans remain readable but have no verification snapshot.

## Proposal-alignment sweep (2026-11-29)

A code review plus an independent scan against the project proposal found 19
more bugs (see docs/BUG_LOG.md). Each fix has a regression test in
`tests/test_proposal_alignment.py` (43 tests; 38 of them fail on the code
before the fix, the other 5 pin behaviour that must not change).

- Full suite: **269 passed** at that point — on Windows too, with no `PYTHONUTF8` needed.
- Browser check: Inventory → Add empty row (now "+ Add row") → typed "rice / 500 / g" → Confirm
  → inventory shows 500 g.
- Pro-rated prices depend on Kroger returning a package size; when it
  doesn't, the full package price is used.

## Live run (class Qwen + Nemotron, no USDA/Kroger keys)

The app was run against the live class endpoints (`scripts/smoke_test.py`:
Qwen chat, Qwen vision and Nemotron embeddings all PASS; USDA/Kroger skipped)
and every tab was clicked through in a browser: scan, Cook Now (generate,
substitutes, remove ingredient, cheaper swaps), Reverse Engineer (upload →
recipe → have/to-buy), 3-day meal plan → shopping list, Saved plans,
Targets & Budget, Settings/Help. Ten more bugs turned up (bottom rows of
docs/BUG_LOG.md), all fixed with regressions in
`tests/test_live_run_findings.py`.

- Full suite: **433 passed** on Windows. Cook Now preferences
  (`tests/test_cook_preferences.py`: build-it-around items, idea, Surprise
  me, servings incl. the servings slider) and kitchen features
  (`tests/test_kitchen_features.py`: I Cooked This, diet & allergy rules on
  generation / revisions / cheaper swaps, cost per serving, specific scan
  names). Live: potato + ground beef for 4 and "potato with some protein"
  came back VERIFIED; vegetarian + dairy-free with beef and cheese in stock
  gave a verified bean-and-potato recipe ($0.97/serving); a ground-beef base
  with a vegetarian diet is refused up front; I Cooked This took 2 kg → 1.2
  kg potatoes, 3 → 2 onions and reported a "bag" item it couldn't convert;
  a 3-day vegetarian plan for 4 was fully VERIFIED with $/serving shown.
- With no USDA/Kroger keys every recipe is correctly UNVERIFIED (macros and
  price "unavailable"); inventory checks pass.
- With a USDA key: three more bugs found and fixed (last BUG_LOG rows).
  Macros now pass for Cook Now, all 3 meal-plan days and Reverse Engineer;
  Cook Now's 990 kcal/serving matches a hand calculation from the USDA
  entries within 1 kcal.
- Kroger client checked against the official Products and Locations API
  specs (`tests/test_kroger_spec.py`, fake HTTP with spec response shapes);
  four mismatches fixed.
- With Kroger keys (ZIP 80202, King Soopers Union Station): smoke test
  8/8. Cook Now returns fully VERIFIED recipes (inventory + USDA macros +
  Kroger prices), e.g. $5.87 and $8.10 estimated cost; chosen products and
  package prices checked by hand. Cheaper swaps found a verified saving and
  lists rejected proposals with reasons. Two more bugs fixed (last
  BUG_LOG rows).

## Known limitations

Live class-model, USDA, and Kroger behavior was not revalidated during this QA
follow-up because the isolated clone lacked the endpoint handout and API keys.
The earlier live-test claims above were not repeated by this review.
