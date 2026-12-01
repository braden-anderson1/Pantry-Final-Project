"""Photo -> confirmed-inventory pipeline.

Images are resized before being sent to the vision model (smaller payload,
faster, less chance of refusal). Only the user-confirmed rows ever reach the
database (confirm_rows). All errors here are user-friendly and recoverable.
"""
from __future__ import annotations

import base64
import io

from PIL import Image, ImageOps

from pantry.clients.base import ServiceError

# Structured scan output: name required; quantity/unit, days_left, storage optional.
INGREDIENT_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "quantity": {"type": ["number", "null"]},
                    "unit": {"type": ["string", "null"]},
                    "days_left": {"type": ["integer", "null"]},
                    "storage": {"type": ["string", "null"]},
                },
                "required": ["name"],
            },
        }
    },
    "required": ["items"],
}

SCAN_PROMPT = (
    "You are scanning a photo of a fridge, pantry, or kitchen counter. "
    "Identify every food item you can see. Return a JSON object with an "
    '"items" array. For each item include: "name" (plain ingredient name such '
    'as "whole milk", "onions", "cheddar cheese"), "quantity" (estimated '
    "number, or null if unknown), \"unit\" (e.g. liter, kg, each, bunch, "
    "carton, or null), \"days_left\" (your estimate of days until it goes "
    "bad, or null), and \"storage\" (one of \"fridge\", \"freezer\", "
    "\"pantry\", or null). Only list items you can actually see. No markdown.\n"
    "Names must be SPECIFIC and SHOPPABLE — what you would type into a "
    "grocery store search: \"ground beef\" not \"frozen meat\", \"broccoli "
    "florets\" not \"frozen vegetables\", \"cheddar cheese\" not \"cheese\". "
    "If you can't tell exactly, give your single best guess. Never use "
    "parentheses, \"or similar\", \"assorted\" or \"various\" in a name; "
    "list separate items separately."
)

STORAGE_VALUES = {"fridge", "freezer", "pantry"}


class ScanError(ServiceError):
    """Friendly, recoverable error during photo scanning."""


def image_to_data_url(path: str, max_side: int = 1024) -> str:
    """Read an image file, resize it, and return a PNG/JPEG data URL.

    Raises ScanError for unreadable files so the UI can show a clear message.
    """
    try:
        img = Image.open(path)
        img = ImageOps.exif_transpose(img)  # respect phone-camera rotation
        if max(img.size) > max_side:
            img.thumbnail((max_side, max_side), Image.LANCZOS)
        fmt = img.format if img.format in ("JPEG", "PNG") else "PNG"
        if fmt == "JPEG" and img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format=fmt)
    except (OSError, ValueError) as exc:
        import os
        raise ScanError(
            f"Couldn't read \"{os.path.basename(str(path))}\" as a photo. "
            "Please upload a JPG or PNG image and try again."
        ) from exc
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/{fmt.lower()};base64,{encoded}"


def normalize_candidate(row: dict) -> dict:
    """Coerce one vision/editor row into clean inventory fields."""
    name = specific_name(_clean_text(row.get("name")))

    def to_float(value):
        """A usable amount, or None. Negative or non-finite amounts ("-5 lb")
        were saved before and then couldn't be checked against recipes."""
        import math
        if value in (None, ""):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) and number >= 0 else None

    def to_int(value):
        if value in (None, ""):
            return None
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None

    storage = _clean_text(row.get("storage")).lower()
    unit = _clean_text(row.get("unit"))
    return {
        "name": name,
        "quantity": to_float(row.get("quantity")),
        "unit": unit or None,
        "days_left": to_int(row.get("days_left")),
        "storage": storage if storage in STORAGE_VALUES else None,
    }


def specific_name(name: str) -> str:
    """Turn vague scanner names into the specific item they point to.

    "frozen meat (ground beef or similar)" -> "ground beef"
    "cheese (e.g. cheddar)"                -> "cheddar cheese"
    Only rewritten when the parenthesis clearly names one item ("or
    similar", "e.g.", "like", "probably"); "frozen vegetables (mixed)" and
    "meat (beef or pork)" are left for the user to fix in the editor.
    """
    import re

    match = re.match(
        r"^(?P<outer>.*?)\s*\(\s*(?P<hint1>e\.g\.,?|likely\b|like\b|probably\b)?"
        r"\s*(?P<inner>[^()]+?)\s*,?\s*(?P<hint2>or similar)?\s*\)\s*$",
        name or "", re.IGNORECASE)
    if not match or not (match.group("hint1") or match.group("hint2")):
        return name
    outer = match.group("outer").strip()
    inner = match.group("inner").strip()
    if not inner or re.search(r"(or|and|mixed|assorted|various)",
                              inner, re.IGNORECASE):
        return name
    # "cheese (e.g. cheddar)": a one-word inner is a kind of the outer noun
    head = outer.split()[-1] if outer else ""
    vague = {"meat", "protein", "vegetable", "vegetables", "veggies",
             "fruit", "produce", "food", "item", "items", "fish"}
    if len(inner.split()) == 1 and head and head.lower() not in vague:
        return f"{inner} {head.lower()}"
    return inner


def _clean_text(value) -> str:
    """blank-safe text for names/units/storage (NaN from pandas is blank)."""
    import math
    if value is None:
        return ""
    try:
        if isinstance(value, float) and math.isnan(value):
            return ""
    except TypeError:
        pass
    return str(value).strip()


def scan_images(clients, image_paths, max_side: int = 1024) -> list[dict]:
    """Scan every uploaded photo and merge the candidates (vision errors
    surface as ScanError/QwenError; callers recover and keep the app alive)."""
    if not image_paths:
        return []
    results = []
    for path in image_paths:
        data_url = image_to_data_url(path, max_side=max_side)
        raw = clients.qwen.vision_json(
            [data_url], SCAN_PROMPT, schema=INGREDIENT_SCHEMA, temperature=0.0
        )
        for item in raw.get("items", []):
            candidate = normalize_candidate(item)
            if candidate["name"]:
                candidate["source"] = "scan"
                results.append(candidate)
    return results


def scan_by_storage(clients, photos_by_storage: dict, max_side: int = 1024
                    ) -> list[dict]:
    """Scan fridge / freezer / pantry photos separately.

    ``photos_by_storage`` maps "fridge" / "freezer" / "pantry" to a list of
    image paths. Every item found in a group gets that storage: the user told
    us where the photo was taken, which beats the model's guess.
    """
    results = []
    for storage, paths in photos_by_storage.items():
        if not paths:
            continue
        for candidate in scan_images(clients, list(paths), max_side=max_side):
            if storage in STORAGE_VALUES:
                candidate["storage"] = storage
            results.append(candidate)
    return results


def confirm_rows(rows: list[dict], db, source: str = "scan") -> tuple[int, int]:
    """Save user-confirmed rows to the inventory DB.

    Returns (saved, skipped): rows without a non-empty name are skipped.
    """
    normalized = []
    for row in rows:
        candidate = normalize_candidate(row)
        if not candidate["name"]:
            continue
        candidate["source"] = source
        normalized.append(candidate)
    saved = db.add_items(normalized)
    return saved, len(rows) - saved
