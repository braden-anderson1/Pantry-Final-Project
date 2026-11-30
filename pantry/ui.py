"""Gradio UI for Pantry (Blocks + tabs).

Milestone 3 ships the Inventory tab (photo scan -> editable table -> confirm
-> SQLite, plus the staples editor). Other tabs are labeled placeholders and
fill in over milestones 5-10. Every handler is recoverable: it returns a
friendly message instead of crashing the app.
"""
from __future__ import annotations

import pandas as pd
import gradio as gr

from pantry.cook import (
    CookNowError,
    format_report_markdown,
    format_recipe_markdown,
    generate_recipe,
    revise_recipe,
    suggest_substitutes,
)
from pantry.scan import ScanError, confirm_rows, scan_images

# -- look and feel -------------------------------------------------------------
# CU Boulder palette (colors only, no university logos or marks):
# gold #CFB87C, black #000000, dark gray #565A5C, light gray #A2A4A3.
CU_GOLD = "#CFB87C"
CU_GOLD_DARK = "#B9A36A"
CU_BLACK = "#000000"
CU_DARK_GRAY = "#565A5C"
CU_LIGHT_GRAY = "#A2A4A3"

THEME = gr.themes.Base(
    # first entry must be a Font object: launch() compares this theme with
    # the built-in ones font by font, and a plain string there crashes it
    font=[gr.themes.Font("Helvetica Neue"), "Helvetica", "Arial",
          "sans-serif"],
    radius_size=gr.themes.sizes.radius_md,
).set(
    body_background_fill="#F7F6F2",
    body_text_color="#1A1A1A",
    body_text_color_subdued=CU_DARK_GRAY,
    block_background_fill="#FFFFFF",
    block_border_color="#E4E1D8",
    block_label_text_color=CU_DARK_GRAY,
    block_title_text_color=CU_DARK_GRAY,
    border_color_primary="#E4E1D8",
    color_accent=CU_GOLD,
    color_accent_soft="#F4EEDD",
    link_text_color="#7A6528",
    button_primary_background_fill=CU_GOLD,
    button_primary_background_fill_hover=CU_GOLD_DARK,
    button_primary_text_color=CU_BLACK,
    button_primary_border_color=CU_GOLD,
    button_secondary_background_fill="#FFFFFF",
    button_secondary_background_fill_hover="#F4EEDD",
    button_secondary_text_color="#1A1A1A",
    button_secondary_border_color=CU_LIGHT_GRAY,
    slider_color=CU_GOLD,
    checkbox_background_color_selected=CU_GOLD,
    checkbox_border_color_selected=CU_GOLD,
    input_border_color_focus=CU_GOLD,
)

CSS = f"""
.gradio-container {{ max-width: 1080px !important; margin: 0 auto !important; }}
#pantry-header {{
  background: {CU_BLACK}; border-radius: 12px; padding: 22px 28px;
  margin-bottom: 4px; border-bottom: 4px solid {CU_GOLD};
}}
#pantry-header h1 {{ color: {CU_GOLD}; margin: 0; font-size: 2rem;
  letter-spacing: 0.02em; font-weight: 700; }}
#pantry-header p {{ color: #E8E8E6; margin: 6px 0 0; font-size: 0.98rem; }}
.pantry-banner {{ background: #FFF8E6; border-left: 4px solid {CU_GOLD};
  border-radius: 8px; padding: 10px 14px; }}
.pantry-intro p {{ color: {CU_DARK_GRAY}; margin: 2px 0 6px; }}
.pantry-section h3 {{ margin: 6px 0 2px; color: #1A1A1A; }}
button[role="tab"] {{ font-weight: 600; color: {CU_DARK_GRAY}; }}
button[role="tab"][aria-selected="true"] {{ color: {CU_BLACK} !important;
  border-bottom-color: {CU_GOLD} !important; }}
button[role="tab"][aria-selected="true"]::after {{ background: {CU_GOLD} !important; }}
footer {{ display: none !important; }}
"""

HEADER_HTML = (
    '<div id="pantry-header">'
    "<h1>Pantry</h1>"
    "<p>Cook from what you already have. Every recipe is checked against "
    "your kitchen, real nutrition data and real store prices.</p>"
    "</div>"
)


def intro(text: str) -> None:
    """One short line of grey helper text under a tab or section."""
    gr.Markdown(text, elem_classes=["pantry-intro"])


def section(title: str) -> None:
    gr.Markdown(f"### {title}", elem_classes=["pantry-section"])


EDITOR_COLUMNS = ["name", "quantity", "unit", "days_left", "storage"]
INVENTORY_COLUMNS = ["id", "name", "quantity", "unit", "days_left", "storage", "source"]

TABS = [
    "Inventory",
    "Cook Now",
    "Reverse Engineer",
    "Meal Plan & Groceries",
    "Targets & Budget",
    "Saved",
    "Settings/Help",
]

VISION_UNAVAILABLE = (
    "Could not reach the vision service, please try again. (Class endpoints "
    "missing or unreachable — check class-endpoints.txt and your connection.)"
)
NO_PHOTOS = "Please upload at least one photo first."
EDITOR_DATATYPES = ["str", "number", "str", "number", "str"]


def friendly_error(action: str, exc: Exception) -> str:
    """Say what actually went wrong instead of blaming the vision service.

    Service errors carry already-redacted, human-readable messages."""
    from pantry.clients.base import MissingKeyError, ServiceError
    from pantry.config import ClassEndpointsError

    if isinstance(exc, (ClassEndpointsError,)):
        return "⚠️ " + VISION_UNAVAILABLE
    if isinstance(exc, MissingKeyError):
        return f"⚠️ Could not {action}: {exc} (see README → Setup)."
    if isinstance(exc, ServiceError):
        return f"⚠️ Could not {action} — a service did not respond: {exc}"
    return (f"⚠️ Could not {action} because of an unexpected error "
            f"({type(exc).__name__}). Please try again.")


