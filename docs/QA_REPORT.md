# Pantry — runtime QA and bug analysis

**Repository:** braden-anderson1/Pantry-Final-Project

**Revision:** `6e77f9746526632b94983d42a57d66412b576246` (`main`)

**Date:** November 29, 2026

**Environment:** isolated local clone, Python 3.11 virtual environment, repository-pinned dependencies, Playwright Chromium. App launched with its actual `run.py`; HTTP 200 at `http://127.0.0.1:7860/`.

## Executive summary

The app launches and **175/175 existing pytest tests pass**, but additional runtime probes reproduced **8 issues: 4 High and 4 Medium**. The highest priorities are the disconnected inventory editor, silently missing grocery needs, misleading verification verdicts, and constraints lost during recipe revisions.

This is an exploratory review, not a claim that every bug has been found. This report records the baseline before fixes. No production source changes are included in this documentation PR. The isolated local QA clone used standalone probes and disposable test data.

## Results summary

| # | Severity | Finding | Evidence method |
|---|---|---|---|
| 1 | High | Inventory action buttons update hidden state, not the visible editor | Actual browser + callback wiring |
| 2 | High | Unknown/zero inventory quantities silently remove items from shopping list | Executed application functions |
| 3 | High | Missing nutrition/pricing checks still produce VERIFIED | Executed verifier + renderer |
| 4 | High | Ingredient revisions omit saved macro targets and budget | Executed UI callback with intercepted revision call |
| 5 | Medium | Duplicate inventory rows are not summed | Executed shopping-list pipeline |
| 6 | Medium | Saved-plan selector does not refresh choices correctly | Executed callback/component processing + browser |
| 7 | Medium | Saved plans omit cooking instructions and verification data | Executed persistence + view callback |
| 8 | Medium | Saved macro targets are not reflected in controls | Actual browser + database/callback inspection |

## 1. Inventory buttons do not update the visible editor

**Severity/category:** High / Functional.

**Location:** Inventory tab; `pantry/ui.py:147–149,221–229`.

**Reproduction:** Start the app, open Inventory, click **Add empty row**. The browser contained zero table data cells before and after the request. The visible editor remains empty.

**Expected:** Add creates a visible editable row. Scanning populates the same visible editor; removing/clearing affects what is displayed; confirming clears it.

**Actual/root cause:** Add, Scan, Remove, and Clear write to `df_state`, not the `editor` Dataframe. No listener propagates state changes back to the editor, and manual editor changes are not wired back into state. Confirm reads the visible editor but clears only hidden state. Consequently these controls operate on a separate copy of the data. The scan manifestation is confirmed by callback wiring, not a live model scan.

**Impact:** Breaks the main scan → edit → confirm flow and the advertised manual-add fallback. If rows are entered using the Dataframe's own controls, confirm can leave them visible and allow accidental re-submission.

**Fix direction:** Use the visible Dataframe as the authoritative input/output, or explicitly synchronize both copies after every mutation.

**Evidence:** `inventory-add-row.png`; `browser-results.json`; `repro-results.json` (`editor_disconnected`). No uncaught browser JS error accompanied this failure.

## 2. Grocery needs disappear when quantity is unknown or zero

**Severity/category:** High / Functional, data correctness.

**Location:** Meal Plan & Groceries; `pantry/grocery.py:108–117`.

**Reproduction:** Run the actual shopping-list pipeline for a recipe requiring **100 g rice** and each of these inventory rows separately:

- rice, quantity 1, unit `bag` (unsupported conversion);
- rice, quantity unknown, unit unknown;
- rice, quantity 0, unit `g`.

**Expected:** Retain the full 100 g requirement when coverage cannot be established or stock is zero.

**Actual:** All three return `kept={}` and `covered={'rice'}`: no rice appears on the shopping list. The function's own docstring promises that unknown-unit items keep their full need.

**Root cause:** The code marks the need covered before conversion. When conversion yields None or zero, the `if grams and grams > 0` branch never runs and the need is never restored. The drop-check accepts membership in `covered`, so it does not catch the loss.

**Fix direction:** Only mark stock as fully covering a requirement after a valid quantity comparison; unknown/zero quantities should leave the need intact.

**Evidence:** `repro-results.json` (`grocery_unknown_or_zero`, three inputs).

