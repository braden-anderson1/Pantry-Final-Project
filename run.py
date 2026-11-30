"""Pantry launcher.

    .venv/bin/python run.py

Opens the Gradio UI (http://127.0.0.1:7860). If the class endpoints handout
is missing, the app still opens and shows a warning banner — everything that
does not need the vision/LLM service keeps working.
"""
from __future__ import annotations

import sys


def main() -> None:
    from pantry.clients import build_clients
    from pantry.config import load_settings
    from pantry.db import PantryDB
    from pantry.ui import CSS, HEAD, THEME, build_ui

    settings = load_settings()
    db = PantryDB()
    clients = None
    try:
        clients = build_clients(settings)
    except Exception as exc:
        print(f"[pantry] class services unavailable at startup: {exc}")
    app = build_ui(clients, db)
    app.launch(server_name="127.0.0.1", theme=THEME, css=CSS, head=HEAD)


if __name__ == "__main__":
    sys.exit(main())