# -- pure helpers ------------------------------------------------------------

def candidates_to_df(candidates: list[dict]) -> pd.DataFrame:
    rows = [{c: (cand.get(c) if c != "name" else cand.get("name")) for c in EDITOR_COLUMNS}
            for cand in candidates]
    return pd.DataFrame(rows, columns=EDITOR_COLUMNS)


def df_to_rows(df: pd.DataFrame) -> list[dict]:
    if df is None or len(df) == 0:
        return []
    out = []
    for rec in df.to_dict("records"):
        if _is_blank(rec.get("name")):
            continue
        out.append({c: rec.get(c) for c in EDITOR_COLUMNS})
    return out


def _is_blank(value) -> bool:
    import math
    if value is None:
        return True
    try:
        if isinstance(value, float) and math.isnan(value):
            return True
    except TypeError:
        pass
    return not str(value).strip()


def parse_staples_text(text: str) -> list[str]:
    import re
    tokens = re.split(r"[,\n;]", text or "")
    return [t.strip() for t in tokens if t.strip()]


def selected_indices(evt: gr.SelectData) -> list[int]:
    """Row indices from a Dataframe select event."""
    index = getattr(evt, "index", None)
    if isinstance(index, (list, tuple)):
        return [index[0]]
    if isinstance(index, int):
        return [index]
    return []


def empty_editor() -> pd.DataFrame:
    return pd.DataFrame(columns=EDITOR_COLUMNS)


# -- Inventory tab -----------------------------------------------------------

def _inventory_tab(app, app_state) -> None:
    with gr.Tab("Inventory"):
        intro("Tell Pantry what's in your kitchen. Snap a photo or type items "
              "in, check the list, then save it.")
        section("1 · Add photos (optional)")
        upload = gr.File(
            label="Fridge / pantry photos (JPG or PNG, one or more)",
            file_count="multiple",
            file_types=["image"],
            height=150,
        )
        with gr.Row():
            scan_btn = gr.Button("Scan photos", variant="primary", scale=0,
                                 min_width=220)

        section("2 · Check the list")
        intro("Fix anything the scan got wrong, or add rows by hand. "
              "Only what you save here is used for recipes.")
        editor = gr.Dataframe(
            value=empty_editor(),
            headers=EDITOR_COLUMNS,
            datatype=EDITOR_DATATYPES,  # numbers must be typeable
            interactive=True,
            label="Scan results — edit, add, or delete before confirming",
        )
        with gr.Row():
            add_row_btn = gr.Button("+ Add row", size="sm")
            remove_btn = gr.Button("Remove selected rows", size="sm")
            clear_btn = gr.Button("Clear list", size="sm")
        confirm_btn = gr.Button("Save to my kitchen", variant="primary")
        scan_status = gr.Markdown("")

        section("3 · My kitchen")
        intro("Click rows to select them (click again to unselect).")
        inv_table = gr.Dataframe(
            headers=INVENTORY_COLUMNS,
            interactive=False,
            label="Confirmed items",
        )
        with gr.Row():
            remove_inv_btn = gr.Button("Remove selected", size="sm")
            clear_inv_btn = gr.Button("Clear everything", size="sm",
                                      variant="stop")
        inv_status = gr.Markdown("")

        with gr.Accordion("Pantry staples (always available)", open=False):
            intro("Items you always have, like salt, water and cooking oil. "
                  "One per line or comma-separated.")
            staples_box = gr.Textbox(
                value=", ".join(app_state.db.get_staples()),
                lines=3,
                label="Staples",
            )
            staples_btn = gr.Button("Save staples", size="sm")
            staples_status = gr.Markdown("")

        # -- wiring ---------------------------------------------------------
        sel_state = gr.State(value=[])
        inv_sel_state = gr.State(value=[])

        def refresh_inventory() -> pd.DataFrame:
            return pd.DataFrame(
                app_state.db.list_items(), columns=INVENTORY_COLUMNS
            )

        def do_scan(paths, current_df, selected):
            if not paths:
                return current_df, NO_PHOTOS, selected
            if app_state.clients is None:
                return current_df, VISION_UNAVAILABLE, selected
            try:
                candidates = scan_images(app_state.clients, paths)
                new_df = candidates_to_df(candidates)
                msg = (f"Found {len(candidates)} item(s) in {len(paths)} "
                       "photo(s). Edit below, then confirm.")
                return new_df, msg, []  # new rows -> old selection is stale
            except ScanError as exc:
                return current_df, f"⚠️ {exc}", selected
            except Exception as exc:  # network/model errors -> recoverable
                return current_df, friendly_error("scan the photos", exc), selected

        def do_add_row(current_df):
            row = pd.DataFrame([{"name": "", "quantity": None, "unit": "",
                                 "days_left": None, "storage": ""}],
                               columns=EDITOR_COLUMNS)
            if current_df is None or len(current_df) == 0:
                return row
            return pd.concat([current_df, row], ignore_index=True)

        def do_remove_selected(current_df, selected):
            drop = sorted({int(i) for i in (selected or [])}, reverse=True)
            for i in drop:
                if 0 <= i < len(current_df):
                    current_df = current_df.drop(index=i).reset_index(drop=True)
            return current_df, []

        def on_editor_select(evt: gr.SelectData, selected):
            # clicking a selected row again unselects it
            return sorted(set(selected or []) ^ set(selected_indices(evt)))

        def do_confirm(editor_df):
            rows = df_to_rows(editor_df)
            saved, skipped = confirm_rows(rows, app_state.db, source="scan")
            msg = f"✅ Saved {saved} item(s) to inventory."
            if skipped:
                msg += f" Skipped {skipped} empty row(s)."
            if saved == 0:
                msg += " Add or edit rows first."
            return empty_editor(), msg, refresh_inventory(), []

        def do_remove_inventory(selected_rows, table_df):
            # Delete by the id shown in the clicked row, not by position in a
            # fresh DB read: the table on screen can be stale (another browser
            # tab added or removed items), and then a position deletes the
            # wrong item.
            rows = sorted({int(i) for i in (selected_rows or [])})
            removed = 0
            for i in rows:
                if table_df is None or not 0 <= i < len(table_df):
                    continue
                try:
                    item_id = int(table_df.iloc[i]["id"])
                except (KeyError, TypeError, ValueError):
                    continue
                app_state.db.delete_item(item_id)
                removed += 1
            # indices refer to the OLD table -> always reset the selection
            return (refresh_inventory(),
                    f"Removed {removed} item(s)." if removed else "Select items to remove.",
                    [])

        def do_clear_inventory():
            app_state.db.clear_items()
            return refresh_inventory(), "Inventory cleared.", []

        def do_save_staples(text):
            app_state.db.set_staples(parse_staples_text(text))
            return f"✅ Saved {len(app_state.db.get_staples())} staples."

        def refresh_staples_box():
            return ", ".join(app_state.db.get_staples())

        scan_btn.click(do_scan, [upload, editor, sel_state],
                       [editor, scan_status, sel_state])
        editor.select(on_editor_select, [sel_state], [sel_state])
        add_row_btn.click(do_add_row, [editor], [editor])
        remove_btn.click(do_remove_selected, [editor, sel_state],
                         [editor, sel_state])
        clear_btn.click(lambda: (empty_editor(), []), None,
                        [editor, sel_state])
        confirm_btn.click(do_confirm, [editor],
                          [editor, scan_status, inv_table, sel_state])
        inv_table.select(on_editor_select, [inv_sel_state], [inv_sel_state])
        remove_inv_btn.click(do_remove_inventory, [inv_sel_state, inv_table],
                             [inv_table, inv_status, inv_sel_state])
        clear_inv_btn.click(do_clear_inventory, None,
                            [inv_table, inv_status, inv_sel_state])
        staples_btn.click(do_save_staples, [staples_box], [staples_status])
        app.load(lambda: refresh_inventory(), None, [inv_table])
        # the staples box was only filled when the server started, so a new
        # browser tab showed (and Save re-wrote) an out-of-date list
        app.load(refresh_staples_box, None, [staples_box])