## 3. Unavailable checks still produce “VERIFIED — every check passed”

**Severity/category:** High / Verification correctness.

**Location:** Cook Now verification; `pantry/verify.py:160–162,191–193,232–234`; `pantry/cook.py:373–375`.

**Reproduction:** Execute `verify_recipe` for an inventory-matched rice recipe with `usda_client=None`, `kroger_client=None`, a 500 kcal target and a $1 budget, then render the report.

**Expected:** A partial/unverified status that explicitly says macro targets and budget could not be checked.

**Actual:**

```
VERIFIED [inventory=ok, macros=unavailable, price=unavailable] attempts=1
✅ VERIFIED — every check passed
```

The detail rows do say unavailable, but the headline directly contradicts them.

**Root cause:** Passing means “no failed checks,” not “all required checks succeeded.” This is an intentional policy in the existing tests, but it contradicts the app's headline and README promise. With active targets/budget it can imply constraints were enforced when they were not.

**Fix direction:** Distinguish verified, partially checked, and failed verdicts; do not describe unavailable checks as passed. Require successful macro/price checks when their corresponding constraints are enabled.

**Evidence:** `repro-results.json` (`unavailable_verified`). No invented live API response was used: this directly executes the missing-client branches.

## 4. Swapping/removing ingredients drops macro and budget constraints

**Severity/category:** High / Functional, verification correctness.

**Location:** Cook Now substitutions; `pantry/ui.py:350–353`; revision defaults at `pantry/cook.py:279–309`.

**Reproduction:** Store a 500 kcal target and $1 budget in a disposable database, load a synthetic recipe through the real Generate callback, and invoke the real Swap callback while intercepting `revise_recipe` to inspect the call.

**Expected:** The revision receives the same saved targets and budget used for initial generation.

**Actual:** The revision call has **no keyword arguments**. Both `macro_targets` and `budget` therefore default to None and the downstream verifier does not enforce them. The Remove button uses the same function.

**Impact:** A revised recipe can violate user constraints without triggering the checks that applied to its original version.

**Fix direction:** Pass current `db.get_targets()` and `db.get_budget()` into every revision; refresh ingredient selectors/state after the revision as well.

**Evidence:** `repro-results.json` (`revision_constraints_dropped`). This is a deterministic UI-callback contract probe with a mocked generation/revision response, not a live LLM test.

## 5. Multiple inventory rows for one ingredient are not combined

**Severity/category:** Medium / Functional, calculation correctness.

**Location:** Grocery subtraction; `pantry/grocery.py:109–113`.

**Reproduction:** A recipe needs **150 g rice**. Inventory has two separately confirmed rice rows, **100 g each**. Run `build_shopping_list`.

**Expected:** No rice purchase: stock totals 200 g.

**Actual:** The list says to buy **50 g rice**, subtracting only the first 100 g row.

**Root cause:** `next(...)` picks only the first matching inventory record. Multiple scans or separate packages can legitimately create duplicate records.

**Fix direction:** Aggregate inventory quantities by canonical ingredient before subtraction, retaining conservative behavior for unconvertible units.

**Evidence:** `repro-results.json` (`duplicate_stock`).

## 6. Saved-plan selector does not update its choices

**Severity/category:** Medium / Functional, UX.

**Location:** Saved tab; `pantry/ui.py:678,699–711`; plan generation `628–629,665–666`.

**Reproduction:** Build the UI with an empty plan database, save a plan, execute the real refresh callback. It returns a plain list of plan labels. Passing this through the actual Dropdown postprocessor produces a warning that the list is not in its choices; the component's choices remain empty. Browser reload of the running app after insertion likewise showed an empty Saved plans field.

**Expected:** Newly generated plans appear as selectable options; deleting a plan removes its option. Reload should reconcile persisted plans.

**Actual/root cause:** Refresh and Delete return a plain list as the Dropdown **value**, rather than an update to `choices`. Also, generating a plan does not trigger a Saved-selector refresh at all. The UI's choices are built once at server construction time.

**Fix direction:** Return `gr.update(choices=..., value=...)` and trigger it after generation/deletion and when opening or reloading Saved.

**Evidence:** `repro-results.json` (`saved_dropdown_list_not_update`), `saved-dropdown.png`, `browser-results.json`. The exact warning was: “The value passed into gr.Dropdown() is not in the list of choices.”

