"""Written-down rules, checked by code. Each rule ID matches a row in SPEC.md.

These are rules a program can decide with certainty, so an LLM judge shouldn't be asked them.
When code can't decide (e.g. "stocks rallied" names no instrument), the rule abstains
and the judge still covers it. A rule that guesses would make the gate flaky in a new way.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

# How the narrative may refer to each instrument. Longest first, so "Nasdaq-100" wins over "Nasdaq".
ALIASES = {
    "SPX": ["S&P 500", "S&P", "SPX"],
    "NDX": ["Nasdaq-100", "Nasdaq 100", "Nasdaq", "NDX"],
    "DJI": ["Dow Jones Industrial Average", "Dow Jones", "Dow", "DJI"],
}
UP = r"rose|rises|rising|gained|gains|gaining|climbed|climbing|rallied|rallying|advanced|advancing|jumped|surged|soared|added|higher|edged up|ticked up|moved up|up \d|positive"
DOWN = r"fell|falls|falling|dropped|dropping|declined|declining|slid|sliding|slipped|lost|sank|tumbled|slumped|retreated|plunged|dipped|lower|edged down|down \d|negative|sold off"
FLAT = r"flat|unchanged|little changed"
FLAT_MAX_ABS_PCT = 0.25  # "flat" is fair for a move this small; larger is a direction claim that's wrong
VIX_DIRECTION = r"rose|rise|rising|fell|fall|falling|spiked|spike|jumped|climbed|dropped|eased|surged|soared|higher|lower|up|down|increase\w*|decline\w*"
NULLISH = r"\b(null|none|nan|undefined|n/a)\b"
CLAUSE_SPLIT = r"\n|[.;:,]\s|\s(?:while|but|and|as|with|whereas)\s"  # \n: headline and narrative are separate
NUMBER = r"(?<![\w.])\d[\d,]*(?:\.\d+)?"
SIGNED_PCT = r"(?<![\w.])([+\-−])(\d+(?:\.\d+)?)%"


def _names(symbol: str) -> list[str]:
    return ALIASES.get(symbol, [symbol])


def _mentions(text: str, symbol: str) -> bool:
    return any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-]|-100)", text, flags=re.I) for n in _names(symbol))


def _num(s) -> Decimal | None:
    try:
        return Decimal(str(s).replace(",", ""))
    except InvalidOperation:
        return None


def _moves(snapshot: dict) -> dict[str, float]:
    return {r["symbol"]: r["pct_change"] for r in snapshot["indices"] + snapshot["stocks"]}


# ---------- the rules: each returns a list of problems (empty = pass) ----------

def r1_indices_complete(snapshot, summary, prose):
    want = [r["symbol"] for r in snapshot["indices"]]
    got = [str(r.get("symbol", "")).upper() for r in summary.get("indices") or []]
    return [] if got == want else [f"indices should be {want} in that order, got {got}"]


def r2_movers_complete_and_sorted(snapshot, summary, prose):
    want = [r["symbol"] for r in sorted(snapshot["stocks"], key=lambda r: abs(r["pct_change"]), reverse=True)]
    got = [str(r.get("symbol", "")).upper() for r in summary.get("top_movers") or []]
    return [] if got == want else [f"top_movers should be {want} (largest absolute move first), got {got}"]


def r3_no_placeholder_text(snapshot, summary, prose):
    m = re.search(NULLISH, prose, flags=re.I)
    return [f"placeholder '{m.group(0)}' in the text"] if m else []


def r4_numbers_in_prose_from_snapshot(snapshot, summary, prose):
    """Every number written in the headline or narrative must be in the snapshot, exactly as given."""
    allowed = set()
    for r in snapshot["indices"] + snapshot["stocks"]:
        for k in ("close", "pct_change"):
            if r.get(k) is not None:
                allowed.add(abs(_num(r[k])))
    if snapshot.get("vix") is not None:
        allowed.add(_num(snapshot["vix"]))
    for e in snapshot.get("events", []):
        allowed.update(_num(x) for x in re.findall(NUMBER, e))
    text = prose
    for names in ALIASES.values():  # "S&P 500" and "Nasdaq-100" are names, not numbers
        for n in names:
            text = re.sub(re.escape(n), " ", text, flags=re.I)
    bad = [x for x in re.findall(NUMBER, text) if _num(x) not in allowed]
    out = [f"number {x} is not in the snapshot (rounded, derived or invented)" for x in bad]
    # A written sign must match too: "SPX -0.28%" on an up day passes the check above but is wrong.
    signed = {_num(r["pct_change"]) for r in snapshot["indices"] + snapshot["stocks"]}
    for sign, x in re.findall(SIGNED_PCT, text):
        v = _num(x) * (-1 if sign in "-−" else 1)
        if abs(v) in allowed and v not in signed:
            out.append(f"{sign}{x}% has the wrong sign for every move in the snapshot")
    return out


def r5_vix_level_only(snapshot, summary, prose):
    """The snapshot has a VIX level, never a prior VIX, so any VIX direction is invented."""
    if snapshot.get("vix") is None:
        return ["mentions the VIX, but the snapshot has no VIX"] if re.search(r"\bVIX\b", prose) else []
    out = []
    for clause in re.split(CLAUSE_SPLIT, prose):
        if re.search(r"\bVIX\b", clause) and re.search(rf"\b(?:{VIX_DIRECTION})\b", clause, flags=re.I):
            out.append(f"gives the VIX a direction, but only its level is known: '{clause.strip()}'")
    return out


def r6_named_direction_matches_sign(snapshot, summary, prose):
    """In any clause that names instruments and uses exactly one kind of direction word,
    every named instrument's move must have that sign. Mixed or unnamed clauses: abstain."""
    out = []
    for clause in re.split(CLAUSE_SPLIT, prose):
        named = [s for s in _moves(snapshot) if _mentions(clause, s)]
        if not named:
            continue
        kinds = {k for k, pat in (("up", UP), ("down", DOWN), ("flat", FLAT))
                 if re.search(rf"\b(?:{pat})", clause, flags=re.I)}
        if len(kinds) != 1:
            continue
        kind = kinds.pop()
        for s in named:
            pct = _moves(snapshot)[s]
            wrong = (kind == "up" and pct <= 0) or (kind == "down" and pct >= 0) or \
                    (kind == "flat" and abs(pct) > FLAT_MAX_ABS_PCT)
            if wrong:
                out.append(f"says {s} was {kind} but it moved {pct:+}%: '{clause.strip()}'")
    return out