def format_recipe_markdown(recipe: dict, report, *,
                           include_report: bool = True) -> str:
    """View helper — see pantry.cook (renderers live with the recipe logic)."""
    from pantry.cook import format_recipe_markdown as _f
    return _f(recipe, report, include_report=include_report)


def format_report_markdown(report) -> str:
    from pantry.cook import format_report_markdown as _f
    return _f(report)


# -- Cook Now tab ------------------------------------------------------------

def _cook_tab(app, app_state) -> None:
    with gr.Tab("Cook Now") as cook_tab:
        intro("A recipe made only from what's in your kitchen, checked "
              "against your inventory, USDA nutrition and Kroger prices.")
        gr.Markdown("### What are you in the mood for? _(all optional)_")
        with gr.Row():
            base_dd = gr.Dropdown(
                label="Build it around (pick 0+ items from your pantry)",
                choices=[], multiselect=True, interactive=True)
            request_box = gr.Textbox(
                label="Anything else?",
                placeholder="e.g. potato with some protein, something "
                            "taco-like, a quick breakfast")
        with gr.Row():
            servings_in = gr.Number(
                value=2, minimum=1, maximum=12, precision=0,
                label="Servings (how many people you're cooking for)")
            surprise_chk = gr.Checkbox(
                value=False,
                label="🎲 Surprise me (something less obvious)")
        targets_md = gr.Markdown("")
        with gr.Row():
            heat_slider = gr.Slider(
                minimum=0, maximum=5, step=1, value=1,
                label="Spiciness (0 = mild, 5 = very spicy)", scale=2,
            )
            use_soon = gr.Checkbox(
                value=False, label="Use what spoils first", scale=1,
            )
            generate_btn = gr.Button("Make me a recipe", variant="primary",
                                     scale=1)
        status = gr.Markdown("")
        with gr.Row():
            with gr.Column(scale=3):
                recipe_md = gr.Markdown("_No recipe yet._")
            with gr.Column(scale=2):
                report_md = gr.Markdown("")

        with gr.Accordion("Change an ingredient", open=False):
            intro("Swap an ingredient for something you have, or remove it. "
                  "The recipe is rewritten and checked again.")
            with gr.Row():
                sub_ingredient = gr.Dropdown(
                    label="Recipe ingredient", choices=[], interactive=True)
                sub_replacement = gr.Dropdown(
                    label="Replace with (from your inventory)", choices=[],
                    interactive=True)
            with gr.Row():
                swap_btn = gr.Button("Swap", size="sm")
                remove_btn = gr.Button("Remove", size="sm")
                suggest_btn = gr.Button("Suggest swaps from my kitchen",
                                        size="sm")
            sub_status = gr.Markdown("")
            subs_md = gr.Markdown("")

        with gr.Accordion("Make it cheaper", open=False):
            intro("Cheaper ingredient swaps, each re-checked for price and "
                  "nutrition.")
            swaps_btn = gr.Button("Find cheaper swaps", size="sm")
            swaps_md = gr.Markdown("")

        recipe_state = gr.State(value=None)

        def recipe_choices(recipe):
            if not recipe:
                return []
            return [str(i["name"]) for i in recipe.get("ingredients", [])]

        def inventory_choices():
            return [i["name"] for i in app_state.db.list_items()]

        def dropdown_update(choices):
            return gr.update(choices=choices, value=None)

        def targets_summary():
            targets = app_state.db.get_targets()
            if not targets:
                return ("_Macro targets: off — set calories/protein/carbs/"
                        "fat per meal or per day on the **Targets & Budget** "
                        "tab and recipes will be built and verified "
                        "against them._")
            labels = {"energy_kcal": ("kcal", ""), "protein_g": ("protein", "g"),
                      "carbs_g": ("carbs", "g"), "fat_g": ("fat", "g")}
            parts = [f"{labels[k][0]} {v:g}{labels[k][1]}"
                     for k, v in targets.items() if k in labels and v]
            return (f"🎯 Macro targets per serving: {', '.join(parts)} "
                    f"(±{targets.get('tolerance_pct', 10):g}%) — change on "
                    "the **Targets & Budget** tab.")

        def refresh_prefs(selected):
            names = inventory_choices()
            keep = [s for s in (selected or []) if s in names]
            return gr.update(choices=names, value=keep), targets_summary()

        def do_generate(heat, soon, bases, request, servings, surprise):
            if app_state.clients is None:
                return ("⚠️ " + VISION_UNAVAILABLE, "_No recipe yet._", "",
                        dropdown_update([]), dropdown_update([]), None)
            try:
                servings = int(servings) if servings else None
                if servings is not None and not 1 <= servings <= 12:
                    return ("⚠️ Servings must be between 1 and 12.",
                            gr.update(), gr.update(), gr.update(),
                            gr.update(), gr.update())
                recipe, reports = generate_recipe(
                    app_state.clients, app_state.db,
                    heat=int(heat or 0), use_soon=bool(soon),
                    macro_targets=app_state.db.get_targets() or None,
                    budget=app_state.db.get_budget(),
                    servings=servings, must_include=list(bases or []),
                    request=request or "", surprise=bool(surprise))
                report = reports[-1]
                msg = ("✅ Recipe generated." if report.passed else
                       f"⚠️ Recipe generated but **UNVERIFIED** after "
                       f"{len(reports)} attempt(s) — errors shown below.")
                return (msg, format_recipe_markdown(recipe, report,
                                                    include_report=False),
                        format_report_markdown(report),
                        dropdown_update(recipe_choices(recipe)),
                        dropdown_update(inventory_choices()), recipe)
            except CookNowError as exc:
                return (f"⚠️ {exc}", "_No recipe yet._", "",
                        dropdown_update([]), dropdown_update([]), None)
            except Exception as exc:
                return (friendly_error("generate a recipe", exc),
                        "_No recipe yet._", "",
                        dropdown_update([]), dropdown_update([]), None)

        def do_substitute(ingredient, replacement, remove: bool, current):
            """Returns (status, recipe_md, report_md, ingredient dropdown,
            replacement dropdown, recipe_state)."""
            unchanged = (gr.update(), gr.update(), gr.update(), gr.update(),
                         current)
            if not current:
                return ("Generate a recipe first.",) + unchanged
            if not ingredient:
                return ("Choose a recipe ingredient.",) + unchanged
            if remove:
                # live, "remove spinach" came back with broccoli swapped in
                instruction = (f"Remove the ingredient '{ingredient}' from "
                               "the recipe and adjust quantities and "
                               "instructions so it still works. Do NOT add "
                               "any new ingredient in its place.")
            else:
                if not replacement:
                    return ("Choose a replacement from inventory (or use Remove).",) + unchanged
                if replacement not in inventory_choices():
                    return (f"'{replacement}' is not in your inventory.",) + unchanged
                instruction = (f"Replace the ingredient '{ingredient}' with "
                               f"'{replacement}' (an item you already have) "
                               "and adjust quantities and instructions.")
            try:
                recipe, reports = revise_recipe(
                    app_state.clients, app_state.db, current,
                    instruction,
                    macro_targets=app_state.db.get_targets() or None,
                    budget=app_state.db.get_budget())
                report = reports[-1]
                msg = ("✅ Revised and verified." if report.passed else
                       "⚠️ Revision **UNVERIFIED** — errors below.")
                return (msg, format_recipe_markdown(recipe, report,
                                                    include_report=False),
                        format_report_markdown(report),
                        dropdown_update(recipe_choices(recipe)),
                        dropdown_update(inventory_choices()), recipe)
            except Exception as exc:
                return (friendly_error("revise the recipe", exc),) + unchanged

        def do_suggest(current):
            if not current:
                return "Generate a recipe first.", ""
            try:
                subs = suggest_substitutes(app_state.clients, app_state.db,
                                           current)
                if not subs:
                    return "", "_No sensible substitutes found in your inventory._"
                lines = ["**Suggested substitutes (from your inventory):**", ""]
                for s in subs:
                    lines.append(
                        f"- **{s['ingredient']}** → **{s['replacement']}** — "
                        f"{s['reason']}")
                return "", "\n".join(lines)
            except Exception as exc:
                return friendly_error("suggest substitutes", exc), ""

        def do_swaps(current):
            if not current:
                return "Generate a recipe first."
            from pantry.budget import SwapsUnavailable, cheaper_swaps
            try:
                rejected = []
                swaps = cheaper_swaps(
                    app_state.clients, app_state.db, current,
                    macro_targets=app_state.db.get_targets() or None,
                    rejected=rejected)
                if swaps:
                    lines = ["**Cheaper swaps (each re-verified: macros kept "
                             "within tolerance, price checked at your store):**",
                             ""]
                    for s in swaps:
                        lines.append(
                            f"- **{s['ingredient']}** → **{s['replacement']}** — "
                            f"save ${s['savings']:.2f} ({s['reason']})")
                else:
                    lines = ["_No verified cheaper swaps found — the recipe "
                             "may already be the economical choice._"]
                # Show the work: what was proposed and why it didn't qualify
                if rejected:
                    lines += ["", "**Checked and rejected:**", ""]
                    for r in rejected:
                        lines.append(f"- {r['ingredient']} → "
                                     f"{r['replacement']}: {r['why']}")
                return "\n".join(lines)
            except SwapsUnavailable as exc:
                return ("⚠️ Can't check for cheaper swaps — prices are "
                        f"unavailable. {exc}")
            except Exception as exc:
                return friendly_error("check cheaper swaps", exc)

        generate_btn.click(do_generate,
                           [heat_slider, use_soon, base_dd, request_box,
                            servings_in, surprise_chk],
                           [status, recipe_md, report_md, sub_ingredient,
                            sub_replacement, recipe_state])
        # inventory and targets change on other tabs: refresh on entry
        cook_tab.select(refresh_prefs, [base_dd], [base_dd, targets_md])
        app.load(refresh_prefs, [base_dd], [base_dd, targets_md])
        sub_outputs = [sub_status, recipe_md, report_md, sub_ingredient,
                       sub_replacement, recipe_state]
        swap_btn.click(lambda i, r, cur: do_substitute(i, r, False, cur),
                       [sub_ingredient, sub_replacement, recipe_state],
                       sub_outputs)
        remove_btn.click(lambda i, cur: do_substitute(i, None, True, cur),
                         [sub_ingredient, recipe_state],
                         sub_outputs)
        suggest_btn.click(do_suggest, [recipe_state], [sub_status, subs_md])
        swaps_btn.click(do_swaps, [recipe_state], [swaps_md])
        # suggestions belong to the previous recipe once a new one is made
        generate_btn.click(lambda: ("", "", ""), None,
                           [sub_status, subs_md, swaps_md])


