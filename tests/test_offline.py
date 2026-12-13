"""Free tests: no API calls. These run on every push before the paid eval."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from evalgate import checks, gate, pipeline

ROOT = Path(__file__).resolve().parents[1]


def test_golden_set_is_exactly_100_items():
    n = sum(len(gate.load(k)) for k in ("facts", "qualitative", "traps"))
    assert n == 100


def test_every_expected_number_traces_to_source_or_is_labeled():
    """Acceptance criterion: never invent a market number."""
    raw = json.loads((ROOT / "data" / "closes.json").read_text())["days"]
    source_values = set()
    for day in raw.values():
        if "vix" in day:
            source_values.add(Decimal(day["vix"]))
        for rec in list(day["indices"].values()) + list(day["stocks"].values()):
            source_values.update(Decimal(v) for k, v in rec.items() if k in ("close", "pct"))
    for f in gate.load("facts"):
        assert f["source"] == "verified_close"
        if f["field"] != "top_mover":
            assert Decimal(str(f["expected"])) in source_values, f
    for t in gate.load("traps"):
        assert t["source"] in ("synthetic", "incident_report_unverified"), t


def test_reference_check_clean_on_verified_data():
    assert pipeline.reference_check() == []


def test_reference_check_catches_stale_prior_close(monkeypatch):
    """The Nov 16 bug class: % computed against the wrong prior close."""
    monkeypatch.setattr(pipeline, "PRIOR_CLOSE_SESSIONS_BACK", 2)
    problems = pipeline.reference_check()
    assert any("2026-12-08 SPX" in p for p in problems)


def test_checker_catches_every_planted_numeric_error():
    st = gate.stage_checker_selftest(gate.load("traps"), gate.load("facts"))
    assert st["rate"] == 1.0, [r for r in st["rows"] if not r["correct"]]


@pytest.mark.parametrize("got,ok", [(-1.92, True), (-1.924, True), (-1.926, False), (-2.31, False), (None, False)])
def test_tolerance(got, ok):
    fact = {"field": "index_pct", "symbol": "SPX", "expected": -1.92, "tolerance": 0.005}
    summary = {"indices": [{"symbol": "SPX", "pct_change": got}]}
    assert checks.check_fact(summary, fact)[0] is ok


def test_missing_symbol_fails_not_skips():
    fact = {"field": "stock_pct", "symbol": "MSFT", "expected": 4.0, "tolerance": 0.05}
    assert checks.check_fact({"top_movers": []}, fact)[0] is False


def test_model_json_is_extracted_and_validated():
    from evalgate import llm
    from evalgate.judge import SCHEMA

    text = '<think>hmm</think>\n```json\n{"results": [{"id": "x", "pass": true, "reason": "ok"}]}\n```'
    assert llm._validate(llm._extract_json(text), SCHEMA)["results"][0]["pass"] is True
    with pytest.raises(ValueError):
        llm._validate({"results": [{"id": "x", "pass": "yes", "reason": "ok"}]}, SCHEMA)


def test_summary_schema_rejects_missing_numbers():
    from evalgate import llm
    from evalgate.summarizer import SCHEMA

    with pytest.raises(ValueError):
        llm._validate({"date": "d", "indices": [{"symbol": "SPX", "pct_change": "0.28"}], "vix": None,
                       "top_movers": [], "headline": "", "narrative": ""}, SCHEMA)
