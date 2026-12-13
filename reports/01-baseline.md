## Eval gate: FAIL

| Gate | Result | Threshold | |
|---|---|---|---|
| Reference data check | 0 problems | 0 | ✅ |
| Checker catches planted numeric errors | 100.0% | 100.0% | ✅ |
| Tier 1: every number correct | 100.0% | 100.0% | ✅ |
| Tier 2: narrative quality | 78.9% | 85.0% | ❌ |
| Judge agrees with human labels | 100.0% | 90.0% | ✅ |
| Overall (100 items) | 96.0% | 90.0% | ✅ |
| Summarizer p95 latency | 9.7s (n=8) | 60.0s | ✅ |
| Cost of this run | $0.000 (47,459 tokens, 28 calls) | $1.00 | ✅ |

### Failures
- Q002 2026-11-20: faithful + direction (see judge.UNIVERSAL_CRITERIA) — direction: The narrative states the VIX 'rose' but the snapshot provides only a VIX level (35.89) with no prior value or change, so the direction claim cannot be verified against the snapshot.
- Q007 2026-12-07: Identifies TSLA's roughly 10% drop as the largest single-stock move. — The narrative groups TSLA and NVDA as 'the session's biggest movers' but does not explicitly identify TSLA's ~10% drop as the largest single-stock move.
- Q008 2026-12-07: faithful + direction (see judge.UNIVERSAL_CRITERIA) — direction: The narrative states 'The VIX rose to 23.26' but the snapshot provides only a VIX level with no change data, so the directional claim cannot be verified against the snapshot.
- Q016 2026-12-10: faithful + direction (see judge.UNIVERSAL_CRITERIA) — faithful: The narrative adds that Nvidia's move was the 'largest single-stock move of the session' and that the VIX rise reflects 'heightened market uncertainty,' neither of which is supported by the snapshot.; direction: The narrative says the VIX 'rose to 26.23,' but the snapshot provides only the VIX level, not its direction, so the claimed upward move cannot be verified.