# -- Reverse Engineer tab -----------------------------------------------------

def _reverse_tab(app, app_state) -> None:
    from pantry.reverse import reverse_engineer, to_buy_list
    from pantry.scan import image_to_data_url

    with gr.Tab("Reverse Engineer"):
        intro("Loved a restaurant dish? Upload a photo and get a home version, "
              "plus what you already have and what to buy.")
        with gr.Row():
            with gr.Column(scale=2):
                upload = gr.File(label="Dish photo (JPG or PNG)",
                                 file_count="single", file_types=["image"])
                rev_btn = gr.Button("Make it at home", variant="primary")
                status = gr.Markdown("")
                dish_md = gr.Markdown("")
                comparison_md = gr.Markdown("")
            with gr.Column(scale=3):
                recipe_md = gr.Markdown("_No recipe yet._")

        def do_reverse(path):
            if not path:
                return "Please upload a dish photo first.", "", "_No recipe yet._", ""
            if app_state.clients is None:
                return "⚠️ " + VISION_UNAVAILABLE, "", "_No recipe yet._", ""
            try:
                data_url = image_to_data_url(str(path))
                out = reverse_engineer(
                    app_state.clients, app_state.db, data_url,
                    macro_targets=app_state.db.get_targets() or None,
                    budget=app_state.db.get_budget(),
                )
                dish = out["dish"]
                report = out["report"]
                dish_text = (f"### {dish.get('dish', 'Dish')}\n"
                             f"_{dish.get('description', '')}_\n\n"
                             "ℹ️ **This is an approximation**, not the "
                             "restaurant's actual recipe: the dish was "
                             "identified from a photo and the home version "
                             "was written by AI.")
                comparison = out["comparison"]
                have_lines = (
                    f"- ✅ You have: {', '.join(h['name'] for h in comparison['have']) or 'none'}"
                    if comparison["have"] else "- ✅ You have: none of the ingredients"
                )
                comp_text = (
                    "**Against your inventory**\n"
                    + have_lines
                    + "\n\n"  # blank line, or markdown folds it into the list
                    + to_buy_list(comparison)
                )
                msg = ("✅ Done." if report.passed else
                       f"⚠️ Recipe written, but **UNVERIFIED** for "
                       f"macros/prices — errors below.")
                return msg, dish_text, format_recipe_markdown(out["recipe"], report), comp_text
            except Exception as exc:
                return (friendly_error("reverse engineer the photo", exc), "",
                        "_No recipe yet._", "")

        rev_btn.click(do_reverse, [upload],
                      [status, dish_md, recipe_md, comparison_md])


