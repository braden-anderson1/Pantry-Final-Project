# Bug Log

Format: Bug (as observed) | How it was found | Fix (as applied)

| Bug | How found | Fix |
|-----|-----------|-----|
| Config header regex read `API Key: foo-9001`-style values as new section headers | Milestone 1 unit tests; key values ending in dash+4 digits got swallowed | Header pattern now excludes colons (`[^:]+?`); headers checked before field lines (M1) |
| http_request used `requests.request()` so tests patching `requests.post/get` couldn't intercept | Milestone 2 mocked tests failed on real-network attempts | Transport dispatches to `requests.post`/`requests.get` directly (M2) |
| Kroger `products()` re-resolved the store location on every call, doubling API traffic | Milestone 2 test recorded unexpected extra call | Callers pass an explicit `location_id`; `nearest_location()` result is cached 30 days (M2) |
| Alias-table entries written as bare strings iterated character-by-character ("basmati" -> "b"...) | M4 regression check found non-tuple values after aliases like scallions were missed | `_RAW_ALIASES` normalized to tuples at module load; regression check added (M4) |
| Shallow `dict(RECIPE)` copies in tests shared the ingredients list, so one test's appends poisoned later tests | M4 suite failed in unrelated tests with phantom "dragonfruit" | Tests deep-copy the recipe fixture (M4) |

