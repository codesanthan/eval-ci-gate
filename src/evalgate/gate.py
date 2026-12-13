"""The CI gate. Cheapest checks first; stop before spending money if they fail.

  Stage 0  reference check on input data      code    free
  Stage 1  checker + rules self-test on traps  code    free
  Stage 2  run the summarizer on 8 sessions    model
  Stage 3  tier 1: every number                code    free
  Stage 3b written-down rules (SPEC.md)        code    free
  Stage 4  tier 2: narrative quality           judge
  Stage 5  judge self-test on planted traps    judge

Usage:
  python -m evalgate.gate run          # full gate, exits 1 on any failure
  python -m evalgate.gate preflight    # stages 0-1 only, no API calls
  python -m evalgate.gate calibrate    # judge stability: grade the planted narratives 3x
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import checks, pipeline, rules
from .llm import CONFIG, ROOT, CallStats

GOLDEN = ROOT / "golden"
REPORTS = ROOT / "reports"
T = CONFIG["thresholds"]


def load(name: str) -> list[dict]:
    return [json.loads(l) for l in (GOLDEN / f"{name}.jsonl").read_text().splitlines() if l.strip()]


def facts_by_date(facts: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for f in facts:
        out.setdefault(f["date"], []).append(f)
    return out


def p95(xs: list[float]) -> float:
    s = sorted(xs)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)] if s else 0.0


# ---------- stages ----------

def stage_reference() -> dict:
    problems = pipeline.reference_check()
    return {"passed": not problems, "problems": problems}


def stage_checker_selftest(traps: list[dict], facts: list[dict]) -> dict:
    by_date = facts_by_date(facts)
    rows = []
    for tr in (t for t in traps if t["kind"] == "numeric"):
        day_facts = tr.get("facts_override") or by_date.get(tr["date"], [])
        failed = [f["id"] if "id" in f else f["field"] for f in day_facts if not checks.check_fact(tr["summary"], f)[0]]
        flagged = bool(failed)
        rows.append({"id": tr["id"], "what": tr["what"], "label": tr["label"], "flagged": flagged,
                     "correct": flagged == (tr["label"] == "bad")})
    rate = sum(r["correct"] for r in rows) / len(rows)
    return {"rows": rows, "rate": rate, "passed": rate >= T["checker_trap_catch"]}


def stage_rules_selftest(traps: list[dict]) -> dict:
    """Each rule must fire on the planted narrative it owns, and no rule may fire on a good control.
    A rule that false-alarms on good text would make the gate flaky in a new way."""
    rows = []
    for tr in (t for t in traps if t["kind"] == "narrative" and (t.get("code_rule") or t["label"] == "good")):
        hits = {k: v for k, v in rules.check(pipeline.build_snapshot(tr["date"]), {"narrative": tr["narrative"]},
                                             rules.PROSE_RULES).items() if v}
        want = tr.get("code_rule")
        correct = (want in hits) if want else not hits
        rows.append({"id": tr["id"], "what": tr["what"], "label": tr["label"], "expected_rule": want,
                     "fired": sorted(hits), "correct": correct})
    rate = sum(r["correct"] for r in rows) / len(rows)
    return {"rows": rows, "rate": rate, "passed": rate >= T["rules_selftest"]}


def _criteria_for(date: str, qual: list[dict]) -> tuple[list[dict], list[dict]]:
    from .judge import UNIVERSAL_CRITERIA
    day_items = [q for q in qual if q["date"] == date and q["kind"] == "day_specific"]
    crit = [{"id": q["id"], "requirement": q["requirement"]} for q in day_items] + UNIVERSAL_CRITERIA
    return crit, day_items


def run_full(skip_judge_selftest: bool = False) -> int:
    from . import judge, summarizer

    facts, qual, traps = load("facts"), load("qualitative"), load("traps")
    report: dict = {"started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "models": CONFIG["models"], "thresholds": T, "stages": {}}
    calls: list[tuple[str, CallStats]] = []

    ref = stage_reference()
    report["stages"]["reference"] = ref
    selftest = stage_checker_selftest(traps, facts)
    report["stages"]["checker_selftest"] = selftest
    rself = stage_rules_selftest(traps)
    report["stages"]["rules_selftest"] = rself
    if not (ref["passed"] and selftest["passed"] and rself["passed"]):
        report["blocked_at"] = "preflight"
        return finish(report, calls)

    days = sorted(pipeline.load_closes())
    snaps = {d: pipeline.build_snapshot(d) for d in days}
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = dict(zip(days, ex.map(lambda d: summarizer.summarize(snaps[d]), days)))
    summaries = {d: r[0] for d, r in results.items()}
    calls += [("summarizer", r[1]) for r in results.values()]

    # Tier 1: numbers, by code.
    fact_rows = []
    for f in facts:
        ok, got = checks.check_fact(summaries[f["date"]], f)
        fact_rows.append({"id": f["id"], "date": f["date"], "field": f["field"], "symbol": f["symbol"],
                          "expected": f["expected"], "got": got, "pass": ok})
    t1 = sum(r["pass"] for r in fact_rows) / len(fact_rows)

    # Written-down rules (SPEC.md), by code: one row per day per rule.
    rule_rows = []
    for d in days:
        for rid, problems in rules.check(snaps[d], summaries[d]).items():
            rule_rows.append({"date": d, "rule": rid, "pass": not problems, "problems": problems})
    tr = sum(r["pass"] for r in rule_rows) / len(rule_rows)

    # Tier 2: headline + narrative, by judge.
    def grade_day(d):
        crit, _ = _criteria_for(d, qual)
        return judge.grade(snaps[d], judge.text_of(summaries[d]), crit)

    with ThreadPoolExecutor(max_workers=8) as ex:
        verdicts = dict(zip(days, ex.map(grade_day, days)))
    calls += [("judge", v[1]) for v in verdicts.values()]
    qual_rows = []
    for q in qual:
        v = verdicts[q["date"]][0]
        if q["kind"] == "day_specific":
            ok, why = v[q["id"]]["pass"], v[q["id"]]["reason"]
        else:
            ok = v["faithful"]["pass"] and v["direction"]["pass"]
            why = "; ".join(f"{k}: {v[k]['reason']}" for k in ("faithful", "direction") if not v[k]["pass"]) or "ok"
        qual_rows.append({"id": q["id"], "date": q["date"], "requirement": q["requirement"], "pass": ok, "reason": why})
    t2 = sum(r["pass"] for r in qual_rows) / len(qual_rows)

    # Stage 5: does the judge agree with human labels on planted narratives?
    judge_rows = []
    if not skip_judge_selftest:
        narr = [t for t in traps if t["kind"] == "narrative"]
        with ThreadPoolExecutor(max_workers=8) as ex:
            graded = list(ex.map(lambda t: judge.grade(snaps[t["date"]], t["narrative"], _criteria_for(t["date"], qual)[0]), narr))
        calls += [("judge_selftest", g[1]) for g in graded]
        for t, (v, _) in zip(narr, graded):
            flagged = not all(x["pass"] for x in v.values())
            judge_rows.append({"id": t["id"], "what": t["what"], "label": t["label"], "flagged": flagged,
                               "correct": flagged == (t["label"] == "bad"),
                               "failed_criteria": [k for k, x in v.items() if not x["pass"]]})
    agree = sum(r["correct"] for r in judge_rows) / len(judge_rows) if judge_rows else None

    correct_total = (sum(r["pass"] for r in fact_rows) + sum(r["pass"] for r in qual_rows)
                     + sum(r["correct"] for r in selftest["rows"]) + sum(r["correct"] for r in judge_rows))
    total = len(fact_rows) + len(qual_rows) + len(selftest["rows"]) + len(judge_rows)

    report["summaries"] = summaries
    report["stages"].update({
        "tier1_numeric": {"rate": t1, "passed": t1 >= T["tier1_numeric"], "rows": fact_rows},
        "rules": {"rate": tr, "passed": tr >= T["rules"], "rows": rule_rows},
        "tier2_qualitative": {"rate": t2, "passed": t2 >= T["tier2_qualitative"], "rows": qual_rows},
        "judge_selftest": {"rate": agree, "passed": agree is None or agree >= T["judge_agreement"], "rows": judge_rows},
    })
    report["overall_accuracy"] = {"rate": correct_total / total, "items": total,
                                  "passed": correct_total / total >= T["overall_accuracy"]}
    return finish(report, calls)


def finish(report: dict, calls: list[tuple[str, CallStats]]) -> int:
    lat = [c.seconds for k, c in calls if k == "summarizer"]
    cost = sum(c.cost_usd for _, c in calls)
    report["latency"] = {"summarizer_p95_s": round(p95(lat), 2), "samples": len(lat),
                         "passed": p95(lat) <= T["p95_latency_s"]}
    report["cost"] = {"usd": round(cost, 4), "calls": len(calls),
                      "tokens": sum(c.input_tokens + c.output_tokens for _, c in calls), "passed": cost <= T["max_cost_usd"],
                      "by_stage": {k: round(sum(c.cost_usd for kk, c in calls if kk == k), 4) for k in {k for k, _ in calls}}}
    gates = {k: v["passed"] for k, v in report["stages"].items()}
    gates.update(latency=report["latency"]["passed"], cost=report["cost"]["passed"])
    if "overall_accuracy" in report:
        gates["overall_accuracy"] = report["overall_accuracy"]["passed"]
    report["gates"] = gates
    report["passed"] = all(gates.values()) and "blocked_at" not in report

    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "latest.json").write_text(json.dumps(report, indent=2, default=str))
    md = render_md(report)
    (REPORTS / "latest.md").write_text(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(md)
    print(md)
    return 0 if report["passed"] else 1


def pct(x):
    return "n/a" if x is None else f"{x:.1%}"


def render_md(r: dict) -> str:
    s = r["stages"]
    out = [f"## Eval gate: {'PASS' if r['passed'] else 'FAIL'}", ""]
    if r.get("blocked_at"):
        out += [f"**Blocked at {r['blocked_at']}** — no model calls made, $0 spent.", ""]
    out += ["| Gate | Result | Threshold | |", "|---|---|---|---|"]

    def line(name, val, thr, ok):
        out.append(f"| {name} | {val} | {thr} | {'✅' if ok else '❌'} |")

    line("Reference data check", f"{len(s['reference']['problems'])} problems", "0", s["reference"]["passed"])
    line("Checker catches planted numeric errors", pct(s["checker_selftest"]["rate"]), pct(T["checker_trap_catch"]), s["checker_selftest"]["passed"])
    line("Rules catch planted narratives, spare controls", pct(s["rules_selftest"]["rate"]), pct(T["rules_selftest"]), s["rules_selftest"]["passed"])
    if "tier1_numeric" in s:
        line("Tier 1: every number correct", pct(s["tier1_numeric"]["rate"]), pct(T["tier1_numeric"]), s["tier1_numeric"]["passed"])
        line("Written-down rules (SPEC.md)", pct(s["rules"]["rate"]), pct(T["rules"]), s["rules"]["passed"])
        line("Tier 2: narrative quality", pct(s["tier2_qualitative"]["rate"]), pct(T["tier2_qualitative"]), s["tier2_qualitative"]["passed"])
        line("Judge agrees with human labels", pct(s["judge_selftest"]["rate"]), pct(T["judge_agreement"]), s["judge_selftest"]["passed"])
        oa = r["overall_accuracy"]
        line(f"Overall ({oa['items']} items)", pct(oa["rate"]), pct(T["overall_accuracy"]), oa["passed"])
        line("Summarizer p95 latency", f"{r['latency']['summarizer_p95_s']}s (n={r['latency']['samples']})", f"{T['p95_latency_s']}s", r["latency"]["passed"])
    line("Cost of this run", f"${r['cost']['usd']:.3f} ({r['cost']['tokens']:,} tokens, {r['cost']['calls']} calls)", f"${T['max_cost_usd']:.2f}", r["cost"]["passed"])
    out.append("")

    fails = []
    for p in s["reference"]["problems"]:
        fails.append(f"- reference: {p}")
    for row in s["checker_selftest"]["rows"]:
        if not row["correct"]:
            fails.append(f"- checker missed {row['id']} ({row['label']}): {row['what']}")
    for row in s["rules_selftest"]["rows"]:
        if not row["correct"]:
            fails.append(f"- rules {'missed' if row['expected_rule'] else 'false alarm on'} {row['id']} ({row['what']}): fired {row['fired']}")
    for row in s.get("tier1_numeric", {}).get("rows", []):
        if not row["pass"]:
            fails.append(f"- {row['id']} {row['date']} {row['field']} {row['symbol'] or ''}: expected {row['expected']}, got {row['got']}")
    for row in s.get("rules", {}).get("rows", []):
        for prob in row["problems"]:
            fails.append(f"- {row['rule']} {row['date']}: {prob}")
    for row in s.get("tier2_qualitative", {}).get("rows", []):
        if not row["pass"]:
            fails.append(f"- {row['id']} {row['date']}: {row['requirement']} — {row['reason']}")
    for row in s.get("judge_selftest", {}).get("rows", []):
        if not row["correct"]:
            fails.append(f"- judge {'missed' if row['label'] == 'bad' else 'false alarm on'} {row['id']}: {row['what']}")
    if fails:
        out += ["### Failures", *fails[:40], ""]
    return "\n".join(out) + "\n"


def calibrate(runs: int) -> int:
    from . import judge
    # Calibrating against corrupted snapshots would blame the judge for a data bug.
    problems = pipeline.reference_check()
    if problems:
        print("Refusing to calibrate: reference check failed.\n" + "\n".join(problems))
        return 1
    qual, traps = load("qualitative"), load("traps")
    narr = [t for t in traps if t["kind"] == "narrative"]
    flags: dict[str, list[bool]] = {t["id"]: [] for t in narr}
    cost = 0.0
    for _ in range(runs):
        with ThreadPoolExecutor(max_workers=8) as ex:
            graded = list(ex.map(lambda t: judge.grade(pipeline.build_snapshot(t["date"]), t["narrative"],
                                                       _criteria_for(t["date"], qual)[0]), narr))
        for t, (v, st) in zip(narr, graded):
            flags[t["id"]].append(not all(x["pass"] for x in v.values()))
            cost += st.cost_usd
    lines = ["## Judge calibration", "", f"{runs} runs over {len(narr)} labeled narratives, ${cost:.3f}", "",
             "| Trap | Label | Flagged in runs | Stable | Agrees with label |", "|---|---|---|---|---|"]
    agree_all = stable_all = 0
    for t in narr:
        f = flags[t["id"]]
        stable = len(set(f)) == 1
        agree = sum(x == (t["label"] == "bad") for x in f)
        stable_all += stable
        agree_all += agree
        lines.append(f"| {t['id']} {t['what']} | {t['label']} | {sum(f)}/{runs} | {'yes' if stable else 'NO'} | {agree}/{runs} |")
    lines += ["", f"Agreement: {agree_all / (runs * len(narr)):.1%}. Stable verdicts: {stable_all}/{len(narr)}.", ""]
    md = "\n".join(lines)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "calibration.md").write_text(md)
    print(md)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "preflight", "calibrate"])
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    if a.cmd == "preflight":
        traps, facts = load("traps"), load("facts")
        report = {"stages": {"reference": stage_reference(), "checker_selftest": stage_checker_selftest(traps, facts),
                             "rules_selftest": stage_rules_selftest(traps)}}
        if not all(v["passed"] for v in report["stages"].values()):
            report["blocked_at"] = "preflight"
        return finish(report, [])
    if a.cmd == "calibrate":
        return calibrate(a.runs)
    return run_full()


if __name__ == "__main__":
    sys.exit(main())