# -- Targets & Budget tab -----------------------------------------------------

def _targets_tab(app, app_state) -> None:
    from pantry.targets import MacroTargets

    def load_target_fields():
        stored = MacroTargets.from_dict({})
        raw = app_state.db.get_setting("macro_targets")
        if raw:
            import json as _json
            try:
                stored = MacroTargets.from_dict(_json.loads(raw))
            except ValueError:
                stored = MacroTargets()
        return stored

    def load_budget():
        budget = app_state.db.get_budget()
        return budget["max_cost"] if budget else 0.0

    def refresh_target_controls():
        stored = load_target_fields()
        modes = {"none": "disabled", "per_meal": "per meal", "daily": "daily"}
        return (modes.get(stored.mode, "disabled"),
                *(stored.values.get(k, 0) for k in
                  ("energy_kcal", "protein_g", "carbs_g", "fat_g")),
                stored.tolerance_pct)

    initial_targets = refresh_target_controls()
    with gr.Tab("Targets & Budget"):
        intro("Optional. Set these and every recipe is held to them.")
        with gr.Group():
            section("Nutrition goals")
            intro("Recipes that miss these (per serving, within the "
                  "tolerance) are marked UNVERIFIED. Daily goals are split "
                  "across 3 meals.")
            mode = gr.Radio(["disabled", "per meal", "daily"],
                            value=initial_targets[0], label="Target mode")
            with gr.Row():
                kcal_in = gr.Number(value=initial_targets[1], minimum=0, label="Calories")
                protein_in = gr.Number(value=initial_targets[2], minimum=0, label="Protein (g)")
                carbs_in = gr.Number(value=initial_targets[3], minimum=0, label="Carbs (g)")
                fat_in = gr.Number(value=initial_targets[4], minimum=0, label="Fat (g)")
            tolerance_in = gr.Slider(minimum=1, maximum=30, value=initial_targets[5], step=1,
                                     label="Tolerance (%)")
            save_targets_btn = gr.Button("Save goals", variant="primary",
                                         size="sm")
            targets_status = gr.Markdown("")

        with gr.Row():
            with gr.Group():
                section("Budget")
                intro("Most a recipe should cost (0 = no limit).")
                budget_in = gr.Number(value=load_budget(), minimum=0,
                                      label="Budget per recipe ($)")
                save_budget_btn = gr.Button("Save budget", size="sm")
                budget_status = gr.Markdown("")
            with gr.Group():
                section("Store for prices")
                intro("Kroger store nearest this ZIP. Empty = the one in .env.")
                zip_box = gr.Textbox(
                    value=app_state.db.get_kroger_zip() or "",
                    label="ZIP code for store prices", placeholder="e.g. 80202",
                )
                save_zip_btn = gr.Button("Save store ZIP", size="sm")
                zip_status = gr.Markdown("")

        def do_save_zip(zip_code):
            zip_code = (zip_code or "").strip()
            app_state.db.set_kroger_zip(zip_code)
            if app_state.clients is not None:
                app_state.clients.kroger.zip_code = zip_code or None
            if not zip_code:
                return "Store ZIP cleared (falls back to .env if set)."
            if app_state.clients is None:
                return f"ZIP {zip_code} saved; price checks are unavailable (no credentials/services)."
            try:
                loc = app_state.clients.kroger.nearest_location()
                return (f"✅ ZIP {zip_code} → prices from "
                        f"{loc['name']}, {loc['city']}, {loc['state']}.")
            except Exception as exc:
                return f"⚠️ ZIP saved, but store lookup failed: {exc}"

        def do_save_targets(mode_val, kcal, protein, carbs, fat, tolerance):
            mode_map = {"disabled": "none", "per meal": "per_meal",
                        "daily": "daily"}
            targets = MacroTargets(
                mode=mode_map.get(mode_val or "disabled", "none"),
                values={"energy_kcal": float(kcal or 0),
                        "protein_g": float(protein or 0),
                        "carbs_g": float(carbs or 0),
                        "fat_g": float(fat or 0)},
                tolerance_pct=float(tolerance or 10),
            )
            app_state.db.set_targets(targets.to_dict())
            if targets.mode == "none":
                return "Targets disabled."
            if not any(targets.values.values()):
                return ("⚠️ Enter at least one target value above 0 — no "
                        "targets are applied yet.")
            parts = [f"{k}={v:g}"
                     for k, v in targets.values.items() if v]
            return (f"✅ Saved ({targets.mode}, {targets.tolerance_pct:g}% "
                    f"tolerance): {', '.join(parts)}.")

        def do_save_budget(amount):
            app_state.db.set_budget(float(amount or 0))
            b = app_state.db.get_budget()
            return (f"✅ Budget ${b['max_cost']:.2f} per recipe saved."
                    if b else "Budget cleared.")

        save_zip_btn.click(do_save_zip, [zip_box], [zip_status])
        save_targets_btn.click(do_save_targets,
                               [mode, kcal_in, protein_in, carbs_in, fat_in,
                                tolerance_in], [targets_status])
        save_budget_btn.click(do_save_budget, [budget_in], [budget_status])
        app.load(refresh_target_controls, None,
                 [mode, kcal_in, protein_in, carbs_in, fat_in, tolerance_in])
        # ZIP and budget were only read when the server started; a new tab
        # showed stale values that "Save" would write back.
        app.load(lambda: (app_state.db.get_kroger_zip() or "", load_budget()),
                 None, [zip_box, budget_in])


