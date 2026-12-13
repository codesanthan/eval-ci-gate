"""Deterministic grading of every number. No model involved: a number is right or it isn't."""
from __future__ import annotations


def _find(rows: list[dict], symbol: str) -> dict | None:
    for r in rows or []:
        if str(r.get("symbol", "")).upper() == symbol:
            return r
    return None


def actual_value(summary: dict, fact: dict):
    f, sym = fact["field"], fact.get("symbol")
    if f == "vix":
        return summary.get("vix")
    if f == "top_mover":
        movers = summary.get("top_movers") or []
        return movers[0].get("symbol") if movers else None
    rows = summary.get("indices") if f.startswith("index_") else summary.get("top_movers")
    row = _find(rows, sym)
    if row is None:
        return None
    return row.get("close") if f.endswith("_close") else row.get("pct_change")


def check_fact(summary: dict, fact: dict) -> tuple[bool, object]:
    got = actual_value(summary, fact)
    want = fact["expected"]
    if got is None:
        return False, got
    if isinstance(want, str):
        return str(got).upper() == want.upper(), got
    try:
        return abs(float(got) - float(want)) <= fact["tolerance"] + 1e-9, got
    except (TypeError, ValueError):
        return False, got
