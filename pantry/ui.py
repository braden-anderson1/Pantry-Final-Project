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
    BASE_CARBS,
    BASE_PROTEINS,
    CookNowError,
    craving_choices,
    unmet_cravings,
    format_report_markdown,
    format_recipe_markdown,
    generate_recipe,
    revise_recipe,
    suggest_substitutes,
)
from pantry.scan import ScanError, confirm_rows, scan_by_storage

# -- look and feel -------------------------------------------------------------
# CU Boulder palette (colors only, no university logos or marks):
# gold #CFB87C, black #000000, dark gray #565A5C, light gray #A2A4A3.
CU_GOLD = "#CFB87C"
CU_GOLD_DARK = "#B9A36A"
CU_BLACK = "#000000"
CU_DARK_GRAY = "#565A5C"
CU_LIGHT_GRAY = "#A2A4A3"

ASSETS = __import__("pathlib").Path(__file__).resolve().parent / "assets"


# Gradio serves files from this folder only (anything else returns 403).
gr.set_static_paths([ASSETS])


def photo_url(key: str) -> str:
    """URL of a tab's photo (pantry/assets/<key>.jpg), or "" when the file is
    missing: the banner then shows a dark gold gradient instead. Served as a
    normal image file (cached by the browser), not inlined into the page."""
    from urllib.parse import quote

    path = ASSETS / f"{key}.jpg"
    if not path.exists():
        return ""
    return "/gradio_api/file=" + quote(str(path))

THEME = gr.themes.Base(
    # first entry must be a Font object: launch() compares this theme with
    # the built-in ones font by font, and a plain string there crashes it
    font=[gr.themes.Font("Helvetica Neue"), "Helvetica", "Arial",
          "sans-serif"],
    radius_size=gr.themes.sizes.radius_lg,
).set(
    body_background_fill="#F4F0E8",
    body_text_color="#1C1B19",
    body_text_color_subdued=CU_DARK_GRAY,
    block_background_fill="rgba(255,255,255,0.86)",
    block_border_color="rgba(0,0,0,0.06)",
    block_label_text_color=CU_DARK_GRAY,
    block_title_text_color=CU_DARK_GRAY,
    block_shadow="0 10px 30px rgba(28,27,25,0.07)",
    border_color_primary="rgba(0,0,0,0.08)",
    color_accent=CU_GOLD,
    color_accent_soft="#F3ECD9",
    link_text_color="#7A6528",
    button_primary_background_fill=(
        f"linear-gradient(135deg, #DCC890 0%, {CU_GOLD} 55%, {CU_GOLD_DARK} 100%)"),
    button_primary_background_fill_hover=(
        f"linear-gradient(135deg, {CU_GOLD} 0%, {CU_GOLD_DARK} 100%)"),
    button_primary_text_color=CU_BLACK,
    button_primary_border_color="transparent",
    button_secondary_background_fill="#FFFFFF",
    button_secondary_background_fill_hover="#F7F1E1",
    button_secondary_text_color="#1C1B19",
    button_secondary_border_color="rgba(0,0,0,0.12)",
    button_cancel_background_fill="#FFFFFF",
    button_cancel_text_color="#9B2C2C",
    button_cancel_border_color="rgba(155,44,44,0.35)",
    slider_color=CU_GOLD,
    checkbox_background_color_selected=CU_GOLD,
    checkbox_border_color_selected=CU_GOLD,
    input_background_fill="#FFFFFF",
    input_border_color_focus=CU_GOLD,
)

SERIF = "'Playfair Display', 'Didot', 'Bodoni 72', Georgia, serif"

CSS = """
/* always reserve the scrollbar's space: otherwise switching between a long
   and a short tab adds/removes the scrollbar and the whole page (tab bar
   included) jumps sideways */
html { overflow-y: scroll; scrollbar-gutter: stable; }
:root { color-scheme: light; }
.gradio-container { max-width: 1120px !important; margin: 0 auto !important;
  padding-top: 18px !important; width: 100% !important; }
/* Gradio sizes the page to each tab's content, so a narrow tab (Help) made
   the page narrower and the centred tab bar jumped. Fixed width instead. */
.gradio-container > .main, .gradio-container .wrap.main, main.fillable,
.gradio-container .contain, div[role="tabpanel"], .tabs { width: 100% !important; }
body, .gradio-container { background:
  radial-gradient(1200px 500px at 85% -10%, rgba(207,184,124,0.18), transparent 60%),
  radial-gradient(900px 400px at -10% 10%, rgba(86,90,92,0.08), transparent 60%),
  #F4F0E8 !important; }

/* hero banner (your kitchen photo) */
/* Saved: the cookbook cover beside the plan picker */
#pantry-cookbook { border-radius: 20px; overflow: hidden; line-height: 0;
  height: 100%; box-shadow: 0 18px 44px rgba(0,0,0,0.16); }
#pantry-cookbook img { width: 100%; height: 100%; min-height: 300px;
  object-fit: cover; object-position: 42% center; display: block; }
#pantry-hero { position: relative; border-radius: 24px; overflow: hidden;
  min-height: 250px; padding: 44px 48px; display: flex; flex-direction: column;
  justify-content: flex-end; color: #fff;
  background-color: #111; background-position: center 50%;
  background-size: cover; background-repeat: no-repeat;
  box-shadow: 0 24px 60px rgba(0,0,0,0.25); animation: pantryRise .8s ease; }
#pantry-hero .eyebrow { color: GOLD; letter-spacing: .28em; font-size: .78rem;
  font-weight: 700; text-transform: uppercase; margin: 0 0 8px; }
#pantry-hero h1 { font-family: SERIF; font-size: 3.4rem; line-height: 1.02;
  margin: 0; color: #fff; font-weight: 700; letter-spacing: .01em; }
#pantry-hero h1 span { color: GOLD; font-style: italic; }
#pantry-hero p.tag { color: #EDEAE3; max-width: 560px; margin: 12px 0 18px;
  font-size: 1.05rem; line-height: 1.5; }
#pantry-hero .pills { display: flex; gap: 10px; flex-wrap: wrap; }
#pantry-hero a.pill { text-decoration: none; cursor: pointer;
  transition: background .2s ease, transform .2s ease, border-color .2s ease; }
#pantry-hero a.pill:hover { background: rgba(207,184,124,0.30);
  border-color: GOLD; transform: translateY(-1px); }
#pantry-hero a.pill .ext { opacity: .75; font-size: .8em; }
.promise-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 14px; }
a.promise-card { display: flex; flex-direction: column; gap: 8px; background: #fff;
  text-align: left; align-items: flex-start;
  border-radius: 18px; padding: 18px 20px; text-decoration: none; color: #1C1B19;
  box-shadow: 0 10px 26px rgba(0,0,0,0.06); border-top: 4px solid transparent;
  transition: transform .2s ease, box-shadow .2s ease, border-color .2s ease; }
a.promise-card:hover { transform: translateY(-3px); border-top-color: GOLD;
  box-shadow: 0 16px 32px rgba(0,0,0,0.10); }
a.promise-card b { font-size: 1.02rem; }
a.promise-card span { font-size: .95rem; line-height: 1.5; color: #2b2a27; flex: 1; }
a.promise-card em { font-style: normal; font-weight: 700; font-size: .85rem;
  color: #7A6528; }
.how-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 14px; }
.how-card { background: #fff; border-radius: 16px; padding: 16px 18px;
  box-shadow: 0 8px 22px rgba(0,0,0,0.06); border-top: 4px solid GOLD;
  transition: box-shadow .3s ease, transform .3s ease; scroll-margin: 90px; }
.how-card h4 { font-family: SERIF; font-size: 1.15rem; margin: 0 0 6px; }
.how-card p, .how-card li { font-size: .93rem; line-height: 1.5; color: #2b2a27; }
.how-card ul { margin: 4px 0 6px 18px; padding: 0; }
.how-card a, .how-sources a { color: #7A6528; font-weight: 600; }
.how-card.how-flash { box-shadow: 0 0 0 4px GOLD, 0 14px 30px rgba(0,0,0,0.12);
  transform: translateY(-2px); }
.how-sources { margin-top: 12px; font-size: .9rem; color: DARKGRAY; line-height: 1.8; }
#pantry-hero .pill { background: rgba(255,255,255,0.12); color: #fff;
  border: 1px solid rgba(207,184,124,0.55); border-radius: 999px;
  padding: 6px 14px; font-size: .85rem; backdrop-filter: blur(6px); }

/* per-tab photo banner (photo set inline; gradient when no photo) */
.pantry-banner-photo { position: relative; border-radius: 20px; overflow: hidden;
  min-height: 210px; padding: 30px 34px; display: flex; flex-direction: column;
  justify-content: center; color: #fff; animation: pantryRise .6s ease;
  background: linear-gradient(120deg, #0f0e0c 0%, #1f1c16 55%, #2c271d 100%);
  box-shadow: 0 16px 40px rgba(0,0,0,0.16); }
/* the photo fills the right ~70% and fades into the dark text panel, so a
   normal photo isn't squeezed into a thin, zoomed-in strip */
.pantry-banner-photo .pb-photo { position: absolute; top: 0; right: 0; bottom: 0;
  width: 70%; background-size: cover; background-repeat: no-repeat;
  -webkit-mask-image: linear-gradient(to right, transparent 0%, #000 32%);
  mask-image: linear-gradient(to right, transparent 0%, #000 32%); }
.pantry-banner-photo > :not(.pb-photo) { position: relative; z-index: 1;
  max-width: 52%; }
.pantry-banner-photo.no-photo { background-image:
  radial-gradient(600px 220px at 90% 10%, rgba(207,184,124,0.35), transparent 60%),
  linear-gradient(120deg, #0f0e0c 0%, #26221a 55%, #4a3f25 100%) !important; }
.pantry-banner-photo .eyebrow { color: GOLD; letter-spacing: .24em;
  font-size: .72rem; font-weight: 700; text-transform: uppercase; margin: 0 0 6px; }

/* slim wordmark above the tabs */
#pantry-brand { display: flex; align-items: baseline; gap: 14px; padding: 2px 6px; }
#pantry-brand .mark { font-family: SERIF; font-size: 1.7rem; font-weight: 700;
  color: #111; }
#pantry-brand .mark span { color: GOLD; font-style: italic; }
#pantry-brand .tag { color: DARKGRAY; font-size: .9rem; }

/* home quick-start cards */
.pantry-start { min-height: 150px; }
.pantry-start h3 { font-family: SERIF; margin: 0 0 4px; }
.pantry-banner-photo h2 { font-family: SERIF; color: #fff; margin: 0;
  font-size: 2rem; }
.pantry-banner-photo p { color: #EDEAE3; margin: 6px 0 0; }

/* tabs as pills */
div[role="tablist"] { gap: 2px; padding: 5px; margin: 18px 0 10px;
  background: rgba(255,255,255,0.75); border-radius: 999px;
  box-shadow: 0 8px 24px rgba(0,0,0,0.06); border: none !important;
  backdrop-filter: blur(8px); flex-wrap: wrap; }
button[role="tab"] { border-radius: 999px !important; border: none !important;
  padding: 7px 11px !important; font-weight: 600; font-size: .9rem !important;
  color: DARKGRAY; white-space: nowrap;
  transition: background .25s ease, color .25s ease, transform .2s ease; }
button[role="tab"]:hover { background: #F3ECD9; color: #000; }
button[role="tab"][aria-selected="true"] { background: #111 !important;
  color: GOLD !important; }
button[role="tab"]::after { display: none !important; }
div[role="tabpanel"] { animation: pantryFade .45s ease; }

/* cards, buttons, inputs */
/* no backdrop-filter on blocks: it makes every card its own stacking layer
   and the next card then covers dropdown menus */
.block { transition: box-shadow .3s ease; }
.option-list, ul.options { z-index: 1000 !important; }
.pantry-card, .pantry-card .block, .pantry-card .form { overflow: visible !important; }
button { transition: transform .15s ease, box-shadow .2s ease, background .2s ease !important; }
button:hover:not([role="tab"]) { transform: translateY(-1px);
  box-shadow: 0 8px 20px rgba(0,0,0,0.10); }
button.primary { font-weight: 700 !important; letter-spacing: .01em; }
.pantry-section h3 { font-family: SERIF; font-size: 1.45rem; margin: 18px 0 2px;
  color: #1C1B19; }
.pantry-intro p { color: DARKGRAY; margin: 2px 0 8px; font-size: .98rem; }
.pantry-banner { background: #FFF8E6; border-left: 4px solid GOLD;
  border-radius: 12px; padding: 10px 14px; }
.pantry-card { background: rgba(255,255,255,0.9); border-radius: 18px;
  padding: 18px 22px !important; box-shadow: 0 12px 30px rgba(0,0,0,0.06);
  animation: pantryFade .5s ease; }
.pantry-card h3 { font-family: SERIF; }
.gr-accordion, .accordion { border-radius: 16px !important; }
/* one font everywhere: tables default to a monospace font */
table, table *, .table-wrap, .cell-wrap, input, textarea {
  font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif !important; }
th, th * { font-weight: 700 !important; color: #1C1B19; }
/* readable text on lighter photo overlays */
#pantry-hero h1, #pantry-hero p, .pantry-banner-photo h2, .pantry-banner-photo p {
  text-shadow: 0 2px 14px rgba(0,0,0,0.55); }

/* Home: numbered path; the next step glows gold */
.pantry-step { border: 2px solid transparent; transition: border-color .3s ease,
  box-shadow .3s ease; }
.pantry-step-next { border-color: GOLD !important;
  box-shadow: 0 14px 34px rgba(207,184,124,0.35) !important; }
.pantry-step-status p { color: DARKGRAY; margin: 2px 0 10px; min-height: 3em; }

/* My Kitchen cards */
.pk-summary { display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 6px; }
.pk-chip { background: #fff; border: 1px solid rgba(0,0,0,0.08); border-radius: 999px;
  padding: 6px 14px; font-size: .9rem; font-weight: 600; color: #1C1B19;
  box-shadow: 0 4px 12px rgba(0,0,0,0.04); }
.pk-chip.pk-total { background: #111; color: GOLD; border-color: #111; }
.pk-chip.pk-chip-urgent { background: #FDECEA; color: #9B2C2C; border-color: #F5C2BC; }
.pk-group { font-family: SERIF; font-size: 1.2rem; margin: 18px 0 8px; color: #1C1B19; }
.pk-group span { font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif;
  font-size: .8rem; color: DARKGRAY; background: #EFE9DC; border-radius: 999px;
  padding: 2px 9px; margin-left: 6px; vertical-align: middle; }
.pk-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
  gap: 12px; }
.pk-card { background: #fff; border-radius: 16px; padding: 14px 16px 12px;
  border-left: 5px solid #D9D4C7; box-shadow: 0 8px 22px rgba(0,0,0,0.06);
  transition: transform .2s ease, box-shadow .2s ease; display: flex;
  flex-direction: column; gap: 8px; }
.pk-card:hover { transform: translateY(-2px); box-shadow: 0 14px 28px rgba(0,0,0,0.10); }
.pk-card.pk-urgent { border-left-color: #D64545; }
.pk-card.pk-soon { border-left-color: #E0A030; }
.pk-card.pk-fresh { border-left-color: #6BA368; }
.pk-name { font-weight: 700; font-size: 1rem; color: #1C1B19; line-height: 1.3;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden; overflow-wrap: anywhere; }
.pk-row { display: flex; justify-content: space-between; align-items: center; gap: 8px;
  flex-wrap: wrap; }
.pk-qty { background: #F3ECD9; color: #5E4B1E; border-radius: 8px; padding: 3px 9px;
  font-size: .85rem; font-weight: 600; }
.pk-badge { border-radius: 999px; padding: 3px 10px; font-size: .8rem; font-weight: 700; }
.pk-badge-urgent { background: #FDECEA; color: #9B2C2C; }
.pk-badge-soon { background: #FFF4DE; color: #8A5A00; }
.pk-badge-fresh { background: #E9F4E8; color: #2F6B2C; }
.pk-badge-none { background: #F1F0ED; color: DARKGRAY; }
.pk-meta { display: flex; justify-content: space-between; font-size: .78rem;
  color: DARKGRAY; }
.pk-empty { background: #fff; border-radius: 18px; padding: 28px; text-align: center;
  color: DARKGRAY; box-shadow: 0 10px 26px rgba(0,0,0,0.05); line-height: 1.7; }

/* editable tables: softer header and rows */
.table-wrap { border-radius: 14px !important; overflow: hidden; }
th { background: #F3ECD9 !important; }
footer { display: none !important; }

@keyframes pantryFade { from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: none; } }
@keyframes pantryRise { from { opacity: 0; transform: translateY(16px) scale(.99); }
  to { opacity: 1; transform: none; } }
/* animations never hide content: no fill-mode, so if the browser delays
   them (background tab) everything is still visible */
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; } }
@media (max-width: 700px) {
  #pantry-hero { padding: 28px 24px; min-height: 200px; }
  #pantry-hero h1 { font-size: 2.4rem; } }
"""
CSS = (CSS.replace("SERIF", SERIF).replace("DARKGRAY", CU_DARK_GRAY)
       .replace("GOLD", CU_GOLD))
