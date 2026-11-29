"""Inventory/staples persistence tests (pure SQLite, no network)."""
from pantry.db import DEFAULT_STAPLES, PantryDB


class TestItems:
    def test_add_and_list(self, db):
        n = db.add_items([
            {"name": "  Whole Milk ", "quantity": 2, "unit": "liter",
             "days_left": 5, "storage": "fridge", "source": "scan"},
            {"name": "onions", "quantity": None, "unit": None,
             "days_left": None, "storage": None, "source": "manual"},
        ])
        assert n == 2
        items = db.list_items()
        assert len(items) == 2
        milk = next(i for i in items if i["name"] == "Whole Milk")
        assert milk["quantity"] == 2.0
        assert milk["unit"] == "liter"
        assert milk["days_left"] == 5
        assert milk["storage"] == "fridge"
        assert milk["source"] == "scan"
        assert milk["id"] is not None

    def test_persists_across_reopen(self, tmp_path):
        PantryDB(tmp_path / "pantry.db").add_items(
            [{"name": "eggs", "quantity": 6, "unit": "each", "days_left": 12,
              "storage": "fridge", "source": "scan"}])
        reopened = PantryDB(tmp_path / "pantry.db")
        assert [i["name"] for i in reopened.list_items()] == ["eggs"]

    def test_update_item(self, db):
        db.add_items([{"name": "eggs", "quantity": 6, "unit": "each",
                       "days_left": 12, "storage": "fridge", "source": "scan"}])
        item_id = db.list_items()[0]["id"]
        db.update_item(item_id, quantity=4, days_left=6)
        updated = db.list_items()[0]
        assert updated["quantity"] == 4.0
        assert updated["days_left"] == 6
        assert updated["name"] == "eggs"  # untouched fields preserved

    def test_delete_item(self, db):
        db.add_items([{"name": "a", "source": "manual"},
                      {"name": "b", "source": "manual"}])
        before = db.list_items()
        db.delete_item(before[0]["id"])
        assert [i["name"] for i in db.list_items()] == ["b"]

    def test_clear_items(self, db):
        db.add_items([{"name": "a", "source": "manual"}])
        db.clear_items()
        assert db.list_items() == []


class TestStaples:
    def test_seeded_with_defaults(self, db):
        assert set(db.get_staples()) == set(DEFAULT_STAPLES)

    def test_set_staples_normalizes(self, db):
        db.set_staples([" Salt ", "salt", "Oil", "", "  ", "olive oil"])
        assert db.get_staples() == ["oil", "olive oil", "salt"]  # sorted, deduped

    def test_add_and_remove(self, db):
        db.add_staple("honey")
        assert "honey" in db.get_staples()
        db.remove_staple("honey")
        assert "honey" not in db.get_staples()

    def test_seeded_only_once(self, tmp_path):
        db = PantryDB(tmp_path / "pantry.db")
        db.set_staples(["just-salt"])
        reopened = PantryDB(tmp_path / "pantry.db")
        assert reopened.get_staples() == ["just-salt"]  # defaults NOT re-seeded


class TestSettings:
    def test_targets_roundtrip_and_persist(self, tmp_path):
        db = PantryDB(tmp_path / "pantry.db")
        assert db.get_targets() == {}
        db.set_targets({"mode": "per_meal",
                        "values": {"energy_kcal": 600, "protein_g": 30,
                                   "carbs_g": 50, "fat_g": 20},
                        "tolerance_pct": 10})
        reopened = PantryDB(tmp_path / "pantry.db")
        assert reopened.get_targets()["protein_g"] == 30
        assert reopened.get_targets()["tolerance_pct"] == 10

    def test_targets_disabled_mode_returns_empty(self, db):
        db.set_targets({"mode": "none", "values": {"protein_g": 30}})
        assert db.get_targets() == {}

    def test_clear_targets(self, db):
        db.set_targets({"protein_g": 30})
        db.set_targets({})
        assert db.get_targets() == {}

    def test_budget_roundtrip(self, db):
        assert db.get_budget() is None
        db.set_budget(15.5)
        assert db.get_budget() == {"max_cost": 15.5}
        db.set_budget(None)
        assert db.get_budget() is None

    def test_kroger_zip_roundtrip(self, db):
        assert db.get_kroger_zip() is None
        db.set_kroger_zip("80202")
        assert db.get_kroger_zip() == "80202"
        db.set_kroger_zip("")
        assert db.get_kroger_zip() is None


class TestPlans:
    def test_save_list_get_plan(self, db):
        plan_id = db.save_plan([{"title": "A"}, {"title": "B"}],
                               name="Week 1")
        plans = db.list_plans()
        assert len(plans) == 1
        assert plans[0]["name"] == "Week 1"
        assert [r["title"] for r in plans[0]["recipes"]] == ["A", "B"]
        fetched = db.get_plan(plan_id)
        assert fetched["recipes"][1]["title"] == "B"

    def test_delete_plan(self, db):
        pid = db.save_plan([{"title": "A"}])
        db.delete_plan(pid)
        assert db.get_plan(pid) is None
        assert db.list_plans() == []

    def test_plans_persist_across_reopen(self, tmp_path):
        db = PantryDB(tmp_path / "pantry.db")
        db.save_plan([{"title": "A"}])
        assert PantryDB(tmp_path / "pantry.db").list_plans()[0]["recipes"][0][
            "title"] == "A"

    def test_legacy_plan_schema_migrates_without_losing_recipes(self, tmp_path):
        import json
        import sqlite3
        path = tmp_path / 'legacy.db'
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE plans (id INTEGER PRIMARY KEY, name TEXT NOT NULL, '
                        'recipes_json TEXT NOT NULL, created_at TEXT NOT NULL)')
            con.execute('INSERT INTO plans VALUES (?, ?, ?, ?)',
                        (1, 'Legacy plan', json.dumps([{'title': 'Original recipe'}]), '2026-11-01'))
        migrated = PantryDB(path)
        saved = migrated.get_plan(1)
        assert saved is not None
        assert saved['recipes'] == [{'title': 'Original recipe'}]
        assert saved['reports'] == []
        assert PantryDB(path).get_plan(1) == saved  # migration is idempotent
