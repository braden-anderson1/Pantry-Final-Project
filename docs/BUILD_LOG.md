# Build Log

What was built per milestone, and anything that changed from the original
brief. Use this for the presentation slides.

## Milestone 1 — Project skeleton (2026-11-24)

Built:
- Repo layout: `pantry/` package, `tests/`, `docs/`, `pytest.ini`,
  `.gitignore`, `.env.example`, `requirements.txt`, README stub.
- Config loader (`pantry/config.py`):
  - `.env` / environment loading via python-dotenv (`load_settings`); real
    environment variables win over the file.
  - `Settings` dataclass with `repr=False` secret fields so `str()`/`repr()`
    can never leak; `Settings.redacted()` for human-readable output.
  - `redact()` utility that masks known secrets and common key shapes
    (`sk-…`, `key=…`, `client_secret=…`) for logs and error messages.
  - `ClassEndpointsFile` parser for the `class-endpoints.txt` handout
    (section headers `Name — port`, `Base URL` / `API Key` / `Model` lines),
    with clear `ClassEndpointsError` when the file or a port is missing.
    Parser verified against the real handout with keys masked.
- Tests: 15 pytest tests, all offline/mocked (no network, no real secrets).

Changes from the brief: none so far.

## Milestone 2 — Service clients (2026-11-24)

Built:
- `pantry/cache.py` — SQLiteCache (WAL, thread-safe, TTL on read, JSON helpers).
- `pantry/clients/base.py` — HTTP transport with timeouts, exponential-backoff
  retries (429/5xx/network), redacted error messages, `ServiceError` hierarchy
  incl. `MissingKeyError` for the "unavailable" UI path.
- `pantry/clients/qwen.py` — Qwen3.6-35B chat/vision client: `reasoning_effort:
  "none"` disables thinking (verified live, 0 reasoning tokens), temperature
  clamped to 0–0.3, `response_format: json_object`, `chat_json` validates
  against a JSON schema and repairs/retries (default 3 attempts) on malformed
  or schema-invalid output.
- `pantry/clients/embeddings.py` — Nemotron embeddings via OpenAI-style
  `POST /v1/embeddings` (dim 2048, verified live). Base URL has no /v1 suffix.
- `pantry/clients/usda.py` — FoodData Central: search + per-100g macros
  (nutrient numbers 208/203/205/204), cached 30d/90d; missing key →
  `USDAMissingKeyError`.
- `pantry/clients/kroger.py` — OAuth2 client-credentials token (cached near
  expiry), store-by-ZIP lookup, product search, cheapest-price helper; missing
  credentials → `KrogerMissingKeyError`.
- `pantry/clients/__init__.py` — `build_clients(settings)` wiring + shared
  cache; raises `ClassEndpointsError` when the handout is missing.
- `scripts/smoke_test.py` — clearly labeled LIVE smoke test (real endpoints;
  prints no secrets; skips missing-key services).
- `scripts/credential_sweep.py` — whole-project credential scan (exit 0 clean).

Request formats discovered from the servers' /openapi.json (both vLLM):
9001 `/v1/chat/completions`, 9002 `/v1/embeddings` (plus NIM-style /v2/embed
unused).

Changes from the brief: none. Port 9000 never used; 9001/9002 only.

Testing:
- 56 unit tests (41 new), all mocked, no network: cache persistence/TTL,
  retry/repair logic, schema validation, redaction of keys from all error
  messages, missing-key errors, OAuth2 shape, caching behavior.
- Live smoke 2026-11-24: 8/8 passed — chat_json, vision (1x1 red PNG →
  "red"), embeddings (2x2048), USDA search + nutrients, Kroger location
  (King Soopers Union Station, Denver 80202), products, best price ($2.59).

## Milestone 3 — SQLite schema + inventory scan UI (2026-11-24)

Built:
- `pantry/db.py` — PantryDB (SQLite, WAL, thread-safe): `items` table (only
  confirmed items are written), `staples` table seeded with defaults (salt,
  water, cooking oil, black pepper, sugar), add/list/update/delete/clear.
- `pantry/scan.py` — photo pipeline: EXIF-aware resize (max side 1024) before
  sending, data-URL encoding, structured vision prompt + schema, candidate
  normalization (type coercion; pandas NaN treated as blank so a blank edit
  cell can never save as the item "nan"), `confirm_rows` saves only
  name-bearing rows.