# Playfair Display (free, Google Fonts) for headings; falls back to Didot /
# Georgia offline.
# The design is light-only (cream page, white cards). In a browser/OS set to
# dark mode Gradio adds class "dark" to <body> and switches its text to
# near-white -> white text on white cards. Keep the light theme always.
FORCE_LIGHT = (
    '<meta name="color-scheme" content="light">'
    "<script>(function () {"
    "  function light() {"
    "    if (document.body && document.body.classList.contains('dark')) {"
    "      document.body.classList.remove('dark'); } }"
    "  function watch() { light(); new MutationObserver(light).observe("
    "    document.body, {attributes: true, attributeFilter: ['class']}); }"
    "  if (document.body) { watch(); }"
    "  else { document.addEventListener('DOMContentLoaded', watch); }"
    "})();</script>"
)

HEAD = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:'
        'ital,wght@0,600;0,700;1,600&display=swap" rel="stylesheet">'
        + FORCE_LIGHT)

# --- Loading state -----------------------------------------------------------
# Gradio's default loading look (grey box over each output, pulsing border,
# "processing | 2.4/18.0s" timer) is replaced by ONE app-wide indicator:
# a thin gold bar along the top of the page plus a soft dim over the page with
# a small card (sliding gold bar + a message that fits the current tab).
# Pure CSS/JS in the page head; no Python handler changes.
LOADING_CSS = """
/* hide Gradio's per-component timers, grey covers and pulsing borders */
.progress-text, .meta-text, .meta-text-center, .eta-bar,
.progress-bar-wrap { display: none !important; }
.generating { border-color: transparent !important; animation: none !important; }
.wrap.default:not(.hide), .wrap.center:not(.hide) {
  background: transparent !important; }
.wrap.default:not(.hide) svg, .wrap.center:not(.hide) svg { display: none !important; }
.pending { opacity: 1 !important; }

#pantry-busy-top { position: fixed; top: 0; left: 0; right: 0; height: 3px;
  z-index: 10001; overflow: hidden; opacity: 0; transition: opacity .25s ease;
  pointer-events: none; }
#pantry-busy-top::before { content: ""; position: absolute; top: 0; bottom: 0;
  width: 35%; left: -35%; border-radius: 3px;
  background: linear-gradient(90deg, transparent, GOLD, #E9D9A6, GOLD, transparent);
  animation: pantrySlide 1.25s cubic-bezier(.45,0,.25,1) infinite; }

#pantry-busy { position: fixed; inset: 0; z-index: 10000; display: flex;
  align-items: center; justify-content: center; opacity: 0; visibility: hidden;
  background: rgba(24, 22, 18, 0.34); backdrop-filter: blur(2.5px);
  -webkit-backdrop-filter: blur(2.5px);
  transition: opacity .3s ease, visibility 0s linear .3s; cursor: progress; }
#pantry-busy .pb-card { background: rgba(255,255,255,0.97); border-radius: 22px;
  padding: 24px 30px 22px; width: min(380px, 86vw); text-align: center;
  box-shadow: 0 30px 80px rgba(0,0,0,0.28); transform: translateY(8px) scale(.98);
  transition: transform .35s cubic-bezier(.2,.8,.2,1); }
#pantry-busy .pb-title { font-family: SERIF; font-size: 1.35rem; font-weight: 700;
  color: #1C1B19; margin: 0 0 4px; }
#pantry-busy .pb-time { color: DARKGRAY; font-size: .8rem; margin: 10px 0 0;
  font-variant-numeric: tabular-nums; }
#pantry-busy .pb-step { color: DARKGRAY; font-size: .92rem; min-height: 1.4em;
  margin: 0 0 16px; transition: opacity .3s ease; }
#pantry-busy .pb-track { position: relative; height: 6px; border-radius: 999px;
  background: #EFE9DC; overflow: hidden; }
#pantry-busy .pb-track::before { content: ""; position: absolute; top: 0; bottom: 0;
  width: 40%; left: -40%; border-radius: 999px;
  background: linear-gradient(90deg, #DCC890, GOLD, GOLDDARK);
  animation: pantrySlide 1.4s cubic-bezier(.45,0,.25,1) infinite; }
body.pantry-is-busy #pantry-busy { opacity: 1; visibility: visible;
  transition: opacity .3s ease, visibility 0s; }
body.pantry-is-busy #pantry-busy .pb-card { transform: none; }
body.pantry-is-busy #pantry-busy-top { opacity: 1; }
@keyframes pantrySlide { from { left: -40%; } to { left: 100%; } }
@media (prefers-reduced-motion: reduce) {
  #pantry-busy .pb-track::before, #pantry-busy-top::before {
    animation: none !important; left: 0; width: 100%; opacity: .6; } }
"""
LOADING_CSS = (LOADING_CSS.replace("GOLDDARK", CU_GOLD_DARK)
               .replace("SERIF", SERIF).replace("DARKGRAY", CU_DARK_GRAY)
               .replace("GOLD", CU_GOLD))