| Alias matching only worked one way: inventory "scallions" never matched recipe "green onions" (the proposal's own example); synonym-to-synonym never matched | Proposal-alignment sweep (2026-11-29), probe of `match_all` | Both sides reduced to their canonical name before comparing |
| "tomatoes"/"potatoes"/"berries" didn't match their singulars | Code review | `normalize_name` handles -oes / -ies / -ie |
| Typed quantity / days_left could be lost in the inventory editor (no column types; blank rows used None) | Browser test | Editor declares `datatype`; new rows start with typed blanks |
| Inventory "Remove selected" deleted the wrong row on a second removal (stale row indices); clicks could only add to a selection | Independent code scan | Selection resets after remove/scan/confirm; clicking a row again unselects it |
| Cheaper-swap savings were inflated: the "before" total priced staples (salt, oil) that the "after" total skipped | Code review | Both totals go through `verify_recipe`; `ingredient_prices` skips staples |
| Cheaper swaps didn't keep macros intact when no targets were set (chicken -> tofu could pass) | Proposal check ("keep the macros intact") | Swaps are held to the original recipe's per-serving macros (15%) |
| Recipe cost priced whole packages (a pinch of rice = a whole bag) | Code review | Cost pro-rated by grams used from the Kroger package size; unknown size -> full price; out-of-pocket "to buy" cost shown separately |
| "Daily" macro targets were applied to every single meal (2000 kcal per serving) | Code review | Daily targets split across 3 meals |
| Macro prompt said "energy_kcal=600g" | Code review | Prompt says "calories 600 kcal, protein 40 g" |
| Empty recipes, 0 g or NaN quantities could be VERIFIED (NaN slipped through every comparison) | Independent code scan + probe | Inventory check fails missing/non-finite quantities; NaN macros fail targets |
| USDA outage (5xx/429) crashed recipe generation | Independent code scan | Macro check becomes "unavailable" with the reason |
| Retry feedback crashed when USDA lacked protein/carbs/fat for an ingredient | Independent code scan + probe | None nutrients format as 0 |
| Every user shared one "last recipe"; Swap acted on a stale recipe after a failed generate; dropdowns kept old ingredients after a swap | Independent code scan | Per-session `gr.State`; dropdowns refreshed after every revision |
| Meal plan produced the same recipe every day and only from inventory, so the shopping list was nearly always empty | Proposal check (grocery planning) | Each day is told what was already planned; optional "allow a few new ingredients to buy" (on by default) with to-buy verified for price |
| One failed day lost the whole meal plan; shopping list used the newest plan in the DB instead of this session's | Independent code scan | Days generated so far are kept and saved; list built from the session's plan |
| Shopping-list grouping never used the LLM (proposal says it does); embeddings passed in were ignored | Proposal check + code scan | Keyword table first, LLM places the rest in one validated call (falls back to "other"); embeddings forwarded |
| Reverse Engineer said "you have" 1 egg for a 300 g egg recipe; retried 3x when a key was missing | Independent code scan | Quantity-aware have/short/to-buy ("buy 250 g more"); stops on unavailable checks |
| Generic "Could not reach the vision service" for every error | Code review | Errors name the real cause (missing key, USDA/Kroger down, ...) |
| 6 tests failed on Windows (files written in the OS default encoding) | Ran the suite on Windows | Tests write UTF-8 explicitly |
| Embedding fallback matched "white pepper" to inventory "white rice" (shared word scored ≥ 0.92) | Live run against class Qwen + Nemotron | Embedding matches rejected when names share a word but differ in head noun ("chicken thigh" ≠ "chicken breast"); containment ("cheddar"/"cheddar cheese") still allowed |
| LLM-styled names missed the inventory: "Large Eggs", "Scallions (Green Onions)" went on the to-buy list | Live run (Reverse Engineer) | Names drop parentheticals, text after a comma, and leading size/prep words before matching |
| "6 count" eggs, "2 count" onions, "1 bunch" green onions treated as unknown → shopping list said to buy what you have | Live run (meal plan → shopping list) | count/ct/pcs units supported; per-item weight falls back to alias + head noun ("yellow onion" → onion); bunch weights table |
| "Suggest substitutes" always errored: Qwen answers "nothing fits" with `replacement: null`, which failed the schema 3× | Clicked it in the live UI | Schemas (substitutes + cheaper swaps) accept null; null/self replacements dropped |
| Cheaper swaps said "already the economical choice" when Kroger wasn't configured | Clicked it in the live UI | Reports that prices are unavailable and why |
| Cook Now printed the verification report twice | Live UI | Recipe panel omits the report when it has its own panel |
| Shopping list header counted partly-covered items as "fully covered" (4 lines + 10 covered of 11 needs) | Live UI | Fully covered = needs with no line left |
| Shopping list said "reduces the 150 g you already have" (unclear) | Live UI | "need 250 g, you have 150 g" |
| Saved-plan timestamps shown in UTC | Live UI | Shown in local time (stored as UTC) |
| Reverse Engineer "🛒 To buy" ran onto the "You have" line | Live UI | Blank line between them |
| USDA search returned HTTP 400 for names with parentheses ("Cooked Jasmine Rice (chilled)"), so the whole macro check was "unavailable" | Live USDA | Query drops parenthetical notes and text after a comma |
| Macros failed on "green onions": the top USDA hit was a branded product with no calories | Live USDA | Generic entries tried before branded; first of 3 with calories wins; Atwater energy (957/958) used when 208 is missing |
| USDA search picked wrong foods for plain names ("eggs" -> 571 kcal branded item, "cooking oil" -> plantain, "white rice" -> puffed rice) | Live USDA | Exact, ID-checked SR Legacy entries for ~30 common ingredients; rice = raw unless the name says cooked; search is the fallback |
| Kroger search sent raw LLM names; the Products API requires 3+ characters and at most 8 words, and notes like "(chilled)" polluted the fuzzy search | Kroger API spec | Same cleanup as USDA, trimmed to 8 words; too-short terms skip the call |
| A missing regular price fell back to `promo`, which Kroger sends as 0 when there is no sale, so an item could cost $0.00 | Kroger API spec | Zero is "missing"; falls back to the national price |
| "Best price" took the lowest sticker price, so a 2 oz packet beat a 3 lb pack | Kroger API spec review | Compared per gram when package sizes are known |
| Store lookup used the API's default 10-mile radius, so ZIPs outside town found no store | Kroger Locations spec | Radius widened to 50 miles (still nearest first) |
| Count packages ("12 ct" eggs) had no gram size, so 100 g of eggs was charged the whole $1.79 dozen | Live Kroger | Counts x typical item weight (egg 50 g) -> $0.30; also used for per-gram best price |
| Cheaper swaps showed only "no swaps found" when every proposal failed, hiding that it had checked them (e.g. chicken thighs for salmon saved $5.23 but cut protein below tolerance) | Live Kroger | "Checked and rejected" list with the reason for each |
| Cook Now ignored how much you have: with 100 g chicken in the inventory, VERIFIED recipes used 200–300 g (the prompt listed names only; the inventory check compared names only) | Bug bash 2026-11-30, live recipes with USDA + Kroger keys | Prompt shows each item's amount and says never to exceed it; the inventory check fails "recipe uses 300 g of 'chicken breast' but you only have about 100 g" (10% slack for count estimates; unknown amounts like "1 jar" are never guessed; meal plans may exceed stock because the rest goes on the shopping list). `tests/test_bug_bash_2026_11_30.py` |
| Inventory in lb / oz / cups / tbsp / gallons / dozen counted as zero, so the shopping list said to buy 900 g chicken when you owned 2 lb | Bug bash 2026-11-30, browser test of Meal Plan & Groceries | `to_grams` converts US mass and volume units and "dozen"; vague units (jar, tub, package) stay unknown. `tests/test_bug_bash_2026_11_30.py` |
| An invented ingredient (e.g. saffron) was shown without any retry whenever USDA or Kroger was "unavailable" (missing key or no store ZIP) | Bug bash 2026-11-30, fake-model probe | The loop stops only when no check actually *failed*; feedback to the model lists only failed checks (never "set USDA_API_KEY"). Same for Swap/Remove. `tests/test_bug_bash_2026_11_30.py` |
| "300 g white rice, note: cooked and cooled" was macro'd as raw rice (1,095 kcal instead of ~390) and still VERIFIED | Bug bash 2026-11-30, live recipes | **Partly fixed:** the prompt defines quantity_g as the UNCOOKED weight; live, the model then gave raw weights in most runs, but still sometimes writes e.g. 200 g rice with the note "use day-old cooked rice". Open: a structured cooked/raw field in the recipe schema (team decision). A keyword check on notes was tried and dropped: "uncooked; cooked weight approx. 250 g" fooled it. `tests/test_bug_bash_2026_11_30.py` |
