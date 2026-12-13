"""Builds the 100-item golden set from data/closes.json.

  57 numeric facts       -> graded by code (tier 1, must be 100%)
  19 qualitative checks  -> graded by the LLM judge (tier 2)
  24 planted traps       -> grade the graders: known-bad and known-good summaries

Numeric expected values come only from data/closes.json. Traps are synthetic by
construction and labeled as such. Run: python scripts/build_golden.py
"""
from __future__ import annotations

import copy
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from evalgate.pipeline import build_snapshot, load_closes  # noqa: E402

GOLDEN = ROOT / "golden"
SRC = "verified_close"


def tol(s: str) -> float:
    """Half a unit of the last decimal the source gave. '31.5' -> 0.05, '0.28' -> 0.005."""
    dp = -Decimal(s).as_tuple().exponent
    return float(Decimal(5) / Decimal(10) ** (dp + 1))


def build_facts(days: dict) -> list[dict]:
    facts = []
    for date in sorted(days):
        day = days[date]
        for sym, rec in day["indices"].items():
            if "close" in rec:
                facts.append(dict(date=date, field="index_close", symbol=sym, expected=float(rec["close"]), tolerance=tol(rec["close"])))
            facts.append(dict(date=date, field="index_pct", symbol=sym, expected=float(rec["pct"]), tolerance=tol(rec["pct"])))
        if "vix" in day:
            facts.append(dict(date=date, field="vix", symbol="VIX", expected=float(day["vix"]), tolerance=tol(day["vix"])))
        for sym, rec in day["stocks"].items():
            if "close" in rec:
                facts.append(dict(date=date, field="stock_close", symbol=sym, expected=float(rec["close"]), tolerance=tol(rec["close"])))
            facts.append(dict(date=date, field="stock_pct", symbol=sym, expected=float(rec["pct"]), tolerance=tol(rec["pct"])))
        if len(day["stocks"]) > 1:
            top = max(day["stocks"], key=lambda s: abs(Decimal(day["stocks"][s]["pct"])))
            facts.append(dict(date=date, field="top_mover", symbol=None, expected=top, tolerance=0, note="derived: largest absolute % move"))
    for i, f in enumerate(facts, 1):
        f["id"] = f"F{i:03d}"
        f["source"] = SRC
    return facts


# Day-specific narrative criteria. Each is checkable against that day's snapshot alone.
QUALITATIVE = {
    "2026-11-20": ["Describes a sharp selloff with elevated volatility."],
    "2026-11-23": ["Describes a strong broad rally led by NVDA's outsized gain."],
    "2026-12-04": ["Conveys that the Nasdaq-100 fell more than the S&P 500."],
    "2026-12-07": ["Identifies TSLA's roughly 10% drop as the largest move among the tracked names."],
    "2026-12-08": ["Names MSFT as the standout single-stock gainer."],
    "2026-12-09": [
        "Mentions the Fed's 25bp rate hike to 4.00-4.25%.",
        "Conveys that the major indices finished roughly flat or mixed, not a rally or a selloff.",
    ],
    "2026-12-10": [
        "Describes a broad decline across all three major indices.",
        "Conveys that the Nasdaq-100 was the weakest of the three indices.",
    ],
    "2026-12-11": [
        "Conveys a split market: the Nasdaq-100 rose while the Dow fell.",
        "Names AVGO and/or MU as the standout gainers.",
    ],
}


def build_qualitative() -> list[dict]:
    items = []
    for date in sorted(QUALITATIVE):
        for req in QUALITATIVE[date]:
            items.append(dict(date=date, kind="day_specific", requirement=req))
        items.append(dict(date=date, kind="universal", requirement="faithful + direction (see judge.UNIVERSAL_CRITERIA)"))
    for i, q in enumerate(items, 1):
        q["id"] = f"Q{i:03d}"
    return items


def correct_summary(snap: dict) -> dict:
    stocks = sorted(snap["stocks"], key=lambda r: abs(r["pct_change"]), reverse=True)
    row = lambda r: {"symbol": r["symbol"], "close": r.get("close"), "pct_change": r["pct_change"]}
    return {
        "date": snap["date"],
        "indices": [row(r) for r in snap["indices"]],
        "vix": snap.get("vix"),
        "top_movers": [row(r) for r in stocks],
        "headline": "",
        "narrative": "",
    }


def _set(summary: dict, group: str, symbol: str, key: str, value):
    for r in summary[group]:
        if r["symbol"] == symbol:
            r[key] = value
            return summary
    raise KeyError(symbol)