CSS = CSS + LOADING_CSS

LOADING_JS = r"""<script>(function () {
  // Per tab: [title, what is actually happening]. No fake step-by-step
  // progress: the page can't see which step the server is on, so it says
  // what the whole job does and shows the real elapsed time.
  var MSG = {
    "Inventory": ["Reading your photos",
      "Listing what's in each photo. Usually 5–30 seconds per photo."],
    "Cook Now": ["Cooking up your recipe",
      "Writing it, then checking every ingredient, calorie and price. " +
      "Usually 10–40 seconds."],
    "Reverse Engineer": ["Studying the dish",
      "Identifying it, writing a home version and checking it. " +
      "Usually 20–60 seconds."],
    "Meal Plan": ["Planning your meals",
      "One checked recipe per day, then your shopping list. " +
      "Longer plans take a few minutes."],
    "Targets": ["Saving", "Finding your nearest store."],
    "": ["Working on it", "One moment."]
  };
  var DELAY = 350;      // ms before showing: quick clicks never flash
  var MAX_MS = 600000;  // never block the page for more than 10 minutes
  var busySince = 0, showTimer = null, clock = null, shown = false;
  var gaveUp = false;   // hit MAX_MS: stay hidden until this request ends

  function activeTab() {
    var t = document.querySelector('button[role="tab"][aria-selected="true"]');
    var label = t ? t.innerText : "";
    for (var k in MSG) { if (k && label.indexOf(k) !== -1) return MSG[k]; }
    return MSG[""];
  }
  function build() {
    if (document.getElementById("pantry-busy")) return;
    var top = document.createElement("div"); top.id = "pantry-busy-top";
    var o = document.createElement("div"); o.id = "pantry-busy";
    o.setAttribute("role", "status"); o.setAttribute("aria-live", "polite");
    o.innerHTML = '<div class="pb-card"><p class="pb-title"></p>' +
      '<p class="pb-step"></p><div class="pb-track"></div>' +
      '<p class="pb-time"></p></div>';
    document.body.appendChild(top); document.body.appendChild(o);
  }
  function tick() {
    var el = document.querySelector("#pantry-busy .pb-time");
    if (el && busySince) el.textContent =
      Math.round((Date.now() - busySince) / 1000) + " s";
  }
  function show() {
    build(); shown = true;
    var m = activeTab();
    document.querySelector("#pantry-busy .pb-title").textContent = m[0];
    document.querySelector("#pantry-busy .pb-step").textContent = m[1];
    tick(); clock = setInterval(tick, 1000);
    document.body.classList.add("pantry-is-busy");
  }
  function hide() {
    clearTimeout(showTimer); showTimer = null;
    clearInterval(clock); clock = null;
    shown = false;
    document.body.classList.remove("pantry-is-busy");
  }
  function isBusy() {
    return !!document.querySelector(".progress-text, .eta-bar, .generating");
  }
  function check() {
    if (isBusy()) {
      if (gaveUp) return;                 // already released the page
      if (!busySince) busySince = Date.now();
      if (Date.now() - busySince > MAX_MS) { gaveUp = true; hide(); return; }
      if (!shown && !showTimer) showTimer = setTimeout(function () {
        showTimer = null; if (isBusy() && !gaveUp) show(); }, DELAY);
    } else {
      if (shown || showTimer) hide();
      busySince = 0; gaveUp = false;      // next request starts fresh
    }
  }
  function start() {
    build();
    new MutationObserver(check).observe(document.body,
      {subtree: true, childList: true, attributes: true, attributeFilter: ["class"]});
    setInterval(check, 500);  // backstop in case a mutation is missed
  }
  if (document.body) start(); else document.addEventListener("DOMContentLoaded", start);
})();</script>"""
HEAD = HEAD + LOADING_JS

# Dark only behind the text (left); the photo shows clearly on the right.
_OVERLAY = ("linear-gradient(100deg, rgba(0,0,0,0.80) 0%, "
            "rgba(0,0,0,0.45) 42%, rgba(0,0,0,0.0) 75%)")



def _bg(url: str, overlay: str) -> str:
    return f"background-image: {overlay}, url('{url}');" if url else ""


HERO_ALT = ("Pantry: The Cookbook. Delicious, practical recipes that are: "
            "verified recipes; USDA nutrition guidance; real Kroger prices; "
            "designed to reduce food waste.")


def cookbook_html() -> str:
    """The "Pantry: The Cookbook" cover (Saved tab, beside the plans)."""
    import html

    cover = photo_url("hero_cookbook")
    if not cover:
        return ""
    return (f'<div id="pantry-cookbook"><img src="{cover}" '
            f'alt="{html.escape(HERO_ALT)}"></div>')


# Source links (each checked to load on 2026-11-30).
USDA_FDC_URL = "https://fdc.nal.usda.gov/"
KROGER_API_URL = "https://developer.kroger.com/"
EPA_FOOD_URL = "https://www.epa.gov/sustainable-management-food"
QWEN_URL = "https://huggingface.co/cyankiwi/Qwen3.6-35B-A3B-AWQ-4bit"
NEMOTRON_URL = "https://huggingface.co/nvidia/Nemotron-3-Embed-1B-BF16"

# Hero badges: (label, target). A URL opens in a new tab; "#how-..." jumps to
# that part of "How Pantry Works" on the Help tab. Recipes are written by AI
# and checked by Pantry, so "Verified Recipes" explains that rather than
# pointing at an outside recipe source.
HERO_PILLS = [
    ("✅ Verified Recipes", "#how-verified"),
    ("🥦 USDA Nutrition", USDA_FDC_URL),
    ("🛒 Real Kroger Prices", KROGER_API_URL),
    ("♻️ Less Food Waste", "#how-waste"),
]


def _pill(label: str, target: str) -> str:
    import html
    if target.startswith("#"):
        return (f'<a class="pill" href="{target}" data-pantry-goto="{target[1:]}" '
                f'title="How this works">{html.escape(label)}</a>')
    return (f'<a class="pill" href="{target}" target="_blank" '
            f'rel="noopener noreferrer" title="Opens the source in a new tab">'
            f'{html.escape(label)} <span class="ext">↗</span></a>')


# Home "How Pantry Keeps It Honest" cards: (title, text, How Pantry Works card)
PROMISES = [
    ("✅ Verified Recipes", "Every ingredient and amount is checked against "
     "your kitchen before a recipe is verified.", "how-verified"),
    ("🥦 Real Nutrition", "Calories and macros come from USDA FoodData "
     "Central and Python math, never the AI's guess.", "how-nutrition"),
    ("🛒 Real Kroger Prices", "Costs come from your nearest Kroger store, and "
     "cheaper swaps are re-checked.", "how-prices"),
    ("♻️ Less Food Waste", "Use What Spoils First cooks the oldest food "
     "first, and I Cooked This keeps your kitchen list up to date.",
     "how-waste"),
]


def promise_cards_html() -> str:
    """The four promise cards; each opens its "How Pantry Works" card (with
    the sources) on the Help tab, like the hero badges."""
    import html
    cards = "".join(
        f'<a class="promise-card" href="#{target}" data-pantry-goto="{target}">'
        f"<b>{html.escape(title)}</b><span>{html.escape(text)}</span>"
        '<em>Learn more &amp; sources →</em></a>'
        for title, text, target in PROMISES)
    return f'<div class="promise-grid">{cards}</div>'


def _ext(url: str, text: str) -> str:
    return (f'<a href="{url}" target="_blank" rel="noopener noreferrer">'
            f"{text} ↗</a>")


HOW_IT_WORKS_HTML = (
    '<div class="how-grid">'
    '<div class="how-card" id="how-verified"><h4>✅ Verified Recipes</h4>'
    "<p>Recipes are <b>written by an AI model</b> (Qwen, on the course "
    "server), not copied from a recipe site. Pantry then <b>checks</b> "
    "every one before calling it verified:</p><ul>"
    "<li>every ingredient is in your kitchen (or staples), in an amount you "
    "actually have; names are matched exactly, by alias, then with "
    "Nemotron embeddings (similarity 0.92 or higher)</li>"
    "<li>nutrition comes from USDA, prices from Kroger, both computed by "
    "Python, never guessed by the AI</li>"
    "<li>your diet, goals and budget are respected</li></ul>"
    "<p>A recipe that fails gets the exact errors back and is rewritten "
    "(up to 3 attempts). If it still fails, you see it marked "
    "<b>UNVERIFIED</b> with every problem listed.</p></div>"
    '<div class="how-card" id="how-nutrition"><h4>🥦 USDA Nutrition</h4>'
    "<p>Calories, protein, carbs and fat come from the U.S. government's "
    + _ext(USDA_FDC_URL, "USDA FoodData Central")
    + " database: values per 100 g, multiplied by the grams in the recipe. "
    "If USDA has no match for an ingredient, Pantry says so instead of "
    "inventing a number.</p></div>"
    '<div class="how-card" id="how-prices"><h4>🛒 Real Kroger Prices</h4>'
    "<p>Prices come live from the "
    + _ext(KROGER_API_URL, "Kroger Products API")
    + " at the Kroger store nearest your ZIP code (within 50 miles). A "
    "recipe is charged for the share of each package it uses; staples "
    "like salt count as free. Without Kroger keys, prices show as "
    "unavailable, never made up.</p></div>"
    '<div class="how-card" id="how-waste"><h4>♻️ Less Food Waste</h4>'
    "<p>According to the "
    + _ext(EPA_FOOD_URL, "U.S. EPA")
    + ", a family of four wastes almost $3,000 of food a year. Pantry "
    "starts from what you already have: <b>♻️ Use What Spoils First</b> "
    "cooks the items closest to going bad, the Home tab lists what to use "
    "soon, and <b>🍳 I Cooked This</b> keeps your kitchen list accurate.</p>"
    "</div></div>"
    '<div class="how-sources"><b>All sources:</b> '
    + " · ".join([_ext(USDA_FDC_URL, "USDA FoodData Central"),
                  _ext(KROGER_API_URL, "Kroger Products API"),
                  _ext(QWEN_URL, "Qwen3.6-35B-A3B (recipes, photos)"),
                  _ext(NEMOTRON_URL, "Nemotron-3-Embed-1B (name matching)"),
                  _ext(EPA_FOOD_URL, "EPA: Sustainable Management of Food")])
    + "</div>"
)

