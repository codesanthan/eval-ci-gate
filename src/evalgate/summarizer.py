"""The system under test: snapshot in, structured close summary out."""
from __future__ import annotations

import json

from . import llm
from .llm import CONFIG, ROOT

PROMPT_PATH = ROOT / "prompts" / "summarizer.md"

_NUM_OR_NULL = {"anyOf": [{"type": "number"}, {"type": "null"}]}
_ROW = {
    "type": "object",
    "properties": {"symbol": {"type": "string"}, "close": _NUM_OR_NULL, "pct_change": {"type": "number"}},
    "required": ["symbol", "close", "pct_change"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "date": {"type": "string"},
        "indices": {"type": "array", "items": _ROW},
        "vix": _NUM_OR_NULL,
        "top_movers": {"type": "array", "items": _ROW},
        "headline": {"type": "string"},
        "narrative": {"type": "string"},
    },
    "required": ["date", "indices", "vix", "top_movers", "headline", "narrative"],
    "additionalProperties": False,
}


def summarize(snapshot: dict) -> tuple[dict, llm.CallStats]:
    # The model sees the numbers it needs and nothing about how they were derived.
    visible = {k: v for k, v in snapshot.items()}
    visible["indices"] = [{k: v for k, v in r.items() if k != "pct_basis"} for r in snapshot["indices"]]
    visible["stocks"] = [{k: v for k, v in r.items() if k != "pct_basis"} for r in snapshot["stocks"]]
    return llm.call_json(
        model=CONFIG["models"]["summarizer"],
        effort=CONFIG["models"]["summarizer_effort"],
        system=PROMPT_PATH.read_text(),
        user="Snapshot:\n" + json.dumps(visible, indent=2),
        schema=SCHEMA,
    )
