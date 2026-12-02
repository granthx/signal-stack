"""Framework-free LLM wrapper: Gemini (free tier) primary, Groq (free tier) fallback.

- JSON-mode output, parsed and optionally validated with Pydantic.
- Simple client-side rate limiting to stay under free-tier RPM.
- Automatic failover on rate-limit / provider errors.
"""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Any

from core import config

_lock = threading.Lock()
_last_call: dict[str, float] = {"gemini": 0.0, "groq": 0.0}
# free tier: gemini flash-lite ~15 RPM, groq ~30 RPM
_MIN_INTERVAL = {"gemini": 4.2, "groq": 2.5}
_cooldown_until: dict[str, float] = {"gemini": 0.0, "groq": 0.0}
USAGE = {"gemini": 0, "groq": 0, "errors": 0}


class LLMError(RuntimeError):
    pass


def _throttle(provider: str):
    with _lock:
        wait = _MIN_INTERVAL[provider] - (time.time() - _last_call[provider])
        if wait > 0:
            time.sleep(wait)
        _last_call[provider] = time.time()


def _gemini(system: str, prompt: str, temperature: float, json_mode: bool) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    cfg = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        response_mime_type="application/json" if json_mode else "text/plain",
    )
    resp = client.models.generate_content(model=config.GEMINI_MODEL, contents=prompt, config=cfg)
    return resp.text or ""


def _groq(system: str, prompt: str, temperature: float, json_mode: bool) -> str:
    from groq import Groq

    client = Groq(api_key=config.GROQ_API_KEY)
    kwargs: dict[str, Any] = {}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    resp = client.chat.completions.create(
        model=config.GROQ_MODEL,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        temperature=temperature,
        max_tokens=8000,
        **kwargs,
    )
    return resp.choices[0].message.content or ""


def providers() -> list[str]:
    out = []
    if config.GEMINI_API_KEY:
        out.append("gemini")
    if config.GROQ_API_KEY:
        out.append("groq")
    return out


def available() -> bool:
    return bool(providers())


def _parse_json(text: str) -> Any:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", text, flags=re.S)
        if m:
            return json.loads(m.group(1))
        raise


def complete(
    prompt: str,
    system: str = "You are a precise business intelligence analyst.",
    temperature: float = 0.3,
    json_mode: bool = True,
    schema=None,
    retries: int = 3,
):
    """Call the LLM. Returns parsed JSON (dict/list) when json_mode, else text.

    If `schema` (a Pydantic model) is given, the output is validated against it.
    """
    provs = providers()
    if not provs:
        raise LLMError("No LLM API key configured. Set GEMINI_API_KEY and/or GROQ_API_KEY in .env")
    if json_mode:
        system = system + "\nRespond ONLY with valid JSON. No markdown fences."

    last_err: Exception | None = None
    for attempt in range(retries):
        for p in provs:
            if time.time() < _cooldown_until[p] and len(provs) > 1:
                continue
            try:
                _throttle(p)
                raw = _gemini(system, prompt, temperature, json_mode) if p == "gemini" else _groq(
                    system, prompt, temperature, json_mode
                )
                USAGE[p] += 1
                if not json_mode:
                    return raw
                data = _parse_json(raw)
                if schema is not None:
                    data = schema.model_validate(data).model_dump()
                return data
            except Exception as e:  # rate limits, quota, invalid JSON, validation
                USAGE["errors"] += 1
                last_err = e
                msg = str(e).lower()
                if any(k in msg for k in ("429", "503", "unavailable", "quota", "rate", "resource_exhausted", "overloaded")):
                    _cooldown_until[p] = time.time() + 60
                continue
        time.sleep(3 * (attempt + 1))
    raise LLMError(f"LLM call failed after retries: {last_err}")