# Hero badges like "#how-verified": open the Help tab, then scroll to and
# briefly highlight that card.
GOTO_JS = r"""<script>(function () {
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-pantry-goto]");
    if (!a) return;
    e.preventDefault();
    var id = a.getAttribute("data-pantry-goto");
    var tab = [].slice.call(document.querySelectorAll('button[role="tab"]'))
      .filter(function (t) { return t.innerText.indexOf("Help") !== -1; })[0];
    if (tab) tab.click();
    var tries = 0;
    (function find() {
      var el = document.getElementById(id);
      if (el && el.offsetParent) {
        el.scrollIntoView({behavior: "smooth", block: "center"});
        el.classList.add("how-flash");
        setTimeout(function () { el.classList.remove("how-flash"); }, 1800);
      } else if (tries++ < 20) { setTimeout(find, 100); }
    })();
  });
})();</script>"""
HEAD = HEAD + GOTO_JS


def hero_html() -> str:
    """The big Pantry hero (Home tab only): the kitchen photo."""
    return (
        f'<div id="pantry-hero" style="{_bg(photo_url("home"), _OVERLAY)}">'
        '<p class="eyebrow">Welcome home</p>'
        "<h1>Pantry<span>.</span></h1>"
        '<p class="tag">Cook beautifully from what you already have. Every '
        "recipe is checked against your kitchen, real USDA nutrition and real "
        "store prices.</p>"
        '<div class="pills">'
        + "".join(_pill(*p) for p in HERO_PILLS)
        + "</div>"
        "</div>"
    )


# where each photo's subject is, so the right part stays in frame
PHOTO_FOCUS = {
    "inventory": "center 45%", "cook": "center 50%", "reverse": "center 45%",
    "plan": "center 50%", "targets": "60% 55%", "saved": "35% 45%",
    "settings": "center 60%",
}


def banner(key: str, eyebrow: str, title: str, text: str) -> None:
    """A tab's banner: dark text panel on the left, the tab's photo on the
    right; a gold gradient when its photo is missing."""
    import html

    url = photo_url(key)
    photo = (f'<div class="pb-photo" style="background-image: url(\'{url}\'); '
             f'background-position: {PHOTO_FOCUS.get(key, "center")};"></div>'
             if url else "")
    cls = "pantry-banner-photo" + ("" if url else " no-photo")
    gr.HTML(
        f'<div class="{cls}">{photo}'
        f'<p class="eyebrow">{html.escape(eyebrow)}</p>'
        f"<h2>{html.escape(title)}</h2><p>{html.escape(text)}</p></div>"
    )


BRAND_HTML = (
    '<div id="pantry-brand"><span class="mark">Pantry<span>.</span></span>'
    '<span class="tag">Your kitchen, verified</span></div>'
)


# Dropdowns whose choices are filled in after startup (from the database).
# Gradio checks a submitted value against the choices the component had at
# STARTUP, so without this every pick errors ("Value: '69' is not in the list
# of choices: []"). Safe: each handler validates the value itself (IDs are
# looked up, ingredient names are checked against the kitchen).
LIVE_CHOICES = {"allow_custom_value": True}


def intro(text: str) -> None:
    """One short line of grey helper text under a tab or section."""
    gr.Markdown(text, elem_classes=["pantry-intro"])


def section(title: str) -> None:
    gr.Markdown(f"### {title}", elem_classes=["pantry-section"])


# Data keys (what the database and code use) and the column titles people see.
EDITOR_COLUMNS = ["name", "quantity", "unit", "days_left", "storage"]
EDITOR_HEADERS = ["Name", "Quantity", "Unit", "Days Left", "Storage"]
INVENTORY_COLUMNS = ["id", "name", "quantity", "unit", "days_left", "storage", "source"]
INVENTORY_HEADERS = ["ID", "Name", "Quantity", "Unit", "Days Left", "Storage", "Source"]
_HEADER_TO_KEY = {h: k for h, k in zip(INVENTORY_HEADERS, INVENTORY_COLUMNS)}

TABS = [
    "🏠 Home",
    "🧺 Inventory",
    "🍳 Cook Now",
    "📸 Reverse Engineer",
    "🗓️ Meal Plan",
    "🎯 Targets & Budget",
    "📚 Saved",
    "⚙️ Help",
]

VISION_UNAVAILABLE = (
    "Could not reach the vision service, please try again. (Class endpoints "
    "missing or unreachable — check class-endpoints.txt and your connection.)"
)
NO_PHOTOS = ("Add at least one photo first (🧊 Fridge, ❄️ Freezer or "
             "🥫 Pantry).")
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
    rows = [{h: cand.get(c) for c, h in zip(EDITOR_COLUMNS, EDITOR_HEADERS)}
            for cand in candidates]
    return pd.DataFrame(rows, columns=EDITOR_HEADERS)


def df_to_rows(df: pd.DataFrame) -> list[dict]:
    if df is None or len(df) == 0:
        return []
    out = []
    for rec in df.to_dict("records"):
        rec = {_HEADER_TO_KEY.get(k, k): v for k, v in rec.items()}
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
    return pd.DataFrame(columns=EDITOR_HEADERS)



# -- My Kitchen cards -------------------------------------------------------------

STORAGE_GROUPS = [("fridge", "🧊 Fridge"), ("freezer", "❄️ Freezer"),
                  ("pantry", "🥫 Pantry"), (None, "📦 Other")]


def _amount(item) -> str:
    qty = item.get("quantity")
    try:
        qty_txt = f"{float(qty):g}" if qty not in (None, "") else ""
    except (TypeError, ValueError):
        qty_txt = str(qty)
    return f"{qty_txt} {item.get('unit') or ''}".strip() or "Amount not set"


def _freshness(days) -> tuple[str, str]:
    """(css class, label) for a days-left badge."""
    if days is None:
        return "none", "No date"
    days = int(days)
    if days < 0:
        return "urgent", "⚠️ Past date"
    if days == 0:
        return "urgent", "⏳ Use today"
    if days <= 2:
        return "urgent", f"⏳ {days} day{'s' if days != 1 else ''} left"
    if days <= 5:
        return "soon", f"🕒 {days} days left"
    return "fresh", f"🌿 {days} days left"


def kitchen_cards_html(items: list[dict]) -> str:
    """The confirmed inventory as cards grouped by storage, soonest first."""
    import html

    if not items:
        return ('<div class="pk-empty">🧺 <b>Your kitchen is empty.</b><br>'
                "Snap a photo or add items above, then save them here.</div>")
    soon = sum(1 for i in items if i.get("days_left") is not None
               and int(i["days_left"]) <= 2)
    groups = {key: [] for key, _ in STORAGE_GROUPS}
    for item in items:
        where = str(item.get("storage") or "").lower()
        groups[where if where in groups else None].append(item)
    chips = [f'<span class="pk-chip pk-total">{len(items)} item(s)</span>']
    chips += [f'<span class="pk-chip">{label} {len(groups[key])}</span>'
              for key, label in STORAGE_GROUPS if groups[key]]
    if soon:
        chips.append(f'<span class="pk-chip pk-chip-urgent">⏳ {soon} to use '
                     "soon</span>")
    out = ['<div class="pk-summary">' + "".join(chips) + "</div>"]
    for key, label in STORAGE_GROUPS:
        group = sorted(groups[key], key=lambda i: (
            i.get("days_left") is None, i.get("days_left") or 0,
            str(i.get("name", "")).lower()))
        if not group:
            continue
        out.append(f'<h4 class="pk-group">{label} <span>{len(group)}</span></h4>'
                   '<div class="pk-grid">')
        for item in group:
            cls, badge = _freshness(item.get("days_left"))
            name = str(item.get("name") or "")
            name = name[:1].upper() + name[1:]
            source = ("📸 Scanned" if item.get("source") == "scan"
                      else "✍️ Added")
            out.append(
                f'<div class="pk-card pk-{cls}">'
                f'<div class="pk-name" title="{html.escape(name)}">'
                f'{html.escape(name)}</div>'
                f'<div class="pk-row"><span class="pk-qty">'
                f'{html.escape(_amount(item))}</span>'
                f'<span class="pk-badge pk-badge-{cls}">{badge}</span></div>'
                f'<div class="pk-meta">{source}<span>ID {item.get("id")}</span>'
                "</div></div>")
        out.append("</div>")
    return "".join(out)


def remove_choices(items: list[dict]) -> list[tuple[str, str]]:
    """(label, item id) pairs for the remove picker."""
    return [(f"{i.get('name')} · {_amount(i)} (ID {i.get('id')})", str(i["id"]))
            for i in items]


# -- Home tab ------------------------------------------------------------------

def kitchen_snapshot(db) -> str:
    """One line about the user's kitchen for the Home tab."""
    items = db.list_items()
    from pantry.text import md_escape
    if not items:
        return ("🧺 **Your kitchen is empty.** Start by stocking it: snap a "
                "photo or type in what you have.")
    soon = sorted((i for i in items if i.get("days_left") is not None
                   and i["days_left"] <= 2), key=lambda i: i["days_left"])
    line = f"🧺 **{len(items)} item(s) in your kitchen.**"
    if soon:
        names = ", ".join(md_escape(i["name"]) for i in soon[:3])
        more = f" and {len(soon) - 3} more" if len(soon) > 3 else ""
        line += (f" ⏳ Use soon: {names}{more}. Tick **♻️ Use What Spoils "
                 "First** in Cook Now.")
    return line


def home_steps(db) -> dict:
    """Status text for the three Home steps + which step to do next.

    Returns {"kitchen", "goals", "cook", "next"} where next is 1, 2 or 3.
    Step 2 (goals) is optional: it never blocks step 3.
    """
    from pantry.diet import describe, is_active
    from pantry.targets import MacroTargets, consistency_problem

    items = db.list_items()
    if items:
        kitchen = f"✅ **{len(items)} item(s) saved.**"
        soon = sorted((i for i in items if i.get("days_left") is not None
                       and i["days_left"] <= 2), key=lambda i: i["days_left"])
        if soon:
            kitchen += " ⏳ Use soon: " + ", ".join(i["name"] for i in soon[:3]) + "."
    else:
        kitchen = "👉 **Start here.** Snap a photo or type in what you have."

    targets = db.get_targets()
    diet = db.get_diet()
    budget = db.get_budget()
    goal_bits, problem = [], None
    labels = {"energy_kcal": " kcal", "protein_g": " g protein",
              "carbs_g": " g carbs", "fat_g": " g fat"}
    if targets:
        goal_bits.append(", ".join(f"{v:g}{labels[k]}" for k, v in targets.items()
                                   if k in labels) + " per meal")
        problem = consistency_problem(MacroTargets(
            mode="per_meal",
            values={k: v for k, v in targets.items() if k in labels},
            tolerance_pct=targets.get("tolerance_pct", 10)))
    if is_active(diet):
        goal_bits.append(describe(diet))
    if budget:
        goal_bits.append(f"budget ${budget['max_cost']:.2f} per recipe")
    if problem:
        goals = ("⚠️ **These targets can't all be met:** " + problem +
                 " Fix them, or recipes stay UNVERIFIED.")
    elif goal_bits:
        goals = "✅ " + "; ".join(goal_bits) + "."
    else:
        goals = ("Optional. Skip it for good food from what you have, or set "
                 "calories, macros, a diet or a budget.")

    plans = db.list_plans()
    if plans:
        cook = (f"Last plan: **{plans[0]['name']}** ({plans[0]['created_at']}). "
                "Find it under 📚 Saved.")
    else:
        cook = "Make one recipe for tonight, or plan up to 7 days at once."

    nxt = 1 if not items else (2 if problem else 3)
    return {"kitchen": kitchen, "goals": goals, "cook": cook, "next": nxt}


