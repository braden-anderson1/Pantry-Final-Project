"""SQLite schema + inventory/staples persistence for Pantry.

Everything user-facing lives under data/ (git-ignored). Only confirmed items
are ever written to the items table — scan candidates stay in the UI editor
until the user confirms them. Thread-safe for Gradio.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from pantry.config import PROJECT_ROOT

DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "pantry.db"

# Always-available basics (user can edit the list in the UI).
DEFAULT_STAPLES = ["salt", "water", "cooking oil", "black pepper", "sugar"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    quantity     REAL,
    unit         TEXT,
    days_left    INTEGER,
    storage      TEXT,
    source       TEXT    NOT NULL DEFAULT 'manual',
    confirmed_at TEXT    NOT NULL DEFAULT (datetime('now')),
    added_at     TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS staples (
    name     TEXT PRIMARY KEY,
    added_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS plans (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL DEFAULT 'Meal plan',
    recipes_json TEXT NOT NULL,
    reports_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class PantryDB:
    def __init__(self, path=None):
        self._path = str(path or DEFAULT_DB_PATH)
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._con = sqlite3.connect(self._path, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        with self._lock:
            self._con.executescript(SCHEMA)
            # Additive migration: existing plans keep recipes and get no snapshot.
            columns = {r[1] for r in self._con.execute("PRAGMA table_info(plans)")}
            if "reports_json" not in columns:
                self._con.execute(
                    "ALTER TABLE plans ADD COLUMN reports_json TEXT NOT NULL DEFAULT '[]'")
            self._seed_staples_if_empty()
            self._con.commit()

    def _seed_staples_if_empty(self):
        if self._con.execute("SELECT COUNT(*) FROM staples").fetchone()[0] == 0:
            self._con.executemany(
                "INSERT OR IGNORE INTO staples (name) VALUES (?)",
                [(s,) for s in DEFAULT_STAPLES],
            )
            self._con.commit()

    # -- items ---------------------------------------------------------------

    def add_items(self, rows: list[dict]) -> int:
        """Insert confirmed inventory rows; returns count inserted."""
        cleaned = [{
            "name": str(r.get("name", "")).strip(),
            "quantity": r.get("quantity"),
            "unit": (str(r.get("unit") or "")).strip() or None,
            "days_left": r.get("days_left"),
            "storage": (str(r.get("storage") or "")).strip() or None,
            "source": r.get("source", "manual"),
        } for r in rows if str(r.get("name", "")).strip()]
        if not cleaned:
            return 0
        with self._lock:
            self._con.executemany(
                """INSERT INTO items (name, quantity, unit, days_left, storage, source)
                   VALUES (:name, :quantity, :unit, :days_left, :storage, :source)""",
                cleaned,
            )
            self._con.commit()
        return len(cleaned)

    def list_items(self) -> list[dict]:
        with self._lock:
            rows = self._con.execute(
                "SELECT * FROM items ORDER BY id"
            ).fetchall()
        return [dict(r) for r in rows]

    def update_item(self, item_id: int, **fields):
        allowed = {"name", "quantity", "unit", "days_left", "storage"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        with self._lock:
            self._con.execute(
                f"UPDATE items SET {set_clause} WHERE id = ?",
                (*updates.values(), item_id),
            )
            self._con.commit()

    def delete_item(self, item_id: int):
        with self._lock:
            self._con.execute("DELETE FROM items WHERE id = ?", (item_id,))
            self._con.commit()

    def clear_items(self):
        with self._lock:
            self._con.execute("DELETE FROM items")
            self._con.commit()

    # -- staples -------------------------------------------------------------

    def get_staples(self) -> list[str]:
        with self._lock:
            rows = self._con.execute(
                "SELECT name FROM staples ORDER BY name"
            ).fetchall()
        return [r["name"] for r in rows]

    def set_staples(self, names: list[str]):
        cleaned = sorted({n.strip().lower() for n in names if n.strip()})
        with self._lock:
            self._con.execute("DELETE FROM staples")
            self._con.executemany(
                "INSERT OR IGNORE INTO staples (name) VALUES (?)",
                [(n,) for n in cleaned],
            )
            self._con.commit()

    def add_staple(self, name: str):
        name = name.strip().lower()
        if not name:
            return
        with self._lock:
            self._con.execute(
                "INSERT OR IGNORE INTO staples (name) VALUES (?)", (name,)
            )
            self._con.commit()

    def remove_staple(self, name: str):
        with self._lock:
            self._con.execute(
                "DELETE FROM staples WHERE name = ?", (name.strip().lower(),)
            )
            self._con.commit()

    # -- settings (targets, budget, store ZIP) -------------------------------

    def set_setting(self, key: str, value: str):
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )
            self._con.commit()

    def get_setting(self, key: str) -> str | None:
        with self._lock:
            row = self._con.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
        return row["value"] if row else None

    def set_targets(self, targets: dict):
        """Persist macro targets as {mode, values, tolerance_pct}; {} clears."""
        self.set_setting("macro_targets", json.dumps(targets))

    def get_targets(self) -> dict:
        """Targets in verify_recipe format ({macro: value, tolerance_pct})
        or {} when unset/disabled. Daily targets are split evenly across
        MEALS_PER_DAY meals, so each recipe serving aims at one meal's share."""
        raw = self.get_setting("macro_targets")
        if not raw:
            return {}
        try:
            stored = json.loads(raw)
        except ValueError:
            return {}
        if stored.get("mode") in (None, "none"):
            return {}
        values = {k: float(v) for k, v in stored.get("values", {}).items() if v}
        if stored.get("mode") == "daily":
            from pantry.targets import MEALS_PER_DAY
            values = {k: round(v / MEALS_PER_DAY, 1) for k, v in values.items()}
        if not values:
            return {}
        values["tolerance_pct"] = float(stored.get("tolerance_pct", 10.0))
        return values

    def set_budget(self, amount: float | None):
        if amount is None or float(amount) <= 0:
            self.set_setting("budget", "")
        else:
            self.set_setting("budget", str(float(amount)))

    def get_budget(self) -> dict | None:
        raw = self.get_setting("budget")
        if not raw:
            return None
        try:
            amount = float(raw)
        except ValueError:
            return None
        return {"max_cost": amount} if amount > 0 else None

    def set_diet(self, diet: dict | None):
        """Persist diet rules + never-use list ({rules, avoid})."""
        from pantry.diet import clean_diet
        self.set_setting("diet", json.dumps(clean_diet(diet)))

    def get_diet(self) -> dict:
        from pantry.diet import clean_diet
        raw = self.get_setting("diet")
        try:
            return clean_diet(json.loads(raw) if raw else None)
        except ValueError:
            return clean_diet(None)

    def set_kroger_zip(self, zip_code: str):
        self.set_setting("kroger_zip", (zip_code or "").strip())

    def get_kroger_zip(self) -> str | None:
        raw = self.get_setting("kroger_zip")
        return raw.strip() if raw else None

    # -- saved meal plans ----------------------------------------------------

    def save_plan(self, recipes: list[dict], name: str = "Meal plan",
                  *, reports: list[dict] | None = None) -> int:
        with self._lock:
            cur = self._con.execute(
                "INSERT INTO plans (name, recipes_json, reports_json) VALUES (?, ?, ?)",
                (name, json.dumps(recipes), json.dumps(reports or [])),
            )
            self._con.commit()
        return cur.lastrowid

    def list_plans(self) -> list[dict]:
        with self._lock:
            rows = self._con.execute(
                "SELECT id, name, recipes_json, reports_json, "
                "datetime(created_at, 'localtime') AS created_at FROM plans "
                "ORDER BY id DESC"
            ).fetchall()
        return [{"id": r["id"], "name": r["name"],
                 "created_at": r["created_at"],
                 "recipes": json.loads(r["recipes_json"]),
                 "reports": json.loads(r["reports_json"])} for r in rows]

    def get_plan(self, plan_id: int) -> dict | None:
        with self._lock:
            row = self._con.execute(
                "SELECT id, name, recipes_json, reports_json, "
                "datetime(created_at, 'localtime') AS created_at FROM plans "
                "WHERE id = ?", (plan_id,)
            ).fetchone()
        if row is None:
            return None
        return {"id": row["id"], "name": row["name"],
                "created_at": row["created_at"],
                "recipes": json.loads(row["recipes_json"]),
                "reports": json.loads(row["reports_json"])}

    def delete_plan(self, plan_id: int):
        with self._lock:
            self._con.execute("DELETE FROM plans WHERE id = ?", (plan_id,))
            self._con.commit()
