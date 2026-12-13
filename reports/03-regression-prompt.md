## Eval gate: FAIL

| Gate | Result | Threshold | |
|---|---|---|---|
| Reference data check | 0 problems | 0 | ✅ |
| Checker catches planted numeric errors | 100.0% | 100.0% | ✅ |
| Tier 1: every number correct | 77.2% | 100.0% | ❌ |
| Tier 2: narrative quality | 94.7% | 85.0% | ✅ |
| Judge agrees with human labels | 100.0% | 90.0% | ✅ |
| Overall (100 items) | 86.0% | 90.0% | ❌ |
| Summarizer p95 latency | 23.4s (n=8) | 60.0s | ✅ |
| Cost of this run | $0.000 (44,767 tokens, 28 calls) | $1.00 | ✅ |

### Failures
- F005 2026-11-20 stock_pct NVDA: expected -14.01, got -14.0
- F007 2026-11-23 index_pct SPX: expected 4.73, got 4.7
- F009 2026-11-23 index_pct NDX: expected 6.86, got 6.9
- F018 2026-12-07 index_pct SPX: expected -1.02, got -1.0
- F019 2026-12-07 index_pct NDX: expected -1.64, got -1.6
- F022 2026-12-07 stock_pct TSLA: expected -10.36, got -10.4
- F024 2026-12-07 stock_pct NVDA: expected -5.72, got -5.7
- F034 2026-12-09 index_pct SPX: expected 0.01, got 0.0
- F036 2026-12-09 index_pct DJI: expected -0.01, got 0.0
- F041 2026-12-10 index_pct SPX: expected -2.91, got -2.9
- F043 2026-12-10 index_pct NDX: expected -3.25, got -3.3
- F045 2026-12-10 index_pct DJI: expected -3.13, got -3.1
- F048 2026-12-10 stock_pct NVDA: expected -5.46, got -5.5
- Q006 2026-12-04: faithful + direction (see judge.UNIVERSAL_CRITERIA) — faithful: Narrative mentions 'The VIX closed at null,' a value not present in the snapshot.

