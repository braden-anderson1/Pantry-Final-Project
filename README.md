# Pantry

**Pantry** is a photo-driven fridge-and-pantry app that reduces food waste.
Take a photo of your fridge, confirm what's actually in it, and Pantry does
the rest — verified recipes (Cook Now and Reverse Engineer), real macros from
USDA data, grocery plans, and budgets from real Kroger prices — without the
usual LLM failures of inventing ingredients, macros, or prices. Every recipe
must pass a verification layer (inventory, macros, price) before it is ever
shown as verified.

## Why

Food waste is mostly "I forgot what I have" and "I don't know what to make
with it." Pantry starts from a photo, lets you confirm reality, and only then
generates — then *checks* — every suggestion against your inventory, a
nutrition database, and real prices, regenerating anything that fails.

## Features

1. **Inventory scan** — separate photo slots for the fridge, freezer and
   pantry → structured ingredient list (name, quantity, unit, days until
   bad), each item filed where its photo was taken; editable and
   confirmable, or typed in by hand (g, kg, lb, oz, cups, each…). "My
   Kitchen" shows the confirmed items as cards grouped by storage,
   soonest-spoiling first. Pantry staples (salt, oil, water…) count as
   always available. Photos are resized before sending and never saved.
2. **Cook Now** — recipes from inventory + staples only; heat slider (0–5),
   ingredient substitutions drawn from inventory, use-it-before-it-goes-bad
   mode, verification report on every recipe. Optional preferences:
   cravings (base protein / base carb, listing only what you have),
   sweet ↔ savory, max cooking time, build it around chosen pantry items
   (verified as a `requested` check), a free-text idea ("potato with some
   protein"), Surprise me, and a serving count (quantities scale to it;
   macros are per serving and use the targets from Targets & Budget).
   **I Cooked This** takes the recipe out of the inventory afterwards.
3. **Reverse Engineer** — photo of a restaurant dish → home-cookable version
   with grams, compared against your inventory (have / missing / to-buy).
4. **Macros** — calories, protein, carbs, fat per serving computed from USDA
   FoodData Central (per 100 g × grams). LLM macro claims are never shown as
   facts. Per-meal targets, or daily targets split across 3 meals, with
   tolerance constrain generation. Carbs refill automatically so the goals
   add up, a live goal check warns about targets no recipe could meet, and
   **Balance for Me** fixes them.
   **Diet & allergies** (vegetarian, vegan, pescatarian, dairy-, gluten-,
   nut-, egg-, shellfish-free, plus a never-use list) are hard rules checked
   on every recipe and swap.