- `pantry/ui.py` — Gradio 6 Blocks app, 7 tabs (6 placeholders labeled with
  their milestone). Inventory tab: multi-photo upload, scan, editable
  Dataframe (add row / remove selected / clear), confirm & save, inventory
  table with remove/clear, staples editor (comma/newline separated, saved to
  DB). Errors are recoverable messages, never crashes.
- `run.py` — launcher; app still opens with a warning banner if the class
  endpoints file is missing.
- Deps: gradio 6.32.0, pillow 13.0.0 (pinned).

Gradio 6 notes (painful, now documented): event data (SelectData) is only
injected into handlers whose parameter is type-hinted `gr.SelectData`; the
old "first arg is evt" convention warns and drops the event. `get_config()`
is gone — component introspection uses `get_config_file()`.

Changes from the brief: none. Only confirmed rows persist; photos are never
saved to disk.

Testing:
- 81 unit tests (25 new): DB persistence/TTL/normalization, scan pipeline,
  UI structure (7 tabs) + helpers.
- Live headless end-to-end through the running app (gradio_client):
  upload 1x1 PNG -> /do_scan returned "Found 0 item(s)" (real vision model;
  correct — a red pixel is not food); /do_confirm saved a manual row to
  SQLite; /do_clear_inventory worked. Server then stopped.

## Milestone 4 — Ingredient matching + verification layer (2026-11-24)

Built:
- `pantry/matching.py` — matching pipeline: exact (case/whitespace/plural
  normalized both sides) -> curated 73-entry alias table (scallions->
  green onions, butter->unsalted butter, ...) -> Nemotron embeddings
  fallback in ONE batched request, with a documented threshold.
- `pantry/verify.py` — verification layer: `verify_recipe(...)` runs the
  inventory check (every ingredient in inventory or staples, else specific
  error), macro check (USDA per-100g x grams, per serving; targets with
  tolerance; unavailable-not-failed when the key is missing), and price
  check (Kroger best price per ingredient; staples cost $0; budget limits;
  unavailable-not-failed when credentials are missing). Report carries
  per-check status, errors for regeneration, totals, attempts, sources.

IMPORTANT MEASURED FINDING (embedding threshold): Nemotron embeds ALL food
terms in a ~0.73-0.90 band — salt~sugar scores 0.900 while whole milk~milk
scores only 0.808. No moderately low threshold separates true from false
matches, so embeddings are used only at >= 0.92 (above every measured
unrelated pair), and the alias table carries the common name variants
(exact, never guessed). Full measurement table: docs/SOURCES.md.

Changes from the brief: none — exact+alias first, embeddings with documented
threshold, regenerate-on-failure owned by the callers (Cook Now, M5).

## Milestone 5 — Cook Now (2026-11-24)

Built:
- `pantry/cook.py` — recipe generation constrained to inventory+staples with
  gram quantities; regenerate-on-failure loop feeding the verification
  layer's SPECIFIC errors back to the model (default 3 attempts); heat
  slider prompt (0-5); use-it-soon mode (items sorted by days_left, None
  sorts last); substitutions (`revise_recipe` + `suggest_substitutes` drawn
  from inventory); deterministic `scale_to_targets` — macros are linear in
  grams, so a uniform portion-scale factor (chosen from the most-constrained
  macro) fixes portion size without a model; composition stays the model's
  job via feedback that now includes per-ingredient USDA macro rows.
- Cook Now tab: slider, use-soon toggle, recipe + verification report
  rendering (✅ VERIFIED / ⛔ UNVERIFIED, never the reverse), swap/remove
  controls, substitute suggestions, loading via button spinners.

Live (2026-11-24): recipe VERIFIED on attempt 1 through the API (inventory
✅, USDA macros ✅, Kroger $11.74 ✅). With impossible targets (protein 35 g
at 650 kcal on a carb-heavy inventory) the layer correctly stayed UNVERIFIED
with specific errors after 3 attempts — the anti-hallucination guarantee
working as designed.

## Milestone 6 — Macros and targets (2026-11-24)

- `pantry/targets.py` — MacroTargets (disabled/per_meal/daily, tolerance);
  stored in DB settings; converted to verify_recipe kwargs at use time.
- DB `settings` table: targets, per-recipe budget, store ZIP (persisted;
  applied to the Kroger client at startup and overridable in the tab).
- Targets & Budget tab: store ZIP + store-lookup feedback, macro target
  fields + tolerance, budget field; Cook Now reads them at generation time.
- Budget/macro violations are verification FAILURES with exact numbers
  ("energy kcal is 1848.4 kcal, target 700.0 +/- 70.0"); energy target
  reached deterministically via scaling when composition allows.
