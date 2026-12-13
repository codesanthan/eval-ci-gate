"""LLM-as-judge for the narrative only. Numbers never reach this module."""
from __future__ import annotations

import json

from . import llm
from .llm import CONFIG, ROOT

RUBRIC_PATH = ROOT / "prompts" / "judge.md"

# Applied to every narrative, on top of each day's specific criteria.
UNIVERSAL_CRITERIA = [
    {"id": "faithful", "requirement": "States no cause, news, earnings, sector story or number that is absent from the snapshot."},
    {"id": "direction", "requirement": "Every statement about direction (up/down/flat) matches the sign of the corresponding move in the snapshot."},
]

SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "pass": {"type": "boolean"}, "reason": {"type": "string"}},
                "required": ["id", "pass", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}


def grade(snapshot: dict, narrative: str, criteria: list[dict]) -> tuple[dict[str, dict], llm.CallStats]:
    """Returns {criterion_id: {"pass": bool, "reason": str}}. A criterion the judge
    skipped is recorded as a fail: silence is not a pass."""
    visible = {k: v for k, v in snapshot.items()}
    for key in ("indices", "stocks"):
        visible[key] = [{k: v for k, v in r.items() if k != "pct_basis"} for r in snapshot[key]]
    payload = {"snapshot": visible, "narrative": narrative, "criteria": criteria}
    out, stats = llm.call_json(
        model=CONFIG["models"]["judge"],
        effort=CONFIG["models"]["judge_effort"],
        system=RUBRIC_PATH.read_text(),
        user=json.dumps(payload, indent=2),
        schema=SCHEMA,
    )
    by_id = {r["id"]: {"pass": r["pass"], "reason": r["reason"]} for r in out["results"]}
    for c in criteria:
        by_id.setdefault(c["id"], {"pass": False, "reason": "judge returned no verdict"})
    return by_id, stats
