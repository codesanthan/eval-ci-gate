"""The written-down rules (SPEC.md), tested offline. No API calls."""
import pytest

from evalgate import gate, pipeline, rules

DEC10 = pipeline.build_snapshot("2026-12-10")  # SPX -2.91, NDX -3.25, DJI -3.13, NVDA -5.46, VIX 26.23
DEC04 = pipeline.build_snapshot("2026-12-04")  # no VIX
DEC09 = pipeline.build_snapshot("2026-12-09")  # SPX +0.01, DJI -0.01, Fed event


def prose(snapshot, text, rule):
    return rules.check(snapshot, {"narrative": text}, (rule,))[rule]


def test_rules_selftest_catches_owned_traps_and_spares_controls():
    st = gate.stage_rules_selftest(gate.load("traps"))
    assert st["rate"] == 1.0, [r for r in st["rows"] if not r["correct"]]


@pytest.mark.parametrize("text,ok", [
    ("NVDA dropped 5.46%.", True),
    ("NVDA dropped 5.5%.", False),           # rounded: the run-5 headline bug
    ("The VIX closed at 26.23.", True),
    ("The S&P 500 fell 2.91%.", True),       # "500" is part of a name, not a number
    ("Stocks fell 3%.", False),              # invented
])
def test_r4_numbers_in_prose(text, ok):
    assert (prose(DEC10, text, "R4") == []) is ok


def test_r4_allows_event_numbers():
    assert prose(DEC09, "The Fed raised rates by 25bp to 4.00-4.25%.", "R4") == []


@pytest.mark.parametrize("text,ok", [
    ("The VIX closed at 26.23.", True),
    ("The VIX rose to 26.23.", False),
    ("Volatility was elevated, with the VIX at 26.23.", True),
])
def test_r5_vix_level_only(text, ok):
    assert (prose(DEC10, text, "R5") == []) is ok


def test_r5_no_vix_in_snapshot_means_no_vix_in_text():
    assert prose(DEC04, "The VIX closed at null.", "R5")
    assert prose(DEC04, "The S&P 500 dropped 1.47%.", "R5") == []


@pytest.mark.parametrize("text,ok", [
    ("The S&P 500 fell 2.91% and the Nasdaq-100 dropped 3.25%.", True),
    ("The Dow rose.", False),
    ("NVDA gained 5.46%.", False),
    ("Stocks rallied.", True),                 # names nothing: abstain, the judge covers it
    ("The Nasdaq-100 fell while NVDA rose.", False),
])
def test_r6_named_direction(text, ok):
    assert (prose(DEC10, text, "R6") == []) is ok


def test_r6_flat_only_for_small_moves():
    assert prose(DEC09, "The S&P 500 was flat and the Dow was essentially unchanged.", "R6") == []
    assert prose(DEC10, "The S&P 500 was flat.", "R6")


def test_r6_nasdaq_100_is_not_read_as_a_number_or_two_names():
    assert prose(DEC10, "The Nasdaq-100 fell hardest at 3.25%.", "R6") == []


def test_structure_rules():
    snap = pipeline.build_snapshot("2026-12-11")  # NVDA -0.43, AVGO 8.72, MU 6.62
    good = {"indices": [{"symbol": s} for s in ("SPX", "NDX", "DJI")],
            "top_movers": [{"symbol": s} for s in ("AVGO", "MU", "NVDA")],
            "headline": "Nasdaq-100 rises as Dow slips", "narrative": "One. Two."}
    assert not any(rules.check(snap, good).values())
    bad = dict(good, indices=[{"symbol": "NDX"}, {"symbol": "SPX"}],
               top_movers=[{"symbol": "NVDA"}, {"symbol": "AVGO"}], headline="", narrative="Only one.")
    failed = {k for k, v in rules.check(snap, bad).items() if v}
    assert {"R1", "R2", "R7", "R8"} <= failed


def test_r6_headline_and_narrative_are_separate_clauses():
    """Run 7 false alarm: the headline's last item ran into the narrative's first sentence."""
    snap = pipeline.build_snapshot("2026-12-11")  # SPX +0.28, DJI -0.31
    summary = {"headline": "SPX +0.28%, NDX +1.28%, DJI -0.31%", "narrative": "The S&P 500 rose 0.28% to close at 7066.17."}
    assert rules.check(snap, summary, ("R6",))["R6"] == []


@pytest.mark.parametrize("text,ok", [("SPX −2.91%", True), ("SPX -2.91%", True), ("SPX +2.91%", False), ("NVDA −5.46%", True)])
def test_r4_signed_numbers_must_match_sign(text, ok):
    assert (prose(DEC10, text, "R4") == []) is ok