- Live: targets 700±15% -> VERIFIED (805 kcal) after scaling; a 4-field
  unachievable target set honestly ended UNVERIFIED.

## Milestone 7 — Reverse Engineer (2026-11-24)

- `pantry/reverse.py` — photo -> dish identification (vision, JSON schema)
  -> home-cookable recipe (not inventory-constrained; that is the point) ->
  HAVE / MISSING / to-buy comparison via the matching pipeline (aliases
  included) -> macros+price verified (inventory is a comparison here, not a
  gate).
- Reverse Engineer tab: photo upload, dish card, recipe + report, to-buy
  list. Live e2e on a synthetic dish image: identified, recipe written,
  comparison produced, pricing correctly left UNVERIFIED for no-price items.

## Milestone 8 — Grocery planning (2026-11-24)

- `pantry/units.py` — unit conversion for inventory subtraction (g/kg/ml/l
  exact; documented per-item grams for countable "each" items; unknown units
  keep the full need — no guessing).
- `pantry/grocery.py` — aggregate (grams by ingredient) -> merge (canonical
  alias grouping; canonical_of added to matching) -> subtract inventory
  (staples always covered at $0) -> group by store section (produce, dairy,
  meat, frozen, bakery, pantry, other) -> HARD drop-check (every need is
  kept or explicitly covered; an assertion, not a comment).
- DB `plans` table; Meal Plan & Groceries tab (1-7 days, per-day verified
  recipes, plan saved, one shopping list). Live: 12 needs -> 3 lines, 9
  covered by inventory, section-grouped.
- Bug found by the drop-check during live use: staples were skipped but not
  marked covered -> fixed (covered.add) with regression tests.

## Milestone 9 — Budget and cheaper swaps (2026-11-24)

- Budget limits enforced inside verification since M6 (over-budget = failed
  price check with amounts) and shown per recipe/plan.
- `pantry/budget.py` — per-ingredient Kroger prices; LLM-proposed cheaper
  swaps for the most expensive ingredients; EVERY proposal re-verified
  (macros within tolerance + actually cheaper at the store); only verified
  swaps are offered. Water-for-milk-style staples swaps legitimately pass
  (they are cheaper); unpriced replacements fail verification.
- Cook tab "Suggest cheaper swaps" button; transient USDA rate limits
  surface as recoverable messages.

## Milestone 10 — Polish, saved items, documentation, final e2e (2026-11-25)

- Saved tab: saved meal plans (SQLite, survives restarts) — view/delete.
- Settings/Help tab: service status (configured/unavailable, credentials
  never displayed), in-app help.
- README.md: full setup (free keys, .env, class handout), architecture,
  model/API stack, per-feature "how to try it" table.
- docs/USER_GUIDE.md: non-technical walkthrough with screenshots captured
  from the running app (docs/images/, original captures).
- docs/TESTING.md: feature matrix + failure cases all filled with ACTUAL
  results (unit + live), not claims; docs/BUILD_LOG.md M1-M10; docs/SOURCES.md
  incl. the measured embedding-similarity table; BUG_LOG entries.
- scripts/credential_sweep.py tightened to also collect CLIENT_ID-style
  values; sweep run clean before hand-off.
- Final: 175 unit tests pass; live smoke 8/8; credential sweep OK; app
  launches and every tab is reachable.

Changes from the brief: none of substance. Notes for the record:
- Daily targets are applied per serving at recipe level; the full daily
  total across a plan is printable via each recipe's report (plan-level
  daily summation was out of scope for the 1-7-day generator).
- Reverse-Engineered recipes may include non-inventory ingredients by
  design (that is the to-buy list); their macros/prices are still verified.
- Screenshots are limited to two tabs because the local browser harness is
  unstable; they are real captures of the finished app.





## Bug bash and fix branch — Marco Schanz (2026-11-30)

Contributed by Marco Schanz, with Claude (Anthropic) as the coding and
testing assistant. Branch: `feat/loading-overlay-target-check`.

- Live bug bash of every tab against the real class models, USDA and
  Kroger, on main from 6e77f97 through 29df98e; findings were shared with the
  team in the "Pantry Bug Test Report" doc and fed several fixes on main.
- App-wide loading overlay replacing Gradio's per-component timers
  (`pantry/ui.py`).
- Warning for macro targets that can't add up (`pantry/targets.py`; shown
  on Targets & Budget and Cook Now).
- Tests: 5 new (`tests/test_target_consistency.py`); full suite 457
  passed; credential sweep OK.
