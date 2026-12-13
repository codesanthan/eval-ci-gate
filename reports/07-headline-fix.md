## Eval gate: FAIL

| Gate | Result | Threshold | |
|---|---|---|---|
| Reference data check | 0 problems | 0 | ✅ |
| Checker catches planted numeric errors | 100.0% | 100.0% | ✅ |
| Rules catch planted narratives, spare controls | 100.0% | 100.0% | ✅ |
| Tier 1: every number correct | 100.0% | 100.0% | ✅ |
| Written-down rules (SPEC.md) | 96.9% | 100.0% | ❌ |
| Tier 2: narrative quality | 100.0% | 85.0% | ✅ |
| Judge agrees with human labels | 100.0% | 90.0% | ✅ |
| Overall (100 items) | 100.0% | 90.0% | ✅ |
| Summarizer p95 latency | 8.1s (n=8) | 60.0s | ✅ |
| Cost of this run | $0.000 (47,229 tokens, 28 calls) | $1.00 | ✅ |

### Failures
- R4 2026-12-10: number 2.9 is not in the snapshot (rounded, derived or invented)
- R4 2026-12-10: number 3.3 is not in the snapshot (rounded, derived or invented)
- R6 2026-12-11: says DJI was up but it moved -0.31%: 'DJI -0.31%
The S&P 500 rose 0.28% to close at 7066.17'

