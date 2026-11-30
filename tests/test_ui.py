"""UI tests: app builds headless with the seven tabs; helper functions."""
import pytest

from pantry.ui import (
    TABS,
    build_ui,
    candidates_to_df,
    df_to_rows,
    parse_staples_text,
)


def tab_labels(app):
    config = app.get_config_file()
    labels = []
    for comp in config["components"]:
        if comp["type"] == "tabitem":
            labels.append(comp["props"].get("label"))
    return labels


class TestAppStructure:
    def test_builds_without_service_clients(self, db):
        app = build_ui(clients=None, db=db)
        labels = tab_labels(app)
        assert labels == TABS

    def test_builds_with_clients(self, db, fake_settings):
        settings, _ = fake_settings  # endpoints file exists -> buildable
        with pytest.MonkeyPatch.context() as mp:
            mp.delenv("USDA_API_KEY", raising=False)
        from pantry.clients import build_clients
        clients = build_clients(settings, cache_path=":memory:")
        app = build_ui(clients=clients, db=db)
        assert len(tab_labels(app)) == 8  # Home + 7 feature tabs

    def test_targets_tab_sets_daily_values(self, db):
        # daily targets must land in a MacroTarget object usable by verify
        from pantry.targets import MacroTargets, daily_targets
        t = daily_targets(calories=600, protein=30, carbs=50, fat=20, tolerance=10)
        assert isinstance(t, MacroTargets)
        # daily values are split across MEALS_PER_DAY (3) meals per serving
        assert t.as_verify_kwargs()["macro_targets"]["protein_g"] == 10
        assert t.as_verify_kwargs()["macro_targets"]["energy_kcal"] == 200
        assert t.as_verify_kwargs()["macro_targets"]["tolerance_pct"] == 10


class TestHelpers:
    def test_candidates_to_df_roundtrip(self):
        cands = [{"name": "milk", "quantity": 1.0, "unit": "carton",
                  "days_left": 5, "storage": "fridge"}]
        df = candidates_to_df(cands)
        assert list(df.columns) == ["Name", "Quantity", "Unit", "Days Left", "Storage"]
        rows = df_to_rows(df)
        assert rows[0]["name"] == "milk"
        assert rows[0]["quantity"] == 1.0

    def test_df_to_rows_skips_blank_rows(self):
        import pandas as pd
        df = pd.DataFrame([
            {"name": "milk", "quantity": None, "unit": None,
             "days_left": None, "storage": None},
            {"name": "", "quantity": None, "unit": None,
             "days_left": None, "storage": None},
        ])
        rows = df_to_rows(df)
        assert len(rows) == 1
        assert rows[0]["name"] == "milk"

    def test_parse_staples_text(self):
        assert parse_staples_text("salt, water\nolive oil ; sugar") == [
            "salt", "water", "olive oil", "sugar"]
        assert parse_staples_text("  ,,,  ") == []
