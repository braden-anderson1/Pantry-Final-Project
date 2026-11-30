"""Macro targets: daily or per-meal values with tolerance.

Stored in SQLite (settings table) as {mode, values, tolerance_pct} and
converted to verify_recipe's macro_targets shape at use time. Per-meal
targets apply to each serving as-is; daily targets are divided by
MEALS_PER_DAY so each serving aims at one meal's share of the day.
"""
from __future__ import annotations

from dataclasses import dataclass, field

MACRO_KEYS = ("energy_kcal", "protein_g", "carbs_g", "fat_g")

# Daily targets are split evenly over this many meals; each recipe serving
# is one meal.
MEALS_PER_DAY = 3


@dataclass
class MacroTargets:
    mode: str = "none"  # "none" | "per_meal" | "daily"
    values: dict = field(default_factory=dict)
    tolerance_pct: float = 10.0

    def as_verify_kwargs(self) -> dict:
        """verify_recipe keyword arguments for this target configuration."""
        if self.mode == "none":
            return {"macro_targets": None}
        values = {k: float(v) for k, v in self.values.items() if v}
        if self.mode == "daily":
            values = {k: round(v / MEALS_PER_DAY, 1) for k, v in values.items()}
        if not values:
            return {"macro_targets": None}
        values["tolerance_pct"] = float(self.tolerance_pct)
        return {"macro_targets": values}

    def to_dict(self) -> dict:
        return {"mode": self.mode, "values": dict(self.values),
                "tolerance_pct": float(self.tolerance_pct)}

    @classmethod
    def from_dict(cls, data: dict | None) -> "MacroTargets":
        data = data or {}
        return cls(
            mode=data.get("mode", "none"),
            values={k: v for k, v in (data.get("values") or {}).items()
                    if k in MACRO_KEYS and v},
            tolerance_pct=float(data.get("tolerance_pct", 10.0)),
        )


def daily_targets(*, calories=0, protein=0, carbs=0, fat=0,
                  tolerance=10.0) -> MacroTargets:
    return MacroTargets(mode="daily", values={
        "energy_kcal": calories, "protein_g": protein,
        "carbs_g": carbs, "fat_g": fat,
    }, tolerance_pct=tolerance)


def per_meal_targets(*, calories=0, protein=0, carbs=0, fat=0,
                     tolerance=10.0) -> MacroTargets:
    return MacroTargets(mode="per_meal", values={
        "energy_kcal": calories, "protein_g": protein,
        "carbs_g": carbs, "fat_g": fat,
    }, tolerance_pct=tolerance)