_STEP_CLASSES = ["pantry-card", "pantry-step"]


def _select_tab(tab_id: str):
    """Handler that switches the main Tabs to ``tab_id`` (no inputs)."""
    def handler():
        return gr.Tabs(selected=tab_id)
    return handler


def _home_tab(app, app_state):
    """Hero + a numbered 1-2-3 path. Returns [(button, target tab id)],
    wired up once the Tabs container exists."""
    with gr.Tab(TABS[0], id="home") as home_tab:
        gr.HTML(hero_html())
        section("🧭 Your Path: Three Steps")
        intro("Work left to right. The gold card is your next step.")
        buttons, cols, texts = [], [], []
        steps = [
            ("1 · Stock Your Kitchen",
             [("🧺 Add or Review Food →", "inventory", "primary")]),
            ("2 · Set Your Goals (Optional)",
             [("🎯 Set Goals →", "targets", "secondary")]),
            ("3 · Cook",
             [("🍳 Make Tonight's Recipe →", "cook", "primary"),
              ("🗓️ Plan My Week →", "plan", "secondary")]),
        ]
        with gr.Row(equal_height=True):
            for title, btns in steps:
                with gr.Column(elem_classes=list(_STEP_CLASSES)) as col:
                    section(title)
                    md = gr.Markdown("", elem_classes=["pantry-step-status"])
                    for label, target, variant in btns:
                        buttons.append((gr.Button(label, variant=variant), target))
                cols.append(col)
                texts.append(md)
        section("✨ How Pantry Keeps It Honest")
        gr.HTML(promise_cards_html())

        def refresh():
            st = home_steps(app_state.db)
            out = [st["kitchen"], st["goals"], st["cook"]]
            for i in range(3):
                cls = list(_STEP_CLASSES) + (["pantry-step-next"]
                                             if st["next"] == i + 1 else [])
                out.append(gr.Column(elem_classes=cls))
            return out

        outputs = texts + cols
        app.load(refresh, None, outputs)
        home_tab.select(refresh, None, outputs)
    return buttons


# -- Inventory tab -----------------------------------------------------------

