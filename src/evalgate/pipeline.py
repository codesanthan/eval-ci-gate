"""Data pipeline: turns verified closes into the snapshot the summarizer sees.

Design decision: the model never does arithmetic. Every % move is computed here,
in code, and handed to the model as a finished number. The model's job is to
report and describe, not to calculate.

This module also holds the upstream *reference check*. The Nov 16 incident was a
bad prior-close reference, which is a data bug, not a model bug. An eval on the
model's output catches the symptom. This check catches the cause, before any
model call is made, for free.
"""
from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLOSES_PATH = ROOT / "data" / "closes.json"

# NYSE full-day closures inside the dataset's window.
HOLIDAYS = {dt.date(2026, 11, 26), dt.date(2026, 12, 25)}

# How many sessions back the pipeline looks for the prior close.
# 1 is correct. Setting it to 2 reproduces the stale-reference class of bug
# behind the Nov 16 incident (see REGRESSIONS.md).
PRIOR_CLOSE_SESSIONS_BACK = 1

# Max allowed gap, in percentage points, between a % move the pipeline computed
# and the verified % move from the source.
REFERENCE_TOLERANCE_PP = Decimal("0.05")


def load_closes() -> dict:
    return json.loads(CLOSES_PATH.read_text())["days"]


def prior_session(day: dt.date, sessions_back: int = 1) -> dt.date:
    d = day
    for _ in range(sessions_back):
        d -= dt.timedelta(days=1)
        while d.weekday() >= 5 or d in HOLIDAYS:
            d -= dt.timedelta(days=1)
    return d


def _close(days: dict, date: str, symbol: str) -> Decimal | None:
    day = days.get(date)
    if not day:
        return None
    rec = day["indices"].get(symbol) or day["stocks"].get(symbol)
    if not rec or "close" not in rec:
        return None
    return Decimal(rec["close"])


def _pct(days: dict, date: str, symbol: str, rec: dict) -> tuple[Decimal, str]:
    """% move for one symbol. Computed from closes when both are available
    (this is what production does), otherwise the source's verified % is used."""
    ref_date = prior_session(dt.date.fromisoformat(date), PRIOR_CLOSE_SESSIONS_BACK).isoformat()
    close = Decimal(rec["close"]) if "close" in rec else None
    prior = _close(days, ref_date, symbol)
    if close is not None and prior is not None:
        pct = ((close / prior) - 1) * 100
        return pct.quantize(Decimal("0.01")), f"computed vs {ref_date} close"
    return Decimal(rec["pct"]), "source"


def build_snapshot(date: str, days: dict | None = None) -> dict:
    days = days or load_closes()
    day = days[date]

    def rows(group: dict) -> list[dict]:
        out = []
        for sym, rec in group.items():
            pct, how = _pct(days, date, sym, rec)
            row = {"symbol": sym, "pct_change": float(pct), "pct_basis": how}
            if "close" in rec:
                row["close"] = float(Decimal(rec["close"]))
            out.append(row)
        return out

    snap = {
        "date": date,
        "indices": rows(day["indices"]),
        "stocks": rows(day["stocks"]),
        "events": list(day.get("events", [])),
    }
    if "vix" in day:
        snap["vix"] = float(Decimal(day["vix"]))
    return snap


def reference_check(days: dict | None = None) -> list[str]:
    """Compare every % move in every snapshot against the verified source %.

    Returns a list of problems. Empty list means the reference data is sound.
    Runs in milliseconds, costs nothing, and runs before any model call.
    """
    days = days or load_closes()
    problems = []
    for date in sorted(days):
        snap = build_snapshot(date, days)
        source = {**days[date]["indices"], **days[date]["stocks"]}
        for row in snap["indices"] + snap["stocks"]:
            want = Decimal(source[row["symbol"]]["pct"])
            got = Decimal(str(row["pct_change"]))
            if abs(got - want) > REFERENCE_TOLERANCE_PP:
                problems.append(
                    f"{date} {row['symbol']}: pipeline says {got:+}% ({row['pct_basis']}), "
                    f"verified source says {want:+}%"
                )
    return problems
