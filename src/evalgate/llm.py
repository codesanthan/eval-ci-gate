"""One place that talks to Claude, so latency, tokens and cost are measured the same way for every call."""
from __future__ import annotations

import json
import os
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parents[2]
CONFIG = tomllib.loads((ROOT / "config.toml").read_text())

# Local runs: read the key from a gitignored .env. In CI it comes from a repo secret.
_env = ROOT / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _k, _, _v = _line.partition("=")
        if _k.strip() == "ANTHROPIC_API_KEY" and _v.strip():
            os.environ.setdefault("ANTHROPIC_API_KEY", _v.strip().strip("'\""))

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(max_retries=3)
    return _client


@dataclass
class CallStats:
    model: str
    seconds: float
    input_tokens: int
    output_tokens: int
    cost_usd: float


def call_json(*, model: str, effort: str, system: str, user: str, schema: dict) -> tuple[dict, CallStats]:
    """Single structured-output call. Returns the parsed JSON object and its stats."""
    t0 = time.monotonic()
    resp = client().beta.messages.create(
        model=model,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        # Server-side fallback: if the model declines, the API reroutes the same request.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    seconds = time.monotonic() - t0
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model refused: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("hit max_tokens before finishing")
    text = "".join(b.text for b in resp.content if b.type == "text")
    price = CONFIG["pricing"][model]
    u = resp.usage
    cost = (u.input_tokens * price["input"] + u.output_tokens * price["output"]) / 1e6
    stats = CallStats(model, seconds, u.input_tokens, u.output_tokens, cost)
    return json.loads(text), stats