def _inventory_tab(app, app_state) -> None:
    with gr.Tab(TABS[1], id="inventory") as inventory_tab:
        banner("inventory", "Inventory", "Stock Your Kitchen",
               "Snap a photo or type it in, check the list, then save it. "
               "Everything else starts here.")
        with gr.Row(equal_height=True):
            with gr.Column(elem_classes=["pantry-card"], scale=2):
                section("📸 Snap Your Fridge, Freezer or Pantry")
                intro("Add a photo (or a few) for each spot. Pantry lists what "
                      "it sees and files each item where you took the photo. "
                      "Any one spot is enough.")
                with gr.Row():
                    uploads = [
                        gr.File(label=label, file_count="multiple",
                                file_types=["image"], height=120)
                        for label in ("🧊 Fridge", "❄️ Freezer", "🥫 Pantry")
                    ]
                scan_btn = gr.Button("📸 Scan Photos", variant="primary")
            with gr.Column(elem_classes=["pantry-card"], scale=1):
                section("✍️ Or Enter It Yourself")
                intro("No photo? Add a row for each item and type its name, "
                      "amount and unit (g, kg, lb, oz, cups, each…).")
                add_row_btn = gr.Button("➕ Add a Row", variant="secondary")
                intro("Tip: \"Days Left\" is how long until it spoils. Pantry "
                      "uses it to cook the oldest food first.")

        section("📝 Check Your List")
        intro("Fix anything the scan got wrong. Only what you save is used "
              "for recipes.")
        editor = gr.Dataframe(
            value=empty_editor(),
            headers=EDITOR_HEADERS,
            datatype=EDITOR_DATATYPES,  # numbers must be typeable
            interactive=True,
            label="Your List — Edit, Add or Delete Before Saving",
        )
        with gr.Row():
            remove_btn = gr.Button("🗑️ Remove Selected Rows", size="sm")
            clear_btn = gr.Button("↺ Clear List", size="sm")
        confirm_btn = gr.Button("✅ Save to My Kitchen", variant="primary")
        scan_status = gr.Markdown("")

        section("🧺 My Kitchen")
        intro("Everything Pantry cooks with, grouped by where it's stored. "
              "Items that spoil soonest come first.")
        inv_table = gr.HTML(kitchen_cards_html([]))
        with gr.Row(equal_height=True):
            remove_pick = gr.Dropdown(
                choices=[], multiselect=True, scale=4,
                label="Choose Items to Remove", **LIVE_CHOICES)
            remove_inv_btn = gr.Button("🗑️ Remove", size="sm", scale=1)
            clear_inv_btn = gr.Button("🧹 Clear Everything", size="sm",
                                      variant="stop", scale=1)
        inv_status = gr.Markdown("")

        with gr.Accordion("🧂 Pantry Staples (Always Available)", open=False):
            intro("Things you always have, like salt, water and cooking oil. "
                  "One per line or separated by commas.")
            staples_box = gr.Textbox(
                value=", ".join(app_state.db.get_staples()),
                lines=3,
                label="Staples",
            )
            staples_btn = gr.Button("💾 Save Staples", size="sm")
            staples_status = gr.Markdown("")

        # -- wiring ---------------------------------------------------------
        sel_state = gr.State(value=[])

        def refresh_inventory():
            """(cards HTML, remove-picker update) for the current kitchen."""
            items = app_state.db.list_items()
            return (kitchen_cards_html(items),
                    gr.update(choices=remove_choices(items), value=[]))

        def do_scan(fridge, freezer, pantry, current_df, selected):
            groups = {"fridge": list(fridge or []),
                      "freezer": list(freezer or []),
                      "pantry": list(pantry or [])}
            n_photos = sum(len(v) for v in groups.values())
            if not n_photos:
                return current_df, NO_PHOTOS, selected
            if app_state.clients is None:
                return current_df, VISION_UNAVAILABLE, selected
            try:
                candidates = scan_by_storage(app_state.clients, groups)
                new_df = candidates_to_df(candidates)
                per_spot = ", ".join(
                    f"{sum(1 for c in candidates if c.get('storage') == k)} "
                    f"in the {k}" for k, v in groups.items() if v)
                msg = (f"📸 Found {len(candidates)} item(s) in {n_photos} "
                       f"photo(s): {per_spot}. Check the list below, then "
                       "save it.")
                return new_df, msg, []  # new rows -> old selection is stale
            except ScanError as exc:
                return current_df, f"⚠️ {exc}", selected
            except Exception as exc:  # network/model errors -> recoverable
                return current_df, friendly_error("scan the photos", exc), selected

        def do_add_row(current_df):
            row = pd.DataFrame([{"Name": "", "Quantity": None, "Unit": "",
                                 "Days Left": None, "Storage": ""}],
                               columns=EDITOR_HEADERS)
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
            if saved == 0:
                msg = "⚠️ Nothing to save yet. Scan a photo or add a row first."
            else:
                msg = (f"✅ Saved {saved} item(s) to your kitchen. **Next:** "
                       "make tonight's recipe on 🍳 Cook Now or plan the week "
                       "on 🗓️ Meal Plan (goals on 🎯 Targets & Budget are "
                       "optional).")
            if skipped:
                msg += f" Skipped {skipped} empty row(s)."
            return (empty_editor(), msg, *refresh_inventory(), [])

        def do_remove_inventory(selected_ids):
            # The picker's values are item IDs, so removal can never hit the
            # wrong item even if another browser tab changed the list.
            existing = {i["id"] for i in app_state.db.list_items()}
            removed = 0
            for value in selected_ids or []:
                try:
                    item_id = int(value)
                except (TypeError, ValueError):
                    continue
                if item_id in existing:  # only count what really was there
                    app_state.db.delete_item(item_id)
                    existing.discard(item_id)
                    removed += 1
            msg = (f"🗑️ Removed {removed} item(s)." if removed else
                   "Choose items to remove first.")
            return (*refresh_inventory(), msg)

        CLEAR_LABEL = "🧹 Clear Everything"
        CONFIRM_SECONDS = 10

        def do_clear_inventory(armed_at):
            """Two clicks to wipe the kitchen: the first only arms the button
            (one click used to delete everything, with no undo)."""
            import time

            items = app_state.db.list_items()
            now = time.time()
            if not items:
                return (*refresh_inventory(), "Your kitchen is already empty.",
                        gr.update(value=CLEAR_LABEL), 0.0)
            if not armed_at or now - armed_at > CONFIRM_SECONDS:
                return (gr.update(), gr.update(),
                        f"⚠️ This removes all {len(items)} item(s) from your "
                        f"kitchen and can't be undone. Click **Clear "
                        f"Everything** again within {CONFIRM_SECONDS} seconds "
                        "to confirm.",
                        gr.update(value=f"⚠️ Click Again to Clear All "
                                        f"{len(items)} Items"), now)
            app_state.db.clear_items()
            return (*refresh_inventory(), "🧹 Kitchen cleared.",
                    gr.update(value=CLEAR_LABEL), 0.0)

        def do_save_staples(text):
            app_state.db.set_staples(parse_staples_text(text))
            return f"✅ Saved {len(app_state.db.get_staples())} staples."

        def refresh_staples_box():
            return ", ".join(app_state.db.get_staples())

        scan_btn.click(do_scan, [*uploads, editor, sel_state],
                       [editor, scan_status, sel_state])
        editor.select(on_editor_select, [sel_state], [sel_state])
        add_row_btn.click(do_add_row, [editor], [editor])
        remove_btn.click(do_remove_selected, [editor, sel_state],
                         [editor, sel_state])
        clear_btn.click(lambda: (empty_editor(), []), None,
                        [editor, sel_state])
        confirm_btn.click(do_confirm, [editor],
                          [editor, scan_status, inv_table, remove_pick,
                           sel_state])
        remove_inv_btn.click(do_remove_inventory, [remove_pick],
                             [inv_table, remove_pick, inv_status])
        clear_armed = gr.State(value=0.0)
        clear_inv_btn.click(do_clear_inventory, [clear_armed],
                            [inv_table, remove_pick, inv_status,
                             clear_inv_btn, clear_armed])
        staples_btn.click(do_save_staples, [staples_box], [staples_status])
        app.load(refresh_inventory, None, [inv_table, remove_pick])
        # other tabs change the kitchen too ("I Cooked This", another browser
        # tab): refresh the cards whenever the tab is opened
        inventory_tab.select(refresh_inventory, None, [inv_table, remove_pick])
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
    with gr.Tab(TABS[2], id="cook") as cook_tab:
        banner("cook", "Cook Now", "What Are You Craving Tonight?",
               "Pick a craving and a mood. Pantry builds it from what's in "
               "your kitchen, then checks every number.")
        with gr.Column(elem_classes=["pantry-card"]):
            section("🍽️ Your Cravings")
            with gr.Row():
                protein_in = gr.Dropdown(BASE_PROTEINS, value="Any",
                                         label="🥩 Base Protein",
                                         **LIVE_CHOICES)
                carb_in = gr.Dropdown(BASE_CARBS, value="Any",
                                      label="🍚 Base Carb", **LIVE_CHOICES)
                servings_in = gr.Slider(minimum=1, maximum=8, step=1, value=2,
                                        label="👥 Servings")
            with gr.Row():
                base_dd = gr.Dropdown(
                    label="🥔 Build It Around (Items From Your Kitchen)",
                    choices=[], multiselect=True, interactive=True,
                    **LIVE_CHOICES)
                request_box = gr.Textbox(
                    label="💭 Anything Else?",
                    placeholder="e.g. potato with some protein, something "
                                "taco-like, a quick breakfast")
                surprise_chk = gr.Checkbox(
                    value=False, label="🎲 Surprise Me")
            targets_md = gr.Markdown("", elem_classes=["pantry-intro"])
            section("🎚️ Your Mood")
            with gr.Row():
                heat_slider = gr.Slider(
                    minimum=0, maximum=5, step=1, value=1,
                    label="🌶️ Spiciness (0–5)",
                )
                flavor_in = gr.Slider(
                    minimum=0, maximum=4, step=1, value=3,
                    label="🍯 Sweet ↔ Savory 🧂",
                )
                minutes_in = gr.Slider(
                    minimum=10, maximum=120, step=5, value=45,
                    label="⏱️ Max Cooking Time (Minutes)",
                )
            with gr.Row():
                use_soon = gr.Checkbox(
                    value=False, label="♻️ Use What Spoils First", scale=2,
                )
                clear_recipe_btn = gr.Button("↺ Clear", variant="secondary",
                                             scale=1)
                generate_btn = gr.Button("✨ Make Me a Recipe",
                                         variant="primary", scale=2)
        status = gr.Markdown("")
        with gr.Row():
            with gr.Column(scale=3, elem_classes=["pantry-card"]):
                recipe_md = gr.Markdown("_Your recipe will appear here._")
            with gr.Column(scale=2, elem_classes=["pantry-card"]):
                report_md = gr.Markdown("_The verification report will "
                                        "appear here._")
        with gr.Row():
            cooked_btn = gr.Button(
                "🍳 I Cooked This — Take It Out of My Kitchen", size="sm")
        cooked_md = gr.Markdown("")

        with gr.Accordion("🔄 Change an Ingredient", open=False):
            intro("Swap an ingredient for something you have, or remove it. "
                  "The recipe is rewritten and checked again.")
            with gr.Row():
                sub_ingredient = gr.Dropdown(
                    label="Recipe Ingredient", choices=[], interactive=True,
                    **LIVE_CHOICES)
                sub_replacement = gr.Dropdown(
                    label="Replace With (From Your Kitchen)", choices=[],
                    interactive=True, **LIVE_CHOICES)
            with gr.Row():
                swap_btn = gr.Button("🔄 Swap", size="sm")
                remove_btn = gr.Button("➖ Remove", size="sm")
                suggest_btn = gr.Button("💡 Suggest Swaps From My Kitchen",
                                        size="sm")
            sub_status = gr.Markdown("")
            subs_md = gr.Markdown("")

        with gr.Accordion("💸 Make It Cheaper", open=False):
            intro("Cheaper ingredient swaps, each re-checked for price and "
                  "nutrition.")
            swaps_btn = gr.Button("💸 Find Cheaper Swaps", size="sm")
            swaps_md = gr.Markdown("")

        recipe_state = gr.State(value=None)
        # True once this recipe was deducted, so a double click can't
        # subtract the ingredients twice
        cooked_state = gr.State(value=False)

        def recipe_choices(recipe):
            if not recipe:
                return []
            return [str(i["name"]) for i in recipe.get("ingredients", [])]

        def inventory_choices():
            return [i["name"] for i in app_state.db.list_items()]

        def dropdown_update(choices):
            return gr.update(choices=choices, value=None)

        def targets_summary():
            from pantry.diet import describe, is_active
            diet = app_state.db.get_diet()
            diet_txt = (f"\n\n🥗 Diet: **{describe(diet)}** — every recipe is "
                        "checked against it." if is_active(diet) else "")
            return _macro_summary() + diet_txt

        def _macro_summary():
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
            from pantry.targets import MacroTargets, consistency_problem
            problem = consistency_problem(MacroTargets(
                mode="per_meal",
                values={k: v for k, v in targets.items() if k in labels},
                tolerance_pct=targets.get("tolerance_pct", 10)))
            warn = (f"\n\n⚠️ **These targets can't all be met:** {problem} "
                    "Every recipe will come back UNVERIFIED until you fix "
                    "them on the **Targets & Budget** tab." if problem else "")
            return (f"🎯 Macro targets per serving: {', '.join(parts)} "
                    f"(±{targets.get('tolerance_pct', 10):g}%) — change on "
                    "the **Targets & Budget** tab." + warn)

        def refresh_prefs(selected):
            names = inventory_choices()
            keep = [s for s in (selected or []) if s in names]
            return gr.update(choices=names, value=keep), targets_summary()

        def do_generate(heat, soon, protein="Any", carb="Any", flavor=3,
                        minutes=None, servings=None, bases=None, request="",
                        surprise=False):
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
                    preferences={"protein": protein, "carb": carb,
                                 "flavor": flavor, "max_minutes": minutes,
                                 "servings": servings},
                    must_include=list(bases or []),
                    request=request or "", surprise=bool(surprise),
                    diet=app_state.db.get_diet())
                report = reports[-1]
                msg = ("✅ Recipe generated." if report.passed else
                       f"⚠️ Recipe generated but **UNVERIFIED** after "
                       f"{len(reports)} attempt(s) — errors shown below.")
                missing = unmet_cravings(recipe, {"protein": protein,
                                                  "carb": carb})
                if missing:
                    msg += (" 🔎 No " + " or ".join(m.lower() for m in missing)
                            + " in your kitchen, so Pantry used the closest "
                            "thing you have.")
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
                    budget=app_state.db.get_budget(),
                    diet=app_state.db.get_diet())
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

        def do_cooked(current, already, selected):
            from pantry.consume import cook_recipe
            if not current:
                return "Make a recipe first.", already, gr.update()
            if already:
                return ("Already taken out of your kitchen — make a new "
                        "recipe to cook again."), True, gr.update()
            try:
                plan = cook_recipe(app_state.db, current)
            except Exception as exc:
                return friendly_error("update your inventory", exc), False, \
                    gr.update()
            if not plan["lines"]:
                msg = ("Nothing to take out — this recipe only used "
                       "staples.")
            else:
                msg = "\n".join(["**Updated your kitchen:**", "",
                                 *plan["lines"]])
            names = inventory_choices()
            keep = [x for x in (selected or []) if x in names]
            return msg, True, gr.update(choices=names, value=keep)

        cooked_btn.click(do_cooked, [recipe_state, cooked_state, base_dd],
                         [cooked_md, cooked_state, base_dd])
        # a new or revised recipe hasn't been cooked yet
        for btn in (generate_btn, swap_btn, remove_btn,
                    clear_recipe_btn):
            btn.click(lambda: ("", False), None, [cooked_md, cooked_state])

        generate_btn.click(do_generate,
                           [heat_slider, use_soon, protein_in, carb_in,
                            flavor_in, minutes_in, servings_in,
                            base_dd, request_box, surprise_chk],
                           [status, recipe_md, report_md, sub_ingredient,
                            sub_replacement, recipe_state])

        def do_clear_recipe():
            """Start over: drop the recipe and everything derived from it."""
            return ("", "_Your recipe will appear here._",
                    "_The verification report will appear here._",
                    dropdown_update([]), dropdown_update([]), None,
                    "", "", "")

        clear_recipe_btn.click(do_clear_recipe, None,
                               [status, recipe_md, report_md, sub_ingredient,
                                sub_replacement, recipe_state, sub_status,
                                subs_md, swaps_md])
        # inventory and targets change on other tabs: refresh on entry
        cook_tab.select(refresh_prefs, [base_dd], [base_dd, targets_md])
        app.load(refresh_prefs, [base_dd], [base_dd, targets_md])

        def refresh_cravings(protein, carb):
            """Only offer cravings the kitchen has (Cook Now is inventory-only)."""
            names = [i["name"] for i in app_state.db.list_items()]
            out = []
            for options, current in ((BASE_PROTEINS, protein), (BASE_CARBS, carb)):
                choices = craving_choices(names, options, allow_to_buy=False)
                values = [v for _, v in choices]
                out.append(gr.update(choices=choices,
                                     value=current if current in values else "Any"))
            return tuple(out)

        cook_tab.select(refresh_cravings, [protein_in, carb_in],
                        [protein_in, carb_in])
        app.load(refresh_cravings, [protein_in, carb_in], [protein_in, carb_in])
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

    with gr.Tab(TABS[3], id="reverse"):
        banner("reverse", "Reverse Engineer", "Recreate a Restaurant Dish",
               "Loved a dish? Upload a photo and get a home version, plus "
               "what you already have and what to buy.")
        with gr.Row():
            with gr.Column(scale=2):
                upload = gr.File(label="Dish Photo (JPG or PNG)",
                                 file_count="single", file_types=["image"])
                rev_btn = gr.Button("🍽️ Make It at Home", variant="primary")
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
            except ScanError as exc:  # unreadable photo: not a service problem
                return f"⚠️ {exc}", "", "_No recipe yet._", ""
            except Exception as exc:
                return (friendly_error("reverse engineer the photo", exc), "",
                        "_No recipe yet._", "")

        rev_btn.click(do_reverse, [upload],
                      [status, dish_md, recipe_md, comparison_md])


# -- Targets & Budget tab -----------------------------------------------------

