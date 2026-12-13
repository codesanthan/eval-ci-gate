"""One place that talks to models, so latency, tokens and cost are measured the same way for every call.

Two providers, chosen per role in config.toml:
  nvidia     NVIDIA Nemotron via the OpenAI-compatible NVIDIA API Catalog (NVIDIA_API_KEY)
  anthropic  Claude via the Anthropic SDK (ANTHROPIC_API_KEY)

Whatever the provider, the contract is the same: return a JSON object that matches
the schema, or raise. A malformed answer is never silently accepted.
"""
from __future__ import annotations

import json
import os
import re
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = tomllib.loads((ROOT / "config.toml").read_text())

# Local runs: read keys from a gitignored .env. In CI they come from repo secrets.
_env = ROOT / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _k, _, _v = _line.partition("=")
        if _k.strip() in ("ANTHROPIC_API_KEY", "NVIDIA_API_KEY") and _v.strip():
            os.environ.setdefault(_k.strip(), _v.strip().strip("'\""))

NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"


@dataclass
class CallStats:
    model: str
    seconds: float
    input_tokens: int
    output_tokens: int
    cost_usd: float


_clients: dict = {}


def _price(model: str, tin: int, tout: int) -> float:
    p = CONFIG.get("pricing", {}).get(model)
    return (tin * p["input"] + tout * p["output"]) / 1e6 if p else 0.0


# ---------- schema validation (small, dependency-free) ----------

def _validate(obj, schema, path="$"):
    if "anyOf" in schema:
        errs = []
        for s in schema["anyOf"]:
            try:
                return _validate(obj, s, path)
            except ValueError as e:
                errs.append(str(e))
        raise ValueError(f"{path}: matches no allowed type ({'; '.join(errs)})")
    t = schema.get("type")
    ok = {
        "object": isinstance(obj, dict), "array": isinstance(obj, list), "string": isinstance(obj, str),
        "boolean": isinstance(obj, bool), "null": obj is None,
        "number": isinstance(obj, (int, float)) and not isinstance(obj, bool),
    }.get(t, True)
    if not ok:
        raise ValueError(f"{path}: expected {t}, got {type(obj).__name__}")
    if t == "object":
        for k in schema.get("required", []):
            if k not in obj:
                raise ValueError(f"{path}: missing '{k}'")
        for k, sub in schema.get("properties", {}).items():
            if k in obj:
                _validate(obj[k], sub, f"{path}.{k}")
    if t == "array":
        for i, item in enumerate(obj):
            _validate(item, schema["items"], f"{path}[{i}]")
    return obj


def _extract_json(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("no JSON object in response")
    return json.loads(text[start:end + 1])


# ---------- providers ----------

def _nvidia(role_cfg: dict, system: str, user: str, schema: dict) -> tuple[dict, int, int]:
    from openai import OpenAI

    if "nvidia" not in _clients:
        _clients["nvidia"] = OpenAI(base_url=NVIDIA_BASE_URL, api_key=os.environ.get("NVIDIA_API_KEY"), max_retries=3)
    instructions = (
        system
        + "\n\nRespond with a single JSON object and nothing else. It must match this JSON Schema:\n"
        + json.dumps(schema)
    )
    messages = [{"role": "system", "content": instructions}, {"role": "user", "content": user}]
    tin = tout = 0
    last_err = None
    for _ in range(2):  # one retry, with the validation error fed back
        resp = _clients["nvidia"].chat.completions.create(
            model=role_cfg["model"],
            messages=messages,
            temperature=role_cfg.get("temperature", 0.2),
            max_tokens=role_cfg.get("max_tokens", 8192),
            extra_body={"chat_template_kwargs": {"enable_thinking": role_cfg.get("thinking", False)}},
        )
        if resp.usage:
            tin += resp.usage.prompt_tokens or 0
            tout += resp.usage.completion_tokens or 0
        text = resp.choices[0].message.content or ""
        try:
            return _validate(_extract_json(text), schema), tin, tout
        except (ValueError, json.JSONDecodeError) as e:
            last_err = e
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": f"That was not valid: {e}. Reply with only the corrected JSON object."}]
    raise RuntimeError(f"{role_cfg['model']} did not return valid JSON after a retry: {last_err}")


def _anthropic(role_cfg: dict, system: str, user: str, schema: dict) -> tuple[dict, int, int]:
    import anthropic

    if "anthropic" not in _clients:
        _clients["anthropic"] = anthropic.Anthropic(max_retries=3)
    resp = _clients["anthropic"].beta.messages.create(
        model=role_cfg["model"],
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": role_cfg.get("effort", "medium"), "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # if the model declines, the API reroutes the same request
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model refused: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("hit max_tokens before finishing")
    text = "".join(b.text for b in resp.content if b.type == "text")
    return _validate(json.loads(text), schema), resp.usage.input_tokens, resp.usage.output_tokens


def call_json(*, role: str, system: str, user: str, schema: dict) -> tuple[dict, CallStats]:
    """One structured call for a role ('summarizer' or 'judge'). Returns parsed JSON and stats."""
    cfg = CONFIG["models"][role]
    fn = {"nvidia": _nvidia, "anthropic": _anthropic}[cfg["provider"]]
    t0 = time.monotonic()
    obj, tin, tout = fn(cfg, system, user, schema)
    seconds = time.monotonic() - t0
    return obj, CallStats(cfg["model"], seconds, tin, tout, _price(cfg["model"], tin, tout))