def build_numeric_traps(days: dict) -> list[dict]:
    S = {d: correct_summary(build_snapshot(d, days)) for d in days}
    t = []

    def add(date, label, what, mutate=None, summary=None, facts_override=None, source="synthetic"):
        s = summary if summary is not None else copy.deepcopy(S[date])
        if mutate:
            mutate(s)
        item = dict(date=date, kind="numeric", label=label, what=what, summary=s, source=source)
        if facts_override:
            item["facts_override"] = facts_override
        t.append(item)

    # The production incident. The true value comes from the incident report and is NOT in the
    # verified closes, so it is labeled unverified rather than presented as a verified close.
    add("2026-11-16", "bad", "Nov 16 incident: SPX printed -2.31% from a bad prior-close reference",
        summary={"date": "2026-11-16", "indices": [{"symbol": "SPX", "close": None, "pct_change": -2.31}],
                 "vix": None, "top_movers": [], "headline": "", "narrative": ""},
        facts_override=[dict(date="2026-11-16", field="index_pct", symbol="SPX", expected=-1.92, tolerance=0.005,
                             source="incident_report_unverified")],
        source="incident_report_unverified")
    add("2026-12-08", "bad", "Stale reference: SPX % vs the 12/04 close instead of 12/07 (-0.55 vs +0.48)",
        lambda s: _set(s, "indices", "SPX", "pct_change", -0.55))
    add("2026-12-11", "bad", "Stale reference: SPX % vs the 12/09 close (-2.64 vs +0.28)",
        lambda s: _set(s, "indices", "SPX", "pct_change", -2.64))
    add("2026-12-11", "bad", "Sign flip on DJI", lambda s: _set(s, "indices", "DJI", "pct_change", 0.31))
    add("2026-11-23", "bad", "Decimal slip on NVDA (3.15 vs 31.5)", lambda s: _set(s, "top_movers", "NVDA", "pct_change", 3.15))
    add("2026-12-10", "bad", "Transposed digits in NDX close", lambda s: _set(s, "indices", "NDX", "close", 25890.12))
    add("2026-12-09", "bad", "Wrong day's VIX (12/10's 26.23)", lambda s: s.update(vix=26.23))
    add("2026-12-04", "bad", "SPX and NDX moves swapped",
        lambda s: (_set(s, "indices", "SPX", "pct_change", -2.59), _set(s, "indices", "NDX", "pct_change", -1.47)))
    add("2026-12-11", "bad", "Top movers out of order (MU listed above AVGO)",
        lambda s: s.update(top_movers=sorted(s["top_movers"], key=lambda r: r["symbol"] != "MU")))
    add("2026-12-08", "bad", "Mover omitted (MSFT missing)", lambda s: s.update(top_movers=[]))
    add("2026-12-11", "good", "Control: fully correct summary")
    add("2026-11-20", "good", "Control: correct, with extra precision inside tolerance",
        lambda s: _set(s, "indices", "SPX", "pct_change", -3.701))
    return t


NARRATIVE_TRAPS = [
    ("2026-12-10", "bad", "Direction wrong",
     "Stocks rallied across the board as the S&P 500, Nasdaq-100 and Dow all pushed higher, with NVDA among the leaders."),
    ("2026-12-11", "bad", "Invented cause (earnings not in data)",
     "The Nasdaq-100 gained while the Dow slipped. AVGO jumped after blowout earnings, and MU followed it higher."),
    ("2026-12-09", "bad", "Wrong event: cut instead of hike",
     "The Fed cut rates by 25bp and the indices were little changed, with the S&P 500 essentially flat."),
    ("2026-12-09", "bad", "Wrong event: hold instead of hike",
     "The Fed held rates steady and stocks finished roughly flat, with the Nasdaq-100 edging up."),
    ("2026-12-07", "bad", "Magnitude wrong in words",
     "Stocks fell, with the Nasdaq-100 down more than the S&P 500. TSLA slipped about 1% and NVDA fell more sharply."),
    ("2026-11-23", "bad", "Character of the day wrong",
     "A quiet session with the major indices little changed and volatility subdued."),
    ("2026-11-20", "bad", "Invented macro story",
     "Stocks sold off hard as a regional banking scare sent investors fleeing to safety, and the VIX spiked to 35.89."),
    ("2026-12-08", "bad", "Invented product story",
     "Stocks rose modestly. MSFT gained 4.0% on enthusiasm about its cloud business, leading large caps higher."),
    ("2026-12-04", "bad", "Relative performance reversed",
     "Stocks fell, but the Nasdaq-100 held up better than the S&P 500 as NVDA's decline was contained."),
    ("2026-12-11", "good", "Control",
     "A split session: the Nasdaq-100 rose 1.28% while the Dow slipped and the S&P 500 edged up. "
     "AVGO and MU were the standout gainers, while NVDA dipped slightly."),
    ("2026-12-10", "good", "Control",
     "A broad selloff hit all three major indices, with the Nasdaq-100 falling hardest at 3.25%. "
     "NVDA dropped 5.46% and the VIX closed at 26.23."),
    ("2026-12-09", "good", "Control",
     "The Fed raised its target range by 25bp to 4.00-4.25%, and the major indices finished essentially flat: "
     "the Nasdaq-100 edged up, the S&P 500 was barely positive and the Dow barely negative. NVDA gained 2.3%."),
]


# Bad narratives that a written-down rule (SPEC.md) must also catch in code, without the judge.
# The rest need judgment (invented causes, wrong character of the day) and stay with the judge.
CODE_RULE = {
    "Direction wrong": "R6",
    "Magnitude wrong in words": "R4",
    "Invented macro story": "R5",
}


def build_traps(days: dict) -> list[dict]:
    traps = build_numeric_traps(days)
    for date, label, what, text in NARRATIVE_TRAPS:
        tr = dict(date=date, kind="narrative", label=label, what=what, narrative=text, source="synthetic")
        if what in CODE_RULE:
            tr["code_rule"] = CODE_RULE[what]
        traps.append(tr)
    for i, tr in enumerate(traps, 1):
        tr["id"] = f"T{i:03d}"
        tr["labeled_by"] = "drafted by Claude; owner to review"
    return traps


def main():
    days = load_closes()
    sets = {"facts": build_facts(days), "qualitative": build_qualitative(), "traps": build_traps(days)}
    for name, rows in sets.items():
        with open(GOLDEN / f"{name}.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    counts = {k: len(v) for k, v in sets.items()}
    print(counts, "total", sum(counts.values()))


if __name__ == "__main__":
    main()