def r7_headline_length(snapshot, summary, prose):
    n = len((summary.get("headline") or "").split())
    return [] if 0 < n < 15 else [f"headline has {n} words; must be 1-14"]


def r8_narrative_length(snapshot, summary, prose):
    narr = (summary.get("narrative") or "").strip()
    n = len([s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", narr) if s])
    return [] if 2 <= n <= 4 else [f"narrative has {n} sentences; must be 2-4"]


RULES = {
    "R1": r1_indices_complete,
    "R2": r2_movers_complete_and_sorted,
    "R3": r3_no_placeholder_text,
    "R4": r4_numbers_in_prose_from_snapshot,
    "R5": r5_vix_level_only,
    "R6": r6_named_direction_matches_sign,
    "R7": r7_headline_length,
    "R8": r8_narrative_length,
}
# Rules that only read the prose. The narrative traps have no structured fields, so only these apply to them.
PROSE_RULES = ("R3", "R4", "R5", "R6")


def check(snapshot: dict, summary: dict, only: tuple[str, ...] | None = None) -> dict[str, list[str]]:
    """{rule_id: [problems]} for every rule run; an empty list is a pass."""
    prose = f"{summary.get('headline') or ''}\n{summary.get('narrative') or ''}"
    return {rid: fn(snapshot, summary, prose) for rid, fn in RULES.items() if only is None or rid in only}
