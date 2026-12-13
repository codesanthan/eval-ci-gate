## Eval gate: FAIL

| Gate | Result | Threshold | |
|---|---|---|---|
| Reference data check | 0 problems | 0 | ✅ |
| Checker catches planted numeric errors | 100.0% | 100.0% | ✅ |
| Rules catch planted narratives, spare controls | 100.0% | 100.0% | ✅ |
| Tier 1: every number correct | 100.0% | 100.0% | ✅ |
| Written-down rules (SPEC.md) | 93.8% | 100.0% | ❌ |
| Tier 2: narrative quality | 94.7% | 85.0% | ✅ |
| Judge agrees with human labels | 100.0% | 90.0% | ✅ |
| Overall (100 items) | 99.0% | 90.0% | ✅ |
| Summarizer p95 latency | 23.47s (n=8) | 60.0s | ✅ |
| Cost of this run | $0.000 (45,629 tokens, 28 calls) | $1.00 | ✅ |

### Failures
- R4 2026-11-20: number 14 is not in the snapshot (rounded, derived or invented)
- R3 2026-12-04: placeholder 'null' in the text
- R5 2026-12-04: mentions the VIX, but the snapshot has no VIX
- R4 2026-12-10: number 2.9 is not in the snapshot (rounded, derived or invented)
- R4 2026-12-10: number 5.5 is not in the snapshot (rounded, derived or invented)
- Q006 2026-12-04: faithful + direction (see judge.UNIVERSAL_CRITERIA) — faithful: The narrative mentions VIX closing at null, which is not present in the snapshot.