def goal_check_text(kcal, protein, carbs, fat, tolerance, mode="Per Meal") -> str:
    """Live line under the goal boxes: ✅ realistic, or ⚠️ with the reasons
    recipes would come back UNVERIFIED. ``mode`` is the Target Mode radio
    value ("Off", "Per Meal", "Daily")."""
    from pantry.targets import _num, goal_warnings
    if not any(_num(v) for v in (kcal, protein, carbs, fat)):
        return ""
    if str(mode or "").lower() in ("off", "none", "disabled"):
        return ("ℹ️ **Goal check:** Target Mode is Off, so recipes aren't "
                "held to these numbers. Pick Per Meal or Daily to use them.")
    warnings = goal_warnings(kcal, protein, carbs, fat, tolerance,
                             mode="daily" if str(mode).lower() == "daily"
                             else "per_meal")
    if not warnings:
        return "✅ **Goal check:** these goals are realistic for most recipes."
    return ("⚠️ **Goal check:** recipes will likely come back UNVERIFIED.\n\n"
            + "\n".join(f"- {w}" for w in warnings)
            + "\n\n**⚖️ Balance for Me** keeps your calories and protein "
              "and fixes the rest.")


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
        modes = {"none": "Off", "per_meal": "Per Meal", "daily": "Daily"}
        return (modes.get(stored.mode, "Off"),
                *(stored.values.get(k, 0) for k in
                  ("energy_kcal", "protein_g", "carbs_g", "fat_g")),
                stored.tolerance_pct)

    initial_targets = refresh_target_controls()
    with gr.Tab(TABS[5], id="targets"):
        banner("targets", "Targets & Budget", "Your Goals & Budget",
               "Optional. Set these and every recipe is held to them.")
        with gr.Column(elem_classes=["pantry-card"]):
            section("🎯 Nutrition Goals")
            intro("Recipes that miss these (per serving, within the "
                  "tolerance) are marked UNVERIFIED. Daily goals are split "
                  "across 3 meals. Carbs fill in automatically so the "
                  "numbers always add up to your calories.")
            mode = gr.Radio(["Off", "Per Meal", "Daily"],
                            value=initial_targets[0], label="Target Mode")
            with gr.Row():
                kcal_in = gr.Number(value=initial_targets[1], minimum=0, label="Calories")
                protein_in = gr.Number(value=initial_targets[2], minimum=0, label="Protein (g)")
                carbs_in = gr.Number(value=initial_targets[3], minimum=0, label="Carbs (g)")
                fat_in = gr.Number(value=initial_targets[4], minimum=0, label="Fat (g)")
            tolerance_in = gr.Slider(minimum=1, maximum=30, value=initial_targets[5], step=1,
                                     label="Tolerance (%)")
            goal_check = gr.Markdown(goal_check_text(*initial_targets[1:],
                                                     initial_targets[0]),
                                     elem_classes=["pantry-goal-check"])
            with gr.Row():
                balance_btn = gr.Button("⚖️ Balance for Me", size="sm")
                save_targets_btn = gr.Button("Save Goals", variant="primary",
                                             size="sm")
            targets_status = gr.Markdown("")

        with gr.Column(elem_classes=["pantry-card"]):
            from pantry.diet import RULE_CHOICES
            section("🥗 Diet & Allergies")
            intro("Hard rules: a recipe that breaks one is regenerated, and "
                  "never shown as verified. The app only sees ingredient "
                  "names — always check labels for serious allergies.")
            initial_diet = app_state.db.get_diet()
            diet_rules_in = gr.CheckboxGroup(
                RULE_CHOICES, value=initial_diet["rules"], label="Diet Rules")
            diet_avoid_in = gr.Textbox(
                value=", ".join(initial_diet["avoid"]),
                label="🚫 Never Use (Allergies or Dislikes, Comma Separated)",
                placeholder="e.g. peanuts, shellfish, cilantro")
            save_diet_btn = gr.Button("💾 Save Diet", variant="primary",
                                      size="sm")
            diet_status = gr.Markdown("")

        with gr.Row():
            with gr.Column(elem_classes=["pantry-card"]):
                section("💰 Budget")
                intro("Most a recipe should cost (0 = no limit).")
                budget_in = gr.Number(value=load_budget(), minimum=0,
                                      label="Budget per Recipe ($)")
                save_budget_btn = gr.Button("Save Budget", size="sm")
                budget_status = gr.Markdown("")
            with gr.Column(elem_classes=["pantry-card"]):
                section("🏪 Store for Prices")
                intro("Kroger store nearest this ZIP. Empty = the one in .env.")
                zip_box = gr.Textbox(
                    value=app_state.db.get_kroger_zip() or "",
                    label="Store ZIP Code", placeholder="e.g. 80202",
                )
                save_zip_btn = gr.Button("Save Store ZIP", size="sm")
                zip_status = gr.Markdown("")

        def do_save_zip(zip_code):
            import re
            zip_code = (zip_code or "").strip()
            if zip_code and not re.fullmatch(r"\d{5}", zip_code):
                # "abcde" used to be saved, then every price lookup failed
                # with a raw API error
                return (f"⚠️ \"{zip_code}\" isn't a 5-digit US ZIP code, so it "
                        "wasn't saved.")
            app_state.db.set_kroger_zip(zip_code)
            env_zip = getattr(app_state, "env_zip", None)
            if app_state.clients is not None:
                # cleared box -> back to the .env ZIP (it used to become None,
                # so prices stopped working until a restart)
                app_state.clients.kroger.zip_code = zip_code or env_zip
            if not zip_code:
                return (f"Store ZIP cleared — using {env_zip} from .env." if env_zip
                        else "Store ZIP cleared. Prices need a ZIP: enter one "
                             "here or set KROGER_ZIP_CODE in .env.")
            if app_state.clients is None:
                return f"ZIP {zip_code} saved; price checks are unavailable (no credentials/services)."
            try:
                loc = app_state.clients.kroger.nearest_location()
                return (f"✅ ZIP {zip_code} → prices from "
                        f"{loc['name']}, {loc['city']}, {loc['state']}.")
            except Exception as exc:
                return f"⚠️ ZIP saved, but store lookup failed: {exc}"

        def do_save_targets(mode_val, kcal, protein, carbs, fat, tolerance):
            from pantry.targets import _num
            mode_map = {"Off": "none", "Per Meal": "per_meal", "Daily": "daily",
                        # older lowercase values
                        "disabled": "none", "per meal": "per_meal"}
            targets = MacroTargets(
                mode=mode_map.get(mode_val or "Off", "none"),
                # _num: negative, blank, NaN and infinity count as "not set"
                values={"energy_kcal": _num(kcal), "protein_g": _num(protein),
                        "carbs_g": _num(carbs), "fat_g": _num(fat)},
                tolerance_pct=min(_num(tolerance) or 10.0, 100.0),
            )
            app_state.db.set_targets(targets.to_dict())
            if targets.mode == "none":
                return "Targets disabled."
            if not any(targets.values.values()):
                return ("⚠️ Enter at least one target value above 0 — no "
                        "targets are applied yet.")
            parts = [f"{k}={v:g}"
                     for k, v in targets.values.items() if v]
            from pantry.targets import consistency_problem
            problem = consistency_problem(targets)
            if problem:
                return (f"⚠️ Saved, but these targets can't all be met: "
                        f"{problem} Every recipe would come back UNVERIFIED. "
                        f"Lower the calories or raise protein, carbs or fat "
                        f"(protein and carbs are 4 kcal per gram, fat is 9).")
            from pantry.targets import goal_warnings
            if goal_warnings(kcal, protein, carbs, fat, tolerance,
                             mode=targets.mode):
                return ("⚠️ Saved, but most recipes will likely come back "
                        "UNVERIFIED with these goals. The goal check above "
                        "says why; **⚖️ Balance for Me** fixes the macros.")
            return (f"✅ Saved ({targets.mode}, {targets.tolerance_pct:g}% "
                    f"tolerance): {', '.join(parts)}.")

        def do_save_budget(amount):
            app_state.db.set_budget(float(amount or 0))
            b = app_state.db.get_budget()
            return (f"✅ Budget ${b['max_cost']:.2f} per recipe saved."
                    if b else "Budget cleared.")

        def do_save_diet(rules, avoid_text):
            from pantry.diet import describe, is_active, parse_avoid
            app_state.db.set_diet({"rules": list(rules or []),
                                   "avoid": parse_avoid(avoid_text)})
            diet = app_state.db.get_diet()
            if not is_active(diet):
                return "Diet rules cleared."
            return f"✅ Saved: {describe(diet)}."

        def load_diet():
            diet = app_state.db.get_diet()
            return diet["rules"], ", ".join(diet["avoid"])

        save_diet_btn.click(do_save_diet, [diet_rules_in, diet_avoid_in],
                            [diet_status])
        app.load(load_diet, None, [diet_rules_in, diet_avoid_in])
        save_zip_btn.click(do_save_zip, [zip_box], [zip_status])
        from pantry.targets import balance_carbs, suggest_balanced
        goal_fields = [kcal_in, protein_in, carbs_in, fat_in, tolerance_in,
                       mode]

        def fill_carbs(kcal, protein, carbs, fat, tolerance, mode_val):
            """Calories, protein or fat changed: carbs take up the rest."""
            new_carbs = balance_carbs(kcal, protein, fat)
            if new_carbs is None:
                new_carbs = carbs
            return new_carbs, goal_check_text(kcal, protein, new_carbs, fat,
                                              tolerance, mode_val)

        def fill_calories(kcal, protein, carbs, fat, tolerance, mode_val):
            """Carbs changed by hand: calories follow."""
            from pantry.targets import _num
            new_kcal = round(sum(_num(v) * f for v, f in
                                 ((protein, 4), (carbs, 4), (fat, 9))))
            new_kcal = new_kcal or kcal
            return new_kcal, goal_check_text(new_kcal, protein, carbs, fat,
                                             tolerance, mode_val)

        def do_balance(kcal, protein, carbs, fat, tolerance, mode_val):
            from pantry.targets import _num
            v = suggest_balanced(kcal, protein, carbs, fat)
            tolerance = min(max(_num(tolerance), 20), 30)
            return (v["energy_kcal"], v["protein_g"], v["carbs_g"],
                    v["fat_g"], tolerance,
                    goal_check_text(v["energy_kcal"], v["protein_g"],
                                    v["carbs_g"], v["fat_g"], tolerance,
                                    mode_val))

        # .input fires only on the user's own edits, so these don't loop.
        for box in (kcal_in, protein_in, fat_in):
            box.input(fill_carbs, goal_fields, [carbs_in, goal_check])
        carbs_in.input(fill_calories, goal_fields, [kcal_in, goal_check])
        tolerance_in.input(lambda *v: goal_check_text(*v), goal_fields,
                           [goal_check])
        mode.input(lambda *v: goal_check_text(*v), goal_fields, [goal_check])
        balance_btn.click(do_balance, goal_fields,
                          [kcal_in, protein_in, carbs_in, fat_in,
                           tolerance_in, goal_check])
        save_targets_btn.click(do_save_targets,
                               [mode, kcal_in, protein_in, carbs_in, fat_in,
                                tolerance_in], [targets_status])
        save_budget_btn.click(do_save_budget, [budget_in], [budget_status])
        app.load(refresh_target_controls, None,
                 [mode, kcal_in, protein_in, carbs_in, fat_in, tolerance_in]
                 ).then(lambda *v: goal_check_text(*v), goal_fields,
                        [goal_check])
        # ZIP and budget were only read when the server started; a new tab
        # showed stale values that "Save" would write back.
        app.load(lambda: (app_state.db.get_kroger_zip() or "", load_budget()),
                 None, [zip_box, budget_in])


