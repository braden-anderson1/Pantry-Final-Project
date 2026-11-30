"""Pantry configuration loader (milestone 1).

Secrets come ONLY from a local .env file or the process environment. Class
endpoint connection details come from the git-ignored class-endpoints.txt
document that ships alongside the repo (never from committed files).

Security rules enforced here:
  * Secret dataclass fields are repr=False, so str()/repr() never leaks them.
  * Use .redacted() (or pantry.config.redact()) for anything human-readable.
  * Nothing here ever prints, logs, or persists a secret value.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"
DEFAULT_CLASS_ENDPOINTS_FILE = PROJECT_ROOT / "class-endpoints.txt"

# Fallback masking for common key shapes when a value isn't in our secret list.
_KEY_ASSIGN = re.compile(
    r"(?i)(api[_-]?key|client[_-]?secret|access[_-]?token|token|secret|authorization)"
    r"\s*[:=]\s*[^\s,;]+"
)
_KEY_SHAPE = re.compile(r"(?i)\b(sk-[A-Za-z0-9_-]{6,}|[A-Za-z0-9_]{16,})\b")


class ClassEndpointsError(RuntimeError):
    """The class-endpoints.txt document is missing, malformed, or lacks a port."""


def redact(text: str | None, secrets=()) -> str:
    """Replace known secrets and common key shapes with '***'.

    Safe for logging error text or request summaries. Never used to mask
    anything real — only to make sure secrets stay out of user-facing output.
    """
    out = text or ""
    for secret in secrets:
        if secret and len(str(secret)) >= 4:
            out = out.replace(str(secret), "***")
    out = _KEY_ASSIGN.sub(
        lambda m: re.sub(r"\S+\s*$", "***", m.group(0)), out
    )
    out = _KEY_SHAPE.sub("***", out)
    return out


@dataclass(frozen=True)
class Settings:
    """All runtime configuration. Secret fields are repr=False by design."""

    usda_api_key: str = field(default="", repr=False)
    kroger_client_id: str = field(default="", repr=False)
    kroger_client_secret: str = field(default="", repr=False)
    kroger_zip_code: str | None = None
    class_endpoints_file: Path = DEFAULT_CLASS_ENDPOINTS_FILE

    @property
    def has_usda_key(self) -> bool:
        return bool(self.usda_api_key)

    @property
    def has_kroger_credentials(self) -> bool:
        return bool(self.kroger_client_id and self.kroger_client_secret)

    def secrets(self) -> tuple[str, ...]:
        return (
            self.usda_api_key,
            self.kroger_client_id,
            self.kroger_client_secret,
        )

    def with_class_endpoints_file(self, path) -> "Settings":
        return Settings(
            usda_api_key=self.usda_api_key,
            kroger_client_id=self.kroger_client_id,
            kroger_client_secret=self.kroger_client_secret,
            kroger_zip_code=self.kroger_zip_code,
            class_endpoints_file=Path(path),
        )

    def redacted(self) -> str:
        def mask(value: str) -> str:
            return "***" if value else ""

        return (
            f"Settings(usda_api_key={mask(self.usda_api_key)}, "
            f"kroger_client_id={mask(self.kroger_client_id)}, "
            f"kroger_client_secret={mask(self.kroger_client_secret)}, "
            f"kroger_zip_code={self.kroger_zip_code!r}, "
            f"class_endpoints_file={str(self.class_endpoints_file)!r})"
        )


def _secret_env(name: str) -> str:
    """A key from the environment, or "" when it is unset or still the
    .env.example placeholder ("your_usda_api_key_here"). Copying the example
    without filling in a key must mean "missing" (clear "unavailable"
    message), not a real key that fails with HTTP 401."""
    value = os.environ.get(name, "").strip().strip("'\"")
    if value.lower().startswith("your_") or value.lower().endswith("_here"):
        return ""
    return value


def load_settings(env_file: Path | str | None = None) -> Settings:
    """Load settings from an optional .env file plus the process environment.

    Real environment variables win over the file (override=False).
    """
    env_path = Path(env_file) if env_file is not None else DEFAULT_ENV_FILE
    if env_path.exists():
        load_dotenv(env_path, override=False)
    return Settings(
        usda_api_key=_secret_env("USDA_API_KEY"),
        kroger_client_id=_secret_env("KROGER_CLIENT_ID"),
        kroger_client_secret=_secret_env("KROGER_CLIENT_SECRET"),
        kroger_zip_code=os.environ.get("KROGER_ZIP_CODE", "").strip() or None,
        class_endpoints_file=Path(
            os.environ.get("CLASS_ENDPOINTS_FILE", DEFAULT_CLASS_ENDPOINTS_FILE)
        ),
    )


@dataclass(frozen=True)
class ClassEndpoint:
    """One class service (one port) from class-endpoints.txt."""

    port: int
    name: str
    base_url: str
    api_key: str = field(default="", repr=False)
    model: str = ""

    def redacted(self) -> str:
        return (
            f"ClassEndpoint(port={self.port}, name={self.name!r}, "
            f"base_url={self.base_url!r}, api_key='***', model={self.model!r})"
        )


# A section header is "<name> — <port>" where <name> contains no colon.
# Field lines ("API Key: ...", "Base URL: ...") always contain a colon, so the
# [^:]+ guard keeps "API Key: something-9001"-style values from being
# mistaken for headers.
_HEADER_RE = re.compile(r"^([^:]+?)\s*[—–-]\s*(\d{4})\s*$")
_PORT_HEADER_RE = re.compile(r"^Port\s+(\d{4})\s*$", re.I)
_FIELD_RE = re.compile(r"^\s*(Base URL|API Key|Model)\s*:\s*(.*?)\s*$", re.I)


class ClassEndpointsFile:
    """Parses the class-endpoints.txt document (section header + key/value lines).

    Document shape (verbatim from the class handout):
        Hermes Auxiliary Vision Model / Classification LLM — 9001
        Usage: ...
        Base URL: http://host:9001/v1
        API Key: <key>
        Model: <model>
        Hugging Face: <url>
        License: ...
    """

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if not self.path.exists():
            raise ClassEndpointsError(
                f"Class endpoints file not found at {self.path}. Keep the "
                "git-ignored class-endpoints.txt next to the repo root."
            )
        self._endpoints: dict[int, ClassEndpoint] = self._parse()

    def _parse(self) -> dict[int, ClassEndpoint]:
        endpoints: dict[int, ClassEndpoint] = {}
        current: dict = {}
        for raw in self.path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line:
                continue
            header = _HEADER_RE.match(line)
            if header:
                if current:
                    endpoints[current["port"]] = self._finish(current)
                current = {"port": int(header.group(2)),
                           "name": header.group(1).strip()}
                continue
            port_header = _PORT_HEADER_RE.match(line)
            if port_header:
                if current:
                    endpoints[current["port"]] = self._finish(current)
                current = {"port": int(port_header.group(1)),
                           "name": f"Port {port_header.group(1)}"}
                continue
            field = _FIELD_RE.match(line)
            if field and current:
                key = field.group(1).lower()
                current[key] = field.group(2)
        if current:
            endpoints[current["port"]] = self._finish(current)
        return endpoints

    @staticmethod
    def _finish(current: dict) -> ClassEndpoint:
        return ClassEndpoint(
            port=current["port"],
            name=current["name"],
            base_url=current.get("base url", ""),
            api_key=current.get("api key", ""),
            model=current.get("model", ""),
        )

    @property
    def ports(self) -> dict[int, ClassEndpoint]:
        return dict(self._endpoints)

    def get(self, port: int) -> ClassEndpoint:
        try:
            return self._endpoints[port]
        except KeyError:
            raise ClassEndpointsError(
                f"No class endpoint for port {port} in {self.path}. "
                f"Available ports: {sorted(self._endpoints) or 'none'}."
            ) from None

    def redacted(self) -> str:
        return "\n".join(
            e.redacted() for e in sorted(self._endpoints.values(), key=lambda e: e.port)
        )


def load_class_endpoints(settings: Settings) -> ClassEndpointsFile:
    """Convenience wrapper that yields a clear error when the file is absent."""
    return ClassEndpointsFile(settings.class_endpoints_file)
