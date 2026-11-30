#!/usr/bin/env python3
"""Credential sweep: verify no project file contains a real secret.

Reads secret values from the given source files (never prints them), scans
every file under the project root, and reports matching paths. Exit 0 = clean,
exit 1 = at least one file contains a collected secret.

Usage:
    python3 scripts/credential_sweep.py [project_root] [secret_source ...]

Defaults: project_root = cwd, secret_source = .env and class-endpoints.txt.
Values shorter than 4 chars are skipped to avoid substring noise.
"""
import pathlib
import re
import sys

SKIP_DIRS = {".git", ".venv", "venv", "env", "data", "__pycache__",
             ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules"}
# A secret line names a key/secret/token: "USDA_API_KEY=..." in .env and
# "API Key: ..." (with a space) in the class handout. Other settings such as
# KROGER_ZIP_CODE=80202 or "Base URL: ..." are not secrets and must not be
# collected, or every doc mentioning the ZIP is reported as a leak.
_VALUE_LINE = re.compile(
    r"^\s*[A-Za-z0-9_ ]*?(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|CLIENT[ _]ID)"
    r"\s*[:=]\s*(.+?)\s*$",
    re.I,
)
# .env.example placeholders ("your_usda_api_key_here") are not secrets
_PLACEHOLDER = re.compile(r"^(your[_-].*|<.*>|changeme|x+)$", re.I)


def collect_secrets(sources):
    """Gather non-empty secret values, never displaying them."""
    secrets = []
    for src in sources:
        if not src.exists():
            continue
        text = src.read_text(encoding="utf-8", errors="ignore")
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            m = _VALUE_LINE.match(line)
            if not m:
                continue
            value = m.group(1).strip().strip("'\"")
            if len(value) >= 4 and not _PLACEHOLDER.match(value):
                secrets.append(value)
    return secrets


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = pathlib.Path(args[0]).resolve() if args else pathlib.Path.cwd()
    sources = [pathlib.Path(a).resolve() for a in (args[1:] or [".env", "class-endpoints.txt"])]
    secrets = collect_secrets(sources)
    source_set = {s for s in sources}
    hits = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p in source_set or SKIP_DIRS & set(p.parts):
            continue
        try:
            content = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if any(sec in content for sec in secrets):
            hits.append(str(p))
    if hits:
        print("CREDENTIALS FOUND IN:")
        print("\n".join(hits))
        print(f"({len(secrets)} secret values collected; values never displayed)")
        return 1
    print(f"OK: no project file contains any of {len(secrets)} collected secrets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