# -- Meal Plan & Groceries tab ------------------------------------------------

def _plan_tab(app, app_state):
    from pantry.cook import generate_recipe
    from pantry.grocery import build_shopping_list

    with gr.Tab(TABS[4], id="plan") as plan_tab:
        banner("plan", "Meal Plan & Shopping List", "Plan Your Week",
               "One meal a day for up to a week, then a single shopping list "
               "without the things you already have, grouped by aisle.")
        with gr.Column(elem_classes=["pantry-card"]):
            with gr.Row():
                days = gr.Slider(minimum=1, maximum=7, step=1, value=3,
                                 label="📅 Days of Meals")
                plan_servings = gr.Slider(minimum=1, maximum=8, step=1,
                                          value=2,
                                          label="👥 Servings per Meal")
                plan_minutes = gr.Slider(minimum=10, maximum=120, step=5,
                                         value=45,
                                         label="⏱️ Max Cooking Time (Minutes)")
            with gr.Row():
                plan_heat = gr.Slider(minimum=0, maximum=5, step=1, value=1,
                                      label="🌶️ Spiciness (0–5)")
                plan_flavor = gr.Slider(
                    minimum=0, maximum=4, step=1, value=3,
                    label="🍯 Sweet ↔ Savory 🧂")
            with gr.Row():
                plan_protein = gr.Dropdown(BASE_PROTEINS, value="Any",
                                           label="🥩 Base Protein",
                                           **LIVE_CHOICES)
                plan_carb = gr.Dropdown(BASE_CARBS, value="Any",
                                        label="🍚 Base Carb", **LIVE_CHOICES)
                plan_feature = gr.Dropdown(
                    label="🥔 Work These In Somewhere", choices=[],
                    multiselect=True, interactive=True, **LIVE_CHOICES)
            plan_request = gr.Textbox(
                label="💭 Anything Else?",
                placeholder="e.g. quick weeknight dinners, one pasta night")
            with gr.Row():
                plan_soon = gr.Checkbox(value=False,
                                        label="♻️ Use What Spoils First")
                plan_buy = gr.Checkbox(
                    value=True,
                    label="🛒 Allow a Few New Ingredients to Buy")
        plan_btn = gr.Button("🗓️ Plan My Meals", variant="primary")
        plan_status = gr.Markdown("")
        with gr.Row():
            with gr.Column(elem_classes=["pantry-card"]):
                plan_md = gr.Markdown("_Your meal plan will appear here._")
            with gr.Column(elem_classes=["pantry-card"]):
                list_btn = gr.Button("🛒 Build Shopping List",
                                     variant="secondary")
                list_md = gr.Markdown("")
        plan_state = gr.State(value=[])  # list of {recipe, report}

        def plan_request_text(feature, request):
            parts = []
            if request and request.strip():
                parts.append(request.strip())
            if feature:
                parts.append("work these in somewhere across the plan (not "
                             "necessarily today): " + ", ".join(feature))
            return "; ".join(parts)

        def refresh_feature(selected):
            names = [i["name"] for i in app_state.db.list_items()]
            keep = [x for x in (selected or []) if x in names]
            return gr.update(choices=names, value=keep)

        def do_plan(days_n, heat, soon, allow_buy=True, servings=None,
                    minutes=None, flavor=3, protein="Any", carb="Any",
                    feature=None, request=""):
            if app_state.clients is None:
                return "⚠️ " + VISION_UNAVAILABLE, "_No plan yet._", []
            if not app_state.db.list_items():
                return ("⚠️ Your inventory is empty — add items in the "
                        "Inventory tab first.", "_No plan yet._", [])
            entries = []
            failure = None
            def _title(r):
                return " ".join(str(r.get("title", "")).lower().split())

            for i in range(int(days_n)):
                try:
                    # Different meal each day. The model can ignore "make
                    # something different" (live: the same skillet twice),
                    # so a repeated title is regenerated, up to 2 more times,
                    # with the earlier dishes' ingredients named.
                    for _ in range(3):
                        avoid = []
                        for e in entries:
                            made = ", ".join(
                                str(x.get("name", "")) for x in
                                e["recipe"].get("ingredients", [])[:4])
                            avoid.append(e["recipe"].get("title", "")
                                         + (f" (made with {made})" if made else ""))
                        recipe, reports = generate_recipe(
                            app_state.clients, app_state.db,
                            heat=int(heat or 0), use_soon=bool(soon),
                            macro_targets=app_state.db.get_targets() or None,
                            budget=app_state.db.get_budget(),
                            avoid_titles=avoid,
                            allow_to_buy=bool(allow_buy),
                            preferences={"protein": protein, "carb": carb,
                                         "flavor": flavor,
                                         "max_minutes": minutes,
                                         "servings": servings},
                            request=plan_request_text(feature, request),
                            diet=app_state.db.get_diet(),
                        )
                        if _title(recipe) not in {_title(e["recipe"])
                                                  for e in entries}:
                            break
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
                per = rep.servings or r.get("servings")
                cost = (f" — ${rep.cost_total:.2f}"
                        + (f" (${rep.cost_total / per:.2f}/serving)"
                           if per and per > 1 else "")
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
            n_buy, n_check = len(result["to_buy"]), len(result["check"])
            header = (
                f"**🛒 Shopping List** — {n_buy} to buy"
                + (f", {n_check} to check at home" if n_check else "")
                + f" ({len(result['needs']) - len(result['kept'])} of "
                f"{len(result['needs'])} ingredients already covered)."
            )
            return header + "\n" + "\n".join(result["list"])

        plan_event = plan_btn.click(do_plan,
                                    [days, plan_heat, plan_soon, plan_buy,
                                     plan_servings, plan_minutes, plan_flavor,
                                     plan_protein, plan_carb, plan_feature,
                                     plan_request],
                                    [plan_status, plan_md, plan_state])
        plan_tab.select(refresh_feature, [plan_feature], [plan_feature])

        def refresh_plan_cravings(protein, carb):
            """Meal plans may buy: ✅ what you have, 🛒 what you'd buy."""
            names = [i["name"] for i in app_state.db.list_items()]
            return tuple(
                gr.update(choices=craving_choices(names, options,
                                                  allow_to_buy=True),
                          value=current or "Any")
                for options, current in ((BASE_PROTEINS, protein),
                                         (BASE_CARBS, carb)))

        plan_tab.select(refresh_plan_cravings, [plan_protein, plan_carb],
                        [plan_protein, plan_carb])
        app.load(refresh_plan_cravings, [plan_protein, plan_carb],
                 [plan_protein, plan_carb])
        app.load(refresh_feature, [plan_feature], [plan_feature])
        list_btn.click(do_list, [plan_state], [list_md])
        # an old shopping list (or "Generate a meal plan first.") must not
        # stay under a newly generated plan
        plan_btn.click(lambda: "", None, [list_md])
        return plan_event


# -- Saved tab ----------------------------------------------------------------

def _saved_tab(app, app_state):
    with gr.Tab(TABS[6], id="saved") as saved_tab:
        banner("saved", "Saved", "Your Saved Plans",
               "Every meal plan you make is kept here, even after a restart.")
        with gr.Row(equal_height=True):
            with gr.Column(scale=2, min_width=280):
                gr.HTML(cookbook_html())
            with gr.Column(scale=3, min_width=320,
                           elem_classes=["pantry-card"]):
                section("📖 Your Cookbook")
                intro("Every plan you've made, with its recipes and the "
                      "verification snapshot from when it was saved.")
                plans_drop = gr.Dropdown(label="Saved Plans",
                                         choices=_plan_choices(app_state.db),
                                         **LIVE_CHOICES)
                with gr.Row():
                    view_btn = gr.Button("👀 View Plan", variant="primary",
                                         size="sm")
                    delete_btn = gr.Button("🗑️ Delete Plan", variant="stop",
                                           size="sm")
        saved_md = gr.Markdown("_No plan selected._")
        saved_status = gr.Markdown("")

        def do_view(name):
            if not name:
                return "_Pick a plan first._"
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
            if not name:
                return gr.update(), "Pick a plan first."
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
    with gr.Tab(TABS[7], id="settings"):
        banner("settings", "Help", "How Pantry Works",
               "Where every recipe, number and price comes from, which "
               "services are connected, and a quick guide to every tab.")
        section("📖 How Pantry Works")
        gr.HTML(HOW_IT_WORKS_HTML)
        section("⚙️ Service Status")
        intro("Keys are read from `.env` only and are never shown here, just "
              "whether each service is set up.")
        status_md = gr.Markdown("")
        refresh_btn = gr.Button("↻ Refresh Status", size="sm")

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
    # remember the .env ZIP so clearing the box in the app can fall back to it
    app_state.env_zip = getattr(getattr(clients, "kroger", None), "zip_code", None)
    # honor a store ZIP saved in the app (overrides the .env default at runtime)
    saved_zip = db.get_kroger_zip()
    if clients is not None and saved_zip:
        clients.kroger.zip_code = saved_zip
    with gr.Blocks(title=title) as app:
        gr.HTML(BRAND_HTML)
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
                    "See ⚙️ Help.",
                    elem_classes=["pantry-banner"])
        with gr.Tabs(selected="home") as tabs:
            home_buttons = _home_tab(app, app_state)
            _inventory_tab(app, app_state)
            _cook_tab(app, app_state)
            _reverse_tab(app, app_state)
            plan_event = _plan_tab(app, app_state)
            _targets_tab(app, app_state)
            refresh_plans, plans_drop = _saved_tab(app, app_state)
            _settings_tab(app, app_state)
        plan_event.then(refresh_plans, None, [plans_drop])
        for button, target in home_buttons:
            # Gradio 6.32 rejects a click that has BOTH a Python fn and js=
            # ("Parameter `interrupted` is not a valid keyword argument"), so
            # the tab switch and the scroll-to-top are two chained steps.
            button.click(_select_tab(target), None, [tabs]).then(
                None, None, None,
                js="() => window.scrollTo({top: 0, behavior: 'smooth'})")
    app._pantry_state = app_state  # pragma: no cover (convenience handle)
    return app