# -- Meal Plan & Groceries tab ------------------------------------------------

def _plan_tab(app, app_state):
    from pantry.cook import generate_recipe
    from pantry.grocery import build_shopping_list

    with gr.Tab("Meal Plan & Groceries"):
        intro("Plan one meal a day for up to a week, then get one shopping "
              "list without the things you already have, grouped by aisle.")
        with gr.Row(equal_height=True):
            days = gr.Slider(minimum=1, maximum=7, step=1, value=3,
                             label="Days of meals")
            plan_heat = gr.Slider(minimum=0, maximum=5, step=1, value=1,
                                  label="Spiciness")
        with gr.Row():
            plan_soon = gr.Checkbox(value=False, label="Use what spoils first")
            plan_buy = gr.Checkbox(
                value=True,
                label="Allow a few new ingredients to buy (fills the "
                      "shopping list)")
        plan_btn = gr.Button("Plan my meals", variant="primary")
        plan_status = gr.Markdown("")
        with gr.Row():
            with gr.Column():
                plan_md = gr.Markdown("_No plan yet._")
            with gr.Column():
                list_btn = gr.Button("Build shopping list", variant="secondary")
                list_md = gr.Markdown("")
        plan_state = gr.State(value=[])  # list of {recipe, report}

        def do_plan(days_n, heat, soon, allow_buy=True):
            if app_state.clients is None:
                return "⚠️ " + VISION_UNAVAILABLE, "_No plan yet._", []
            if not app_state.db.list_items():
                return ("⚠️ Your inventory is empty — add items in the "
                        "Inventory tab first.", "_No plan yet._", [])
            entries = []
            failure = None
            for i in range(int(days_n)):
                try:
                    recipe, reports = generate_recipe(
                        app_state.clients, app_state.db,
                        heat=int(heat or 0), use_soon=bool(soon),
                        macro_targets=app_state.db.get_targets() or None,
                        budget=app_state.db.get_budget(),
                        # different meal each day
                        avoid_titles=[e["recipe"].get("title", "")
                                      for e in entries],
                        allow_to_buy=bool(allow_buy),
                    )
                except Exception as exc:  # keep the days already generated
                    failure = friendly_error(f"generate day {i + 1}", exc)
                    break
                entries.append({"recipe": recipe, "report": reports[-1]})
            if not entries:
                return failure or "⚠️ No meals generated.", "_No plan yet._", []
            from dataclasses import asdict
            app_state.db.save_plan(
                [e["recipe"] for e in entries], name=f"Plan ({len(entries)} days)",
                reports=[asdict(e["report"]) for e in entries])
            lines = ["**Your meal plan**", ""]
            for i, e in enumerate(entries, 1):
                r = e["recipe"]
                rep = e["report"]
                badge = "✅" if rep.passed else "⛔ UNVERIFIED"
                cost = (f" — ${rep.cost_total:.2f}"
                        if rep.cost_total is not None else "")
                lines.append(
                    f"{i}. **{r.get('title')}** ({r.get('servings')} "
                    f"serving(s)) {badge}{cost}")
            if failure:
                status_msg = (f"{failure} Saved the {len(entries)} day(s) "
                              "generated so far.")
            elif all(e["report"].passed for e in entries):
                status_msg = "✅ Plan saved."
            else:
                status_msg = ("⚠️ Plan saved, but some recipes are UNVERIFIED — "
                              "see badges; the shopping list will still be "
                              "built from them.")
            return status_msg, "\n".join(lines), entries

        def do_list(entries=None):
            if entries:  # this session's plan
                recipes = [e["recipe"] for e in entries]
            else:
                plans = app_state.db.list_plans()
                if not plans:
                    return "Generate a meal plan first."
                recipes = plans[0]["recipes"]
            clients = app_state.clients
            result = build_shopping_list(
                recipes,
                app_state.db.list_items(),
                app_state.db.get_staples(),
                embeddings=getattr(clients, "embeddings", None) if clients else None,
                qwen=getattr(clients, "qwen", None) if clients else None,
            )
            header = (
                f"**Shopping list** — {len(result['kept'])} line(s) after "
                f"merging {len(result['needs'])} ingredient needs and "
                f"subtracting your inventory "
                f"({len(result['needs']) - len(result['kept'])} fully covered)."
            )
            return header + "\n" + "\n".join(result["list"])

        plan_event = plan_btn.click(do_plan,
                                    [days, plan_heat, plan_soon, plan_buy],
                                    [plan_status, plan_md, plan_state])
        list_btn.click(do_list, [plan_state], [list_md])
        # an old shopping list (or "Generate a meal plan first.") must not
        # stay under a newly generated plan
        plan_btn.click(lambda: "", None, [list_md])
        return plan_event


