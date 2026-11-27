"""SQLite-backed cache for external API lookups (USDA, Kroger, tokens).

Thread-safe for Gradio's concurrent requests. Values are stored as text;
use get_json/set_json for structured data. TTL is checked on read.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path


class SQLiteCache:
    def __init__(self, path: Path | str, now=None):
        self._path = str(path)
        self._now = now or time.time
        self._lock = threading.Lock()
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(self._path, check_same_thread=False)
        with self._lock:
            self._con.execute("PRAGMA journal_mode=WAL")
            self._con.execute(
                """CREATE TABLE IF NOT EXISTS cache (
                       namespace TEXT NOT NULL,
                       key TEXT NOT NULL,
                       value TEXT NOT NULL,
                       expires_at REAL NOT NULL,
                       PRIMARY KEY (namespace, key)
                   )"""
            )
            self._con.commit()

    def get(self, namespace: str, key: str) -> str | None:
        with self._lock:
            row = self._con.execute(
                "SELECT value, expires_at FROM cache WHERE namespace=? AND key=?",
                (namespace, key),
            ).fetchone()
        if row is None:
            return None
        value, expires_at = row
        if expires_at < self._now():
            with self._lock:
                self._con.execute(
                    "DELETE FROM cache WHERE namespace=? AND key=?",
                    (namespace, key),
                )
                self._con.commit()
            return None
        return value

    def set(self, namespace: str, key: str, value: str, ttl_seconds: float) -> None:
        expires_at = self._now() + ttl_seconds
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO cache (namespace, key, value, expires_at) "
                "VALUES (?,?,?,?)",
                (namespace, key, value, expires_at),
            )
            self._con.commit()

    def get_json(self, namespace: str, key: str):
        value = self.get(namespace, key)
        return json.loads(value) if value is not None else None

    def set_json(self, namespace: str, key: str, obj, ttl_seconds: float) -> None:
        self.set(namespace, key, json.dumps(obj, separators=(",", ":")), ttl_seconds)

    def clear(self, namespace: str | None = None) -> None:
        with self._lock:
            if namespace is None:
                self._con.execute("DELETE FROM cache")
            else:
                self._con.execute("DELETE FROM cache WHERE namespace=?", (namespace,))
            self._con.commit()
