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
