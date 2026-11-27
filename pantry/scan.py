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
    "\"pantry\", or null). Only list items you can actually see. No markdown."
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
        raise ScanError(
            f"Could not read image {path}. Please upload a valid photo "
            "(JPG/PNG) and try again."
        ) from exc
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/{fmt.lower()};base64,{encoded}"


def normalize_candidate(row: dict) -> dict:
    """Coerce one vision/editor row into clean inventory fields."""
    name = _clean_text(row.get("name"))

    def to_float(value):
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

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
