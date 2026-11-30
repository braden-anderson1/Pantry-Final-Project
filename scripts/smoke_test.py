#!/usr/bin/env python3
"""LIVE SMOKE TEST — real class endpoints, USDA, and Kroger.

This script is NOT part of the pytest suite (which is fully mocked). It hits
the live services using the real keys in .env and class-endpoints.txt.
It prints NO keys or secrets: everything goes through the clients' redacted
error paths.

Usage:
    .venv/bin/python scripts/smoke_test.py [kroger_zip_code]

Services whose keys are missing are skipped with a notice, not failed.
Exit 0 = every enabled service passed; 1 = at least one failure.
"""
from __future__ import annotations

import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pantry.clients import build_clients  # noqa: E402
from pantry.config import load_settings  # noqa: E402

# 1x1 red PNG — original sample image, tiny, for the vision check.
TINY_RED_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQ"
    "AAAABJRU5ErkJggg=="
)

COLOR_SCHEMA = {"type": "object", "properties": {"color": {"type": "string"}},
                "required": ["color"]}


def main() -> int:
    settings = load_settings()
    clients = build_clients(settings)
    zip_code = sys.argv[1] if len(sys.argv) > 1 else settings.kroger_zip_code or "80202"
    results: list[tuple[str, bool, str]] = []

    def check(name: str, fn):
        try:
            detail = fn()
            print(f"PASS  {name}: {detail}")
            results.append((name, True, detail))
        except Exception as exc:  # messages are pre-redacted by the clients
            print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
            results.append((name, False, str(exc)))

    check("qwen chat_json (thinking off, json_object)", lambda: _chat(clients))
    check("qwen vision_json (red 1x1 png)", lambda: _vision(clients))
    check("embeddings (scallions vs green onions)", lambda: _embeddings(clients))

    if settings.has_usda_key:
        check("usda search 'milk'", lambda: _usda_search(clients))
        check("usda nutrients 171265 (milk, whole)", lambda: _usda_nutrients(clients))
    else:
        print("SKIP  usda: USDA_API_KEY not set")

    if settings.has_kroger_credentials:
        check(f"kroger location zip {zip_code}", lambda: _kroger_location(clients, zip_code))
        clients.kroger.zip_code = zip_code
        check("kroger products 'milk'", lambda: _kroger_products(clients, zip_code))
        check("kroger best_price 'milk'", lambda: _kroger_price(clients, zip_code))
    else:
        print("SKIP  kroger: KROGER_CLIENT_ID/SECRET not set")

    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} live checks passed")
    if failed:
        print("FAILED:", ", ".join(failed))
        return 1
    return 0


def _chat(clients):
    out = clients.qwen.chat_json(
        [{"role": "user", "content": 'Reply with exactly {"ok": true} and nothing else.'}],
        schema={"type": "object", "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"]},
        temperature=0.0,
    )
    return json.dumps(out)[:60]


def _vision(clients):
    data_url = "data:image/png;base64," + TINY_RED_PNG
    out = clients.qwen.vision_json(
        [data_url], "What is the dominant color in this image?",
        schema=COLOR_SCHEMA, temperature=0.0,
    )
    return f"color={out.get('color')}"


def _embeddings(clients):
    vecs = clients.embeddings.embed(["scallions", "green onions"])
    return f"{len(vecs)} vectors, dim {len(vecs[0])}"


def _usda_search(clients):
    foods = clients.usda.search_foods("milk", page_size=2)
    return ", ".join(f.get("description", "")[:30] for f in foods[:2])


def _usda_nutrients(clients):
    macros = clients.usda.food_nutrients(171265)
    return f"kcal={macros['energy_kcal']} P={macros['protein_g']} C={macros['carbs_g']} F={macros['fat_g']}"


def _kroger_location(clients, zip_code):
    clients.kroger.zip_code = zip_code
    loc = clients.kroger.nearest_location()
    return f"{loc['name']} {loc['city']}, {loc['state']} ({loc['id']})"


def _kroger_products(clients, zip_code):
    prods = clients.kroger.products("milk", limit=3)
    return f"{len(prods)} listings, first: {prods[0]['description'][:40] if prods else 'none'}"


def _kroger_price(clients, zip_code):
    best = clients.kroger.best_price("milk")
    return f"${best['price']} — {best['description'][:40]}"


if __name__ == "__main__":
    sys.exit(main())
