# Regressions the gate caught during the build

Five runs, in order. Full reports are in `reports/`. All runs used NVIDIA Nemotron (`nvidia/nemotron-3-ultra-550b-a55b`) as both summarizer and judge, on the NVIDIA API Catalog free tier ($0.00, about 44K tokens and 28 calls per full run).

| # | Change | Result | Caught by | Report |
|---|---|---|---|---|
| 1 | First baseline, original prompt | **FAIL**: Tier 2 78.9% | LLM judge | `01-baseline.md` |
| 2 | Prompt says what the data doesn't contain | PASS | n/a | `02-prompt-fix.md` |
| 3 | Deliberate: "round every percentage to one decimal place" | **FAIL**: Tier 1 77.2% | number checker | `03-regression-prompt.md` |
| 4 | Deliberate: pipeline uses a stale prior close | **FAIL**: blocked at preflight, $0 | reference check | `04-regression-stale-prior-close.md` |
| 5 | Both reverted, VIX edge case fixed | PASS, 100% on every gate | n/a | `05-after-revert.md` |

## 1. The baseline failed, and v1 would have shipped it

The first real run got every number right (Tier 1 100%). But in 3 of 8 summaries the model wrote that the VIX "rose". The snapshot only contains the VIX closing level, so the direction was made up. It also called NVDA "the largest single-stock move of the session" (it's one of a few tracked names) and said the VIX "reflects heightened market uncertainty".

**Overall score: 96%.** v1's single "accuracy ≥ 90%" gate would have passed this build. The tiered gate failed it at Tier 2 (78.9% vs 85%).

Fix: the prompt now lists what the snapshot does *not* tell the model (no prior VIX, no sectors, not the whole market).

## 3. A plausible prompt edit that changes numbers

```diff
+ - For readability, round every percentage to one decimal place.
```

This is the kind of edit that sounds like a UX improvement in review. Tier 1 dropped to 77.2% (13 wrong numbers), which blocked the merge:

- **Partial compliance.** The model rounded some numbers and not others (NVDA −14.01 → −14.0, but other values left alone), so a reviewer spot-checking two numbers could miss it.
- **Direction lost.** DJI −0.01% became 0.0: a down day became flat.

This run also exposed a bug in the fix from run 2. On 12/04, which has no VIX, the model wrote "the VIX closed at null", and the judge flagged it. Run 2 passed only because the model happened not to do it that time. The prompt now says to omit the VIX when there isn't one. Lesson: one passing run of a stochastic system is a sample, not a proof.

## 4. The Nov 16 bug class, caught before any model call

```diff
- PRIOR_CLOSE_SESSIONS_BACK = 1
+ PRIOR_CLOSE_SESSIONS_BACK = 2
```

This reproduces the production incident: % moves computed against the wrong prior close. The reference check compares every computed % against the verified source and blocked the run in **0.1 seconds, with no model calls and $0 spent**:

```
2026-12-08 SPX: pipeline says -0.55% (computed vs 2026-12-04 close), verified source says +0.48%
2026-12-11 SPX: pipeline says -2.64% (computed vs 2026-12-09 close), verified source says +0.28%
```

The model eval would have caught this too, but more slowly and at a cost. The cheap check runs first.

**A limit worth stating:** the check can only catch a stale reference where both closes exist in the data. On 11/23, the stale reference date (11/19) isn't in the dataset, so the pipeline falls back to the source % and the bug is invisible there.

## A mistake of mine the design now prevents

After run 4, I reverted the pipeline within the same second as the edit, with the same file size. Python's bytecode cache keys on mtime and size, so the next two local runs silently kept the stale pipeline. The judge calibration then "failed" two good control narratives. The judge was right: it was grading them against corrupted snapshots.

CI can't hit this (fresh checkout every run), but calibration could still be run locally on bad data. `calibrate` now refuses to run unless the reference check passes.

## Judge calibration

3 runs over 12 labeled narratives (9 bad, 3 good controls): **100% agreement, 12/12 verdicts identical across runs.** See `reports/calibration.md`.

Caveat: these traps were written to be clear-cut, and the judge is the same model as the summarizer. 100% here shows the judge isn't broken. It doesn't show the judge is sharp on borderline cases. Next steps: add ambiguous cases, and test a judge from a different model family.