## 7. Saved plans lose the useful recipe presentation and verification history

**Severity/category:** Medium / Functional, persistence.

**Location:** Plan saving `pantry/ui.py:628–629`; Saved rendering `684–697`; database schema `pantry/db.py:45–50`.

**Reproduction:** Persist a recipe with the instruction “Boil rice until cooked,” then invoke the real Saved view callback for its label.

**Expected:** A saved recipe remains cookable: instructions, ingredient quantities, and the promised verification information are available later.

**Actual:** View renders only the title, serving count, and ingredients. The instructions are stored inside recipe JSON but never displayed. Verification reports are not saved with recipes, so the original checks/macros/cost/verification verdict cannot be restored from the plan record.

**Fix direction:** Persist report snapshots with each plan entry, and render the full recipe plus a clearly dated verification snapshot (or offer explicit re-verification).

**Evidence:** `repro-results.json` (`saved_recipe_incomplete`).

## 8. Macro-target controls show disabled/zero despite saved active targets

**Severity/category:** Medium / UX, settings correctness.

**Location:** Targets & Budget; `pantry/ui.py:482–491,518–526`.

**Reproduction:** Persist a per-meal 500 kcal target, construct a fresh UI, and inspect its controls. Also open Targets & Budget in the browser with that saved record in the local database.

**Expected:** Controls reflect the saved target and its mode.

**Actual:** Mode is **disabled**, Calories is **0**; the database still returns an active 500 kcal target and generation reads that active value.

**Root cause:** A `load_target_fields()` helper exists but is never used. Controls are hardcoded to disabled/zero, with no page-load refresh.

**Impact:** Users cannot see the constraints actually applied to generation. Saving the displayed defaults can unintentionally disable their stored targets.

**Fix direction:** Initialize controls from persisted settings and refresh them on page load.

**Evidence:** `targets-not-loaded.png`; `browser-results.json`; `repro-results.json` (`targets_not_loaded`).

## Testing scope and limitations

### Actually executed

- Installed the repository's pinned dependencies in a fresh Python 3.11 virtual environment.
- Launched the unchanged application via `run.py`; confirmed HTTP 200.
- Existing pytest suite: **175 passed in 9.23 seconds**.
- Chromium browser checks of Inventory, Targets & Budget, and Saved; captured screenshots and browser error events. No uncaught page errors were recorded in the captured run.
- Executed production shopping-list, verification, formatting, persistence, and UI callback functions with explicit synthetic test fixtures; probes assert the problematic results.
- Credential sweep returned `OK`, but collected **0 secrets** in this environment. This is NOT strong evidence that all possible credential shapes are absent.

### Not verified live

- Real photo recognition, real recipe generation/revisions, semantic embedding matches, USDA nutrition accuracy, and Kroger store/product/price lookups.
- The local clone has no `.env` or class-endpoints handout. The real app correctly shows its missing-services banner. No other project credentials were copied or repurposed.
- Browser evidence is desktop Chromium only, not a cross-browser/mobile/accessibility certification.
- Multi-user concurrency, production deployment, exhaustive security testing, and all failure/race paths were not covered.

### Suggested fix order

1. Repair editor wiring so the primary flow is usable.
2. Correct unknown/zero-quantity grocery subtraction and verification verdict policy.
3. Propagate constraints into substitutions.
4. Fix Saved and targets synchronization, then persistence rendering and duplicate stock aggregation.
5. Add regression tests for these exact runtime cases; retain the existing suite.

## Local reproduction artifacts (not committed)

- `repro_qa.py`: run from the clone with `.venv/bin/python repro_qa.py`; uses real application logic with explicit synthetic fixtures. It writes disposable local QA records.
- `repro-results.json`: actual deterministic probe output.
- `browser-results.json`: browser DOM/input/error observations.
- `inventory-add-row.png`, `saved-dropdown.png`, `targets-not-loaded.png`: captured desktop screenshots.

The artifacts named above belong to the local QA evidence bundle, not this repository. Reproduction inputs and actual results are described inline so the report can be reviewed independently. No QA scripts, screenshots, credentials, or disposable databases are included in this documentation change. Fixes and regression tests will be submitted separately.
