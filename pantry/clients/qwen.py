"""Qwen chat/vision client (class endpoint, port 9001, OpenAI-compatible).

Verified against the live server (vLLM):
  - POST {base_url}/chat/completions
  - thinking is disabled with ``reasoning_effort: "none"``
  - strict JSON via ``response_format: {"type": "json_object"}``
  - temperature 0 is accepted; brief caps structured generation at 0.3
  - vision = standard OpenAI ``image_url`` content parts (data URLs or http)

chat_json validates the reply against a JSON schema and retries with a
targeted repair note when the JSON is malformed or schema-invalid.
"""
from __future__ import annotations

import json
import re

import jsonschema

from pantry.clients.base import HttpError, ServiceError, http_request
from pantry.config import redact

MAX_TEMPERATURE = 0.3
REASONING_EFFORT = "none"

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


class QwenError(ServiceError):
    """Chat/vision request failed or never produced valid structured output."""


def extract_json(text: str):
    """Best-effort JSON extraction: raw parse, fenced block, then first/last
    braces. Returns None when nothing parseable is found."""
    if not text:
        return None
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fence = _FENCE_RE.search(text)
    if fence:
        try:
            return json.loads(fence.group(1).strip())
        except json.JSONDecodeError:
            pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass
    return None


class QwenClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout: float = 180,
        retries: int = 2,
        backoff: float = 0.5,
        seed: int | None = 42,
        attempts: int = 3,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.seed = seed
        self.attempts = attempts

    # -- low level -----------------------------------------------------------

    def _payload(self, messages, temperature, max_tokens, want_json: bool) -> dict:
        clamped = min(MAX_TEMPERATURE, max(0.0, float(temperature)))
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": clamped,
            "max_tokens": max_tokens,
            "reasoning_effort": REASONING_EFFORT,
            "stream": False,
        }
        if self.seed is not None:
            payload["seed"] = self.seed
        if want_json:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def _complete(self, messages, temperature, max_tokens, want_json: bool) -> str:
        try:
            resp = http_request(
                "POST",
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json_body=self._payload(messages, temperature, max_tokens, want_json),
                timeout=(5, self.timeout),
                retries=self.retries,
                backoff=self.backoff,
                secret_values=(self.api_key,),
            )
        except HttpError as exc:
            raise QwenError(str(exc)) from exc
        data = resp.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise QwenError(
                "Unexpected chat response shape: "
                + redact(str(data)[:300], (self.api_key,))
            ) from exc

    # -- public chat ---------------------------------------------------------

    def chat_text(
        self,
        messages,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        return self._complete(
            messages,
            self.temperature if temperature is None else temperature,
            self.max_tokens if max_tokens is None else max_tokens,
            want_json=False,
        )

    def chat_json(
        self,
        messages,
        schema: dict | None = None,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        attempts: int | None = None,
    ) -> dict:
        """Chat with strict-JSON response, validated against *schema*.

        Malformed JSON or schema violations trigger a repair note and up to
        ``attempts`` (default 3) regeneration rounds before raising.
        """
        temperature = self.temperature if temperature is None else temperature
        max_tokens = self.max_tokens if max_tokens is None else max_tokens
        n = self.attempts if attempts is None else attempts
        repair_notes: list[str] = []
        for _ in range(n):
            msgs = list(messages) + [
                {"role": "system", "content": note} for note in repair_notes
            ]
            content = self._complete(msgs, temperature, max_tokens, want_json=True)
            parsed = extract_json(content)
            if parsed is None:
                repair_notes.append(
                    "Your previous response was not valid JSON. Respond with "
                    "ONLY a single valid JSON object, not wrapped in markdown."
                )
                continue
            if schema is not None:
                try:
                    jsonschema.validate(parsed, schema)
                except jsonschema.ValidationError as exc:
                    repair_notes.append(
                        f"Your previous response did not match the required "
                        f"schema: {exc.message}. Respond with ONLY valid JSON "
                        "matching the schema."
                    )
                    continue
            return parsed
        raise QwenError(
            f"Could not obtain valid JSON after {n} attempts. Last response "
            "was not valid JSON or failed schema validation."
        )

    # -- vision --------------------------------------------------------------

    def _with_images(self, images, prompt: str) -> list:
        content: list = [{"type": "text", "text": prompt}]
        content += [
            {"type": "image_url", "image_url": {"url": img}} for img in images
        ]
        return [{"role": "user", "content": content}]

    def vision_text(
        self, images, prompt: str, *, temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> str:
        return self.chat_text(
            self._with_images(images, prompt),
            temperature=temperature,
            max_tokens=max_tokens,
        )

    def vision_json(
        self, images, prompt: str, schema: dict | None = None,
        *, temperature: float = 0.0, max_tokens: int | None = None,
        attempts: int | None = None,
    ) -> dict:
        return self.chat_json(
            self._with_images(images, prompt),
            schema=schema,
            temperature=temperature,
            max_tokens=max_tokens,
            attempts=attempts,
        )