5. **Grocery planning** — 1–7 days of different meals (optionally adding a
   few ingredients to buy) → one shopping list: duplicates merged (aliases
   included), units normalized, what the inventory already covers
   subtracted, grouped by store section (keyword table first, the LLM places
   anything it can't).
   A hard drop-check guarantees nothing silently vanishes.
6. **Budget** — per-recipe cost from Kroger Products API prices at your
   store (ZIP lookup), pro-rated to the grams actually used, plus the
   out-of-pocket cost of anything to buy; over-budget flags; cheaper swaps
   proposed by the LLM, each re-verified to be cheaper AND to keep the
   macros (your targets, or the original recipe's macros within 15%).
7. **Verification layer** — every generated recipe is checked against
   inventory (exact/alias match, then Nemotron embeddings with a documented
   threshold), USDA macros, and Kroger prices. Failures regenerate with the
   *specific* errors (default 3 attempts); the best attempt is shown clearly
   labeled **UNVERIFIED** with its unresolved errors — never as verified.

## Architecture

```
pantry/
  config.py     settings loader (.env + class-endpoints.txt parser), redaction
  cache.py      SQLiteCache (TTL, thread-safe) for every API lookup
  db.py         PantryDB: items, staples, settings, saved plans (SQLite)
  scan.py       photo → resize → vision → candidates → confirm → inventory
  matching.py   exact → aliases → Nemotron embeddings (threshold 0.92)
  verify.py     verification layer: inventory / macros / price checks
  cook.py       Cook Now: generation, regenerate-on-failure, scaling, format
  reverse.py    Reverse Engineer: dish → recipe → have/missing/to-buy
  grocery.py    aggregate → merge → subtract inventory → group → drop-check
  units.py      unit conversion for inventory subtraction (grams)
  targets.py    macro targets (daily / per meal + tolerance)
  budget.py     per-ingredient prices + re-verified cheaper swaps
  diet.py       diet rules and never-use list (deterministic word checks)
  consume.py    "I Cooked This": subtract a recipe from the inventory
  text.py       show names literally in Markdown
  ui.py         Gradio 6 Blocks app (8 tabs; photos in pantry/assets/)
clients/
  base.py       HTTP transport: timeouts, retries, redacted errors
  qwen.py       chat/vision (port 9001, thinking off, schema-validated JSON)
  embeddings.py Nemotron embeddings (port 9002, OpenAI-shaped)
  usda.py       FoodData Central (search + per-100 g macros, cached)
  kroger.py     OAuth2 token, store-by-ZIP, products/prices (cached)
run.py          launcher
tests/          pytest suite — external services fully mocked (no network)
scripts/        smoke_test.py (LIVE), credential_sweep.py
docs/           USER_GUIDE, TESTING, BUG_LOG, BUILD_LOG, SOURCES, AI_USAGE
```

### Model / API stack

- **Qwen3.6-35B-A3B** (class endpoint, port 9001) — photo scanning, recipe
  generation, substitutions, cheaper swaps, shopping-list grouping.
  Thinking disabled (`reasoning_effort: "none"`), temperature 0–0.3, strict
  JSON validated against schemas, malformed output repaired/retried.
- **Nemotron-3-Embed-1B** (class endpoint, port 9002) — ingredient-name
  matching fallback (threshold 0.92; measured table in docs/SOURCES.md).
- **USDA FoodData Central** (free key) — macros per 100 g; every lookup
  cached in SQLite. Missing key ⇒ macros show **unavailable**, never
  invented numbers.
- **Kroger Products API** (free key, OAuth2 client credentials) — prices by
  ingredient at your store (ZIP lookup); every lookup cached.
- Port 9000 is reserved for Hermes and never used by the app. No paid or
  hosted services.

## Setup

Requirements: **Python 3.11** (3.12/3.13 likely fine; 3.14 is not — several
deps lack wheels).

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt   # pinned
```

On **Windows** (PowerShell):

```powershell
py -3.11 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python run.py
```

> **Graders:** USDA and Kroger are not class APIs. Test keys are provided via
> Canvas (never in this repo). Without them every recipe is honestly labelled
> **UNVERIFIED** (macros/prices "unavailable"); everything else still works.

### Get the free keys (no paid services)

1. **USDA FoodData Central** — sign up at
   https://fdc.nal.usda.gov/api-key-signup.html (key arrives by email).
2. **Kroger Products API** — register at
   https://developer.kroger.com/documentation/getting-started to get a
   client ID and client secret (OAuth2 client credentials).
3. Copy `.env.example` to `.env` and fill in `USDA_API_KEY`,
   `KROGER_CLIENT_ID`, `KROGER_CLIENT_SECRET`, and optionally
   `KROGER_ZIP_CODE` (or set the ZIP in the app's Targets & Budget tab):

```bash
cp .env.example .env   # then edit .env
```

Real keys live **only** in `.env`/your environment — never in code, docs,
commits, or logs. `.env` and `class-endpoints.txt` are git-ignored, and
`scripts/credential_sweep.py` verifies no project file contains a credential.

### Class endpoints

Keep the `class-endpoints.txt` handout from the course next to the repo root
(it is also git-ignored). It supplies the model endpoints and API key for
ports 9001/9002; the app reads it at runtime. If it is missing, the app still
opens with a warning banner and everything that does not need the LLM keeps
working.

## Launch

```bash
.venv/bin/python run.py
```

Then open **http://127.0.0.1:7860** in your browser. Full walkthrough:
**docs/USER_GUIDE.md**.

### How to try each feature

| Feature | Where | Try it |
|---------|-------|--------|
| Home | 🏠 Home tab | A guided **1 · Stock Your Kitchen → 2 · Set Your Goals (optional) → 3 · Cook** path with live status (items saved, what to use soon); the next step glows gold and each card's button jumps to that tab. The badges and "How Pantry Keeps It Honest" cards link to their sources. |
| Inventory scan | 🧺 Inventory tab | Add photos under **🧊 Fridge / ❄️ Freezer / 🥫 Pantry** → **📸 Scan Photos** → edit (or **➕ Add a Row** to type items) → **✅ Save to My Kitchen**. Only saved items are used. Remove items with **Choose Items to Remove**; **🧹 Clear Everything** asks twice. Staples are under **🧂 Pantry Staples**. |
| Cook Now | Cook Now tab | **✨ Make Me a Recipe** (pick a 🥩 base protein / 🍚 base carb craving, servings, spiciness, sweet ↔ savory and max cooking time; **♻️ Use What Spoils First**; **↺ Clear** to start over). Optional: **🥔 Build It Around** items from your kitchen (checked), **💭 Anything Else?** idea, **🎲 Surprise Me**. After cooking, **🍳 I Cooked This** takes the ingredients out of your inventory. Read the verification report next to it. **🔄 Change an Ingredient** to swap/remove, **💸 Make It Cheaper** for cheaper swaps. |
| Reverse Engineer | Reverse Engineer tab | Upload a restaurant dish photo → **🍽️ Make It at Home** → see what you have / to-buy. |
| Macros + targets | Target recipes → Targets & Budget tab | Every recipe shows macros/serving **from USDA** and cost per serving. **Diet & allergies** (vegetarian, vegan, gluten-free, nut-free… plus a never-use list) are hard rules checked on every recipe and swap. Set daily or per-meal targets with tolerance (carbs fill in, a goal check warns, **⚖️ Balance for Me** fixes impossible goals); recipes that miss them come back UNVERIFIED, not faked. |
| Grocery planning | 🗓️ Meal Plan tab | Pick 1–7 days, servings, cravings and taste → **🗓️ Plan My Meals** → **🛒 Build Shopping List** (merged, inventory-subtracted, section-grouped). |
| Budget | Targets & Budget + Cook Now | Set a per-recipe budget; over-budget recipes are flagged. **Make it cheaper → Find cheaper swaps** — every swap is re-verified for macros and price. |
| Saved plans | 📚 Saved tab | Every meal plan, with its recipes and verification snapshot. |
| Sources | ⚙️ Help tab | **📖 How Pantry Works** explains every check and links every source (USDA, Kroger, Qwen, Nemotron, EPA). |
| Verification report | any recipe block | ✅ VERIFIED vs ⛔ UNVERIFIED, attempts used, each check's status, sources, and the exact unresolved errors. |

## Tests

- Unit/integration suite (mocked external services, no network, no real
  keys): `.venv/bin/pytest -q` → 500+ tests (Windows:
  `.venv\Scripts\python -m pytest -q`).
- LIVE smoke test (real class endpoints + USDA + Kroger; prints no secrets;
  skip services whose keys are missing): `.venv/bin/python scripts/smoke_test.py 80202`.
- Credential sweep (must print OK before any hand-off):
  `.venv/bin/python scripts/credential_sweep.py`.
- Matrix and results: docs/TESTING.md.

## Docs

- docs/USER_GUIDE.md — first-time, non-technical user guide (with screenshots)
- docs/TESTING.md — test matrix, live results, known issues
- docs/BUG_LOG.md — bugs found and fixed
- docs/BUILD_LOG.md — what was built per milestone
- docs/SOURCES.md — every data source, the embedding threshold measurements
- docs/AI_USAGE.md — AI coding tools used, and where they got things wrong
