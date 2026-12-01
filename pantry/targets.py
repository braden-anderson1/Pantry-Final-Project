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


# Calories per gram (Atwater general factors): protein 4, carbs 4, fat 9.
KCAL_PER_G = {"protein_g": 4.0, "carbs_g": 4.0, "fat_g": 9.0}


def consistency_problem(targets: MacroTargets) -> str | None:
    """Plain-language reason the targets can't all be met, or None.

    Calories follow from the macros (4/4/9 kcal per gram). If the macro
    targets add up to far fewer (or, with protein, carbs AND fat all set, far
    more) calories than the calorie target, no recipe can pass every check,
    so every recipe would come back UNVERIFIED.
    """
    v = {k: float(targets.values.get(k) or 0) for k in MACRO_KEYS}
    kcal = v["energy_kcal"]
    set_macros = [k for k in KCAL_PER_G if v[k] > 0]
    if targets.mode == "none" or kcal <= 0 or not set_macros:
        return None
    tol = max(float(targets.tolerance_pct), 0.0) / 100.0
    implied = sum(v[k] * KCAL_PER_G[k] for k in set_macros)
    slack = 25.0  # rounding / fibre / alcohol wiggle room, in kcal
    parts = " + ".join(f"{v[k]:g} g {k.split('_')[0]}" for k in set_macros)
    if implied > kcal * (1 + tol) + slack:
        return (f"{parts} alone is about {implied:.0f} kcal, more than the "
                f"{kcal:g} kcal target.")
    if len(set_macros) == 3 and implied < kcal * (1 - tol) - slack:
        return (f"{parts} only adds up to about {implied:.0f} kcal, not "
                f"{kcal:g} kcal.")
    return None


# Share of calories a real recipe can hit (US Dietary Guidelines AMDR ranges
# for adults, widened slightly). Outside these, the generator rarely lands
# inside the tolerance: 10 g fat in a 600 kcal meal (15%) failed all 7
# meal-plan recipes on 2026-11-30, because every protein in the kitchen
# brought its own fat.
FAT_SHARE_MIN, FAT_SHARE_MAX = 0.20, 0.40
PROTEIN_SHARE_MAX = 0.35
# Below this many grams either side, the margin is smaller than normal
# rounding in USDA data and recipe quantities.
MIN_MARGIN_G = 3.0


def _num(value) -> float:
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return value if value > 0 else 0.0


def balance_carbs(kcal, protein, fat) -> float | None:
    """Carbs (g) that fill the calories left after protein and fat, so the
    four numbers always add up. None when there's nothing to fill from;
    0 when protein and fat already use up the calories."""
    kcal, protein, fat = _num(kcal), _num(protein), _num(fat)
    if kcal <= 0:
        return None
    left = kcal - protein * KCAL_PER_G["protein_g"] - fat * KCAL_PER_G["fat_g"]
    return float(max(0, round(left / KCAL_PER_G["carbs_g"])))


def goal_warnings(kcal, protein, carbs, fat, tolerance_pct) -> list[str]:
    """Plain-language reasons recipes will likely come back UNVERIFIED.
    Empty list = these goals are realistic."""
    kcal, protein, carbs, fat = map(_num, (kcal, protein, carbs, fat))
    tol = _num(tolerance_pct) / 100.0
    out: list[str] = []
    implied = protein * 4 + carbs * 4 + fat * 9
    if kcal and implied and abs(implied - kcal) > kcal * tol + 25:
        out.append(f"Protein, carbs and fat add up to about {implied:.0f} "
                   f"kcal, not {kcal:g}. Change calories or let carbs "
                   f"fill in.")
    total = kcal or implied
    if total and fat and fat * 9 / total < FAT_SHARE_MIN:
        out.append(f"Fat is only {fat * 9 / total:.0%} of calories. Almost "
                   f"every protein (beef, eggs, cheese) brings its own fat, "
                   f"so under {FAT_SHARE_MIN:.0%} is very hard to hit. Try at "
                   f"least {round(total * FAT_SHARE_MIN / 9)} g.")
    elif total and fat and fat * 9 / total > FAT_SHARE_MAX:
        out.append(f"Fat is {fat * 9 / total:.0%} of calories, which is "
                   f"more than most recipes carry.")
    if total and protein and protein * 4 / total > PROTEIN_SHARE_MAX:
        out.append(f"Protein is {protein * 4 / total:.0%} of calories. Over "
                   f"{PROTEIN_SHARE_MAX:.0%} needs very lean protein "
                   f"(chicken breast, egg whites) in every recipe.")
    tight = [f"{name} ±{value * tol:.1f} g"
             for name, value in (("protein", protein), ("carbs", carbs),
                                 ("fat", fat))
             if value and value * tol < MIN_MARGIN_G]
    if tight:
        out.append(f"The {tol:.0%} margin is very narrow here "
                   f"({', '.join(tight)}). Raise the tolerance to 20-25%.")
    return out


def suggest_balanced(kcal, protein, carbs, fat) -> dict:
    """Closest realistic goals: same calories, protein capped at 35% and fat
    kept between 20% and 40% of calories, carbs fill the rest."""
    kcal, protein, carbs, fat = map(_num, (kcal, protein, carbs, fat))
    if not kcal:
        kcal = protein * 4 + carbs * 4 + fat * 9
    if not kcal:
        return {"energy_kcal": 0.0, "protein_g": protein,
                "carbs_g": carbs, "fat_g": fat}
    protein = min(protein, float(int(kcal * PROTEIN_SHARE_MAX / 4)))
    if not fat or fat * 9 / kcal < FAT_SHARE_MIN:
        fat = round(kcal * 0.25 / 9)
    elif fat * 9 / kcal > FAT_SHARE_MAX:
        fat = round(kcal * FAT_SHARE_MAX / 9)
    return {"energy_kcal": kcal, "protein_g": float(protein),
            "carbs_g": balance_carbs(kcal, protein, fat), "fat_g": float(fat)}
