"""Pantry — a photo-driven fridge/pantry app that reduces food waste.

Builds inventory from photos, then generates verified recipes (Cook Now,
Reverse Engineer), macros (USDA), grocery plans, and budgets (Kroger), all
checked by a verification layer before anything is shown as verified.
"""

__version__ = "0.1.0"

from .config import (  # noqa: F401
    ClassEndpoint,
    ClassEndpointsError,
    ClassEndpointsFile,
    Settings,
    load_class_endpoints,
    load_settings,
    redact,
)
