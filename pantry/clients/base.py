"""Shared HTTP transport for all service clients: timeouts, retries, redaction.

Every error surfaced to the user is a ServiceError subclass whose message has
had all known secret values redacted (see pantry.config.redact). Nothing here
ever logs request bodies or headers.
"""
from __future__ import annotations

import time

import requests

from pantry.config import redact

RETRY_STATUSES = {429, 500, 502, 503, 504}


class ServiceError(RuntimeError):
    """Base class for all service-client failures shown to the user."""


class MissingKeyError(ServiceError):
    """A required API key is not configured; the feature must say 'unavailable'
    rather than fabricating data."""


class HttpError(ServiceError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def http_request(
    method: str,
    url: str,
    *,
    headers: dict | None = None,
    json_body: dict | None = None,
    params: dict | None = None,
    data: dict | None = None,
    auth: tuple | None = None,
    timeout: tuple = (5, 60),
    retries: int = 2,
    backoff: float = 0.5,
    secret_values: tuple = (),
) -> requests.Response:
    """GET/POST with exponential-backoff retries on transient failures.

    Retried: timeouts, connection errors, and statuses 429/500/502/503/504.
    Other HTTP errors fail fast. All raised errors carry redacted messages.
    """
    safe_url = redact(url, secret_values)
    attempt = 0
    delay = backoff
    _request = requests.post if method.upper() == "POST" else requests.get
    while True:
        try:
            resp = _request(
                url, headers=headers, json=json_body, params=params,
                data=data, auth=auth, timeout=timeout,
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            if attempt < retries:
                attempt += 1
                time.sleep(delay)
                delay *= 2
                continue
            raise HttpError(
                f"{method} {safe_url} failed after {attempt + 1} tries: "
                f"{redact(str(exc), secret_values)}"
            ) from exc
        if resp.status_code in RETRY_STATUSES and attempt < retries:
            attempt += 1
            time.sleep(delay)
            delay *= 2
            continue
        if resp.status_code >= 400:
            body = redact(resp.text[:300], secret_values)
            raise HttpError(
                f"{method} {safe_url} returned {resp.status_code}: {body}",
                status=resp.status_code,
            )
        return resp