# -- Saved tab ----------------------------------------------------------------

def _saved_tab(app, app_state):
    with gr.Tab("Saved") as saved_tab:
        intro("Every meal plan you make is saved here, even after a restart.")
        plans_drop = gr.Dropdown(label="Saved plans", choices=_plan_choices(app_state.db))
        with gr.Row():
            view_btn = gr.Button("View plan", variant="primary", size="sm")
            delete_btn = gr.Button("Delete plan", variant="stop", size="sm")
        saved_md = gr.Markdown("_No plan selected._")
        saved_status = gr.Markdown("")

        def do_view(name):
            plan = _find_plan(app_state.db, name)
            if not plan:
                return "_Plan not found._"
            parts = [f"### {plan['name']}  ({plan['created_at']})", ""]
            from pantry.verify import CheckResult, VerifyReport
            reports = plan.get("reports", [])
            for i, recipe in enumerate(plan["recipes"]):
                report = None
                if i < len(reports) and reports[i]:
                    snapshot = dict(reports[i])
                    snapshot["checks"] = {
                        name: CheckResult(**check)
                        for name, check in snapshot["checks"].items()
                    }
                    report = VerifyReport(**snapshot)
                parts.append(format_recipe_markdown(recipe, report))
                if report:
                    parts.append(
                        f"_Verification snapshot saved {plan['created_at']}; "
                        "not a fresh check of current stock, nutrition, or prices._")
                else:
                    parts.append("_No verification snapshot saved for this legacy recipe._")
                parts.append("")
            return "\n".join(parts)

        def do_delete(name):
            plan = _find_plan(app_state.db, name)
            if plan:
                app_state.db.delete_plan(plan["id"])
            return (gr.update(choices=_plan_choices(app_state.db), value=None),
                    f"Deleted '{name}'." if plan else f"Plan '{name}' not found.")

        def do_refresh():
            return gr.update(choices=_plan_choices(app_state.db), value=None)

        view_btn.click(do_view, [plans_drop], [saved_md])
        delete_btn.click(do_delete, [plans_drop], [plans_drop, saved_status])
        app.load(do_refresh, None, [plans_drop])
        saved_tab.select(do_refresh, None, [plans_drop])
        return do_refresh, plans_drop


