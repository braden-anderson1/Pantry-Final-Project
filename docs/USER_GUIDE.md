# Pantry — User Guide

A first-time walkthrough. Pantry turns photos of your fridge and pantry into
meal ideas, nutrition, and a shopping list — and it *checks* everything it
tells you against real data, so it never makes up ingredients, macros, or
prices.

**Starting the app** (you only need this if nobody started it for you):

```bash
.venv/bin/python run.py
```

Then open http://127.0.0.1:7860 in your browser. You should see the Pantry
home screen with seven tabs across the top.

![The Pantry app — Inventory tab](images/tab-inventory.png)

## 1. Add your food (Inventory tab)

Pantry opens on **🏠 Home**: a snapshot of your kitchen (and what to use
soon) plus buttons that jump to Inventory, Cook Now and Meal Plan.

1. Click **🧺 Inventory** (or **Go to Inventory →** on Home).
2. Upload one or more photos of your fridge, freezer, and pantry shelves
   (drag & drop works).
3. Click **📸 Scan Photos**. Pantry's vision model reads the photos and fills
   the table with the items it found — name, quantity, unit, days until it
   goes bad, and storage spot.
4. **Edit anything it got wrong** — click a cell and type. Use **➕ Add a Row** (under **✍️ Or Enter It Yourself**)
   to type items in by hand, **🗑️ Remove Selected Rows**, or **↺ Clear List**.
5. Click **✅ Save to My Kitchen**. Only confirmed items count from
   now on. Photos are never saved.

Under **🧂 Pantry Staples** (click to open) you can edit — the things you
always have (salt, water, cooking oil…). Staples count as available for every
recipe.

## 2. Cook with what you have (Cook Now tab)

![The Cook Now tab](images/tab-cook-now.png)

1. Under **🍽️ Your Cravings**, optionally pick a **🥩 Base Protein** and a
   **🍚 Base Carb** (or **No Carbs**) and the number of **👥 Servings**. If
   you crave something you don't have, Pantry uses the closest thing in
   your kitchen and tells you so.
   Under **🎚️ Your Mood**, set **🌶️ Spiciness**, **🍯 Sweet ↔ Savory 🧂**
   and **⏱️ Max Cooking Time**. Don't like the result? **↺ Clear** starts over.
2. Tick **♻️ Use What Spoils First** to make Pantry prioritize the
   items that spoil soonest.
3. Click **✨ Make Me a Recipe**. Pantry asks the model to write a recipe using
   *only your inventory plus staples*, with every ingredient in grams.

Next to the recipe is the **verification report** — this is the part that makes
Pantry different:

- ✅ **VERIFIED** means every check passed: every ingredient is really in
  your inventory (or staples), macros/serving were computed from **USDA**
  nutrition data (never estimated by the model), and the price total comes
  from **Kroger** at your store.
- ⛔ **UNVERIFIED** means something failed, and the report lists the exact
  problems (for example "ingredient 'truffle' is not in your inventory or
  staples" or "recipe costs $16.02, budget is $15.00"). Pantry retries
  automatically with those errors, and only shows the best attempt, clearly
  labeled. An unverified recipe is never presented as verified.

You can also:

- Open **🔄 Change an Ingredient** to **swap** a recipe ingredient for another item from your inventory (the
  recipe is revised and re-verified), **remove** an ingredient, or ask for
  **substitute suggestions**.
- Open **💸 Make It Cheaper** and click **💸 Find Cheaper Swaps** to see cheaper versions (each one is
  re-verified for macros and price before being offered).

## 3. Recreate a restaurant dish (Reverse Engineer tab)

1. Upload a photo of a restaurant dish.
2. Click **🍽️ Make It at Home**. Pantry identifies the dish, writes
   a home-cookable recipe (ingredients in grams), and compares it against
   your inventory: **what you already have** and a **to-buy list** for what's
   missing. Macros and prices are still verified.

## 4. Nutrition targets (Macros)

Every recipe shows calories, protein, carbs, and fat **per serving**,
computed from USDA data by ingredient weight — the model's own guesses are
never shown as facts.

To steer generation: open **Targets & Budget** → set daily or per-meal
targets with a tolerance (say, protein 30 g ± 10%). Recipes that can't meet
the targets come back UNVERIFIED with the exact numbers, instead of being
faked to fit.

## 5. A week of meals and one shopping list (🗓️ Meal Plan)

1. Choose how many days of meals (1–7).
2. **🗓️ Plan My Meals** — one verified recipe per day, saved to your
   plans.
3. **🛒 Build Shopping List** — Pantry merges duplicate ingredients (including
   aliases like "scallions" and "green onions"), adds up grams, subtracts
   what your inventory already covers, and groups the rest by store section
   (produce, dairy, meat, frozen, bakery, pantry). Nothing is silently
   dropped — every needed ingredient is either on the list or marked as
   covered.

## 6. Budget

- In **Targets & Budget** set a **budget per recipe** and your **store ZIP**
  (prices come from that Kroger).
- Over-budget recipes are flagged in verification.
- Use **💸 Find Cheaper Swaps** (under **💸 Make It Cheaper**) in Cook Now to find savings, each swap
  re-verified.

## 7. Saved plans

The **Saved** tab keeps your meal plans across restarts (SQLite). Pick a
plan to view it; delete when done.

## If something looks wrong

- **"USDA unavailable" / "Kroger unavailable"** on a report means that free
  API key isn't set (see README Setup). Pantry says so plainly and never
  invents the number.
- **"Could not reach the vision service"** means the class model service
  isn't reachable — the app keeps running; just try again.
- Full technical details: README.md, docs/BUILD_LOG.md, docs/TESTING.md.

*Note on screenshots: captured directly from the running app on 2026-11-30 (redesigned UI) —
no third-party images.*