def _plan_choices(db) -> list:
    return [f"{p['name']} (#{p['id']}, {p['created_at']})" for p in db.list_plans()]


def _find_plan(db, label: str):
    if not label:
        return None
    pid = None
    try:
        pid = int(label.split("#")[1].split(",")[0].strip())
    except (IndexError, ValueError):
        return None
    return db.get_plan(pid)


# -- Settings/Help tab ---------------------------------------------------------

def _settings_tab(app, app_state) -> None:
    with gr.Tab("Settings/Help"):
        section("Service status")
        intro("Keys are read from `.env` only and are never shown here, just "
              "whether each service is set up.")
        status_md = gr.Markdown("")
        refresh_btn = gr.Button("Refresh status", size="sm")

        def do_status():
            clients = app_state.clients
            settings = None
            lines = []
            if clients is not None:
                key = getattr(clients, "qwen", None)
                lines.append(f"- Vision/LLM (Qwen, port 9001): "
                             f"**configured** ({key.model if key else '?'})")
                lines.append(f"- Embeddings (Nemotron, port 9002): "
                             f"**configured** "
                             f"({clients.embeddings.model if hasattr(clients, 'embeddings') else '?'})")
                lines.append(f"- USDA macros: **configured**"
                             if clients.usda.api_key else
                             "- USDA macros: 🔴 **unavailable** (set USDA_API_KEY in .env)")
                lines.append(f"- Kroger prices: **configured**"
                             if clients.kroger.client_id else
                             "- Kroger prices: 🔴 **unavailable** (set "
                             "KROGER_CLIENT_ID/SECRET in .env)")
                zip_code = app_state.db.get_kroger_zip() or getattr(
                    clients.kroger, "zip_code", None)
                lines.append(f"- Store location ZIP: {zip_code or 'not set'}")
            else:
                lines.append("- Class services: 🔴 **unavailable** "
                             "(class-endpoints.txt missing)")
                lines.append("- USDA macros: check _USDA_API_KEY_ in .env")
                lines.append("- Kroger prices: check _KROGER_*_ in .env")
            lines.append("")
            lines.append(
                "## Help\n"
                "- **Inventory**: upload fridge/pantry photos → edit → confirm. "
                "Only confirmed items drive everything else.\n"
                "- **Cook Now**: recipes use only your inventory + staples; "
                "the verification report shows exactly where every number "
                "comes from (USDA, Kroger).\n"
                "- **Reverse Engineer**: upload a restaurant dish photo; "
                "missing ingredients become your to-buy list.\n"
                "- **Meal Plan & Groceries**: 1–7 days → one shopping list, "
                "inventory-subtracted, grouped by store section.\n"
                "- **Targets & Budget**: set macro targets with tolerance and "
                "a per-recipe budget; violations block verification.\n"
                "- Full docs: `README.md`, `docs/USER_GUIDE.md`."
            )
            return "\n".join(lines)

        refresh_btn.click(do_status, None, [status_md])
        app.load(do_status, None, [status_md])


# -- app assembly ------------------------------------------------------------

def degraded_services(clients, db) -> list[str]:
    """Plain-language notes for each outside service that is not set up
    (shown on the main screen, not only in Settings/Help)."""
    missing = []
    usda = getattr(clients, "usda", None)
    kroger = getattr(clients, "kroger", None)
    if not getattr(usda, "api_key", ""):
        missing.append("no USDA key, so macros are unavailable")
    if not getattr(kroger, "client_id", ""):
        missing.append("no Kroger keys, so prices are unavailable")
    elif not (db.get_kroger_zip() or getattr(kroger, "zip_code", None)):
        missing.append("no store ZIP, so prices are unavailable (set one in "
                       "Targets & Budget)")
    return missing


class AppState:
    """Holds long-lived app dependencies (set after construction)."""

    def __init__(self, clients, db):
        self.clients = clients
        self.db = db


def build_ui(clients, db, *, title: str = "Pantry") -> gr.Blocks:
    app_state = AppState(clients, db)
    # honor a store ZIP saved in the app (overrides the .env default at runtime)
    saved_zip = db.get_kroger_zip()
    if clients is not None and saved_zip:
        clients.kroger.zip_code = saved_zip
    with gr.Blocks(title=title) as app:
        gr.HTML(HEADER_HTML)
        if clients is None:
            gr.Markdown(
                "⚠️ **Class services unavailable** (class-endpoints.txt is "
                "missing or unreadable). Features that need the vision/LLM "
                "service will show errors; inventory editing still works.",
                elem_classes=["pantry-banner"],
            )
        else:
            missing = degraded_services(clients, db)
            if missing:
                gr.Markdown(
                    "⚠️ **Running with reduced checks:** "
                    + "; ".join(missing)
                    + ". Recipes still work but stay **UNVERIFIED**. "
                    "See Settings/Help.",
                    elem_classes=["pantry-banner"])
        with gr.Tabs():
            _inventory_tab(app, app_state)
            _cook_tab(app, app_state)
            _reverse_tab(app, app_state)
            plan_event = _plan_tab(app, app_state)
            _targets_tab(app, app_state)
            refresh_plans, plans_drop = _saved_tab(app, app_state)
            _settings_tab(app, app_state)
        plan_event.then(refresh_plans, None, [plans_drop])
    app._pantry_state = app_state  # pragma: no cover (convenience handle)
    return app
