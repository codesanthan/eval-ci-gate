# Regressions the gate caught during the build

Ten runs, in order. Full reports are in `reports/`. All runs used NVIDIA Nemotron (`nvidia/nemotron-3-ultra-550b-a55b`) as both summarizer and judge, on the NVIDIA API Catalog free tier ($0.00, about 44K tokens and 28 calls per full run).

| # | Change | Result | Caught by | Report |
|---|---|---|---|---|
| 1 | First baseline, original prompt | **FAIL**: Tier 2 78.9% | LLM judge | `01-baseline.md` |
| 2 | Prompt says what the data doesn't contain | PASS | n/a | `02-prompt-fix.md` |
| 3 | Deliberate: "round every percentage to one decimal place" | **FAIL**: Tier 1 77.2% | number checker | `03-regression-prompt.md` |
| 4 | Deliberate: pipeline uses a stale prior close | **FAIL**: blocked at preflight, $0 | reference check | `04-regression-stale-prior-close.md` |
| 5 | Both reverted, VIX edge case fixed | PASS, 100% on every gate | n/a | `05-after-revert.md` |
| 6 | Rules written down in SPEC.md and checked in code | **FAIL**: rules 93.8% | code rules R3, R4, R5 | `06-rules-added.md` |
| 7 | Prompt: headline numbers must be exact | **FAIL**: rules 96.9% | R4 (plus one false alarm of mine, R6) | `07-headline-fix.md` |
| 8 | Same, repeated | **FAIL**: rules 98.4% | R4 | `08-headline-fix-repeat.md` |
| 9 | Prompt: no ranges in the headline | PASS, 100% on every gate | n/a | `09-range-fix.md` |
| 10 | Same, repeated | PASS, 100% on every gate | n/a | `10-range-fix-repeat.md` |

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

## 6–10. Writing the rules down found what a passing gate missed

Run 5 scored 100% on every gate. I then wrote down what "correct" means ([SPEC.md](SPEC.md)) and moved every rule that code can decide out of the LLM judge and into deterministic checks. Replayed over run 5's saved output, the new rules failed it:

```
2026-11-20 headline: "SPX drops 3.7% as NVDA slides 14%"          NVDA was -14.01%
2026-12-10 headline: "Major indices fall over 2.9% as NVDA drops 5.5%"   NVDA was -5.46%
```

The headline is the line most people read, and no stage was checking it. Tier 1 read only the structured fields, and the judge saw only the narrative. That's the Nov 16 class of error (a printed number that doesn't match the source), shipping on a 100% green build.

**Run 6** (live, rules on, prompt unchanged) failed on the same rounding, and on something worse. On 12/04, which has no VIX, the narrative said **"the VIX closed at null"** again, despite the prompt fix from run 3. The judge flagged it, but Tier 2 still scored 94.7% against an 85% bar. **The old gate would have passed run 6.** Under the new gate, code rules R3 and R5 block it on every run.

**Runs 7–8:** after a prompt fix for exact headline numbers, the model found a new way to round: "Major indexes fall 2.9% to 3.3%". It failed both times, so this was consistent behavior, not noise. **Runs 9–10:** after banning ranges, both runs passed every gate.

**One false alarm of mine.** In run 7, rule R6 joined the headline's last item ("DJI -0.31%") to the narrative's first sentence ("The S&P 500 rose…") and reported the Dow as up. The rule self-test missed it because its good controls are narrative-only. Fixed, with a test for the headline/narrative boundary. A deterministic rule can still be wrong; it's just wrong the same way every time, so one failure message was enough to find it.

**The cost.** Exact numbers made the headlines read like tickers ("SPX −2.91%, NDX −3.25%, DJI −3.13%; NVDA −5.46%"). That's a product trade-off, recorded in SPEC.md under "Not enforced, on purpose".

**What moved from judge to code:** numbers in prose, the VIX rule, placeholders, structure, and direction words about named instruments. The judge still makes 8 calls per run, because it grades each day in a single call. The change is in what it's asked: only the rules that need judgment, now on headline and narrative together.

## A mistake of mine the design now prevents

After run 4, I reverted the pipeline within the same second as the edit, with the same file size. Python's bytecode cache keys on mtime and size, so the next two local runs silently kept the stale pipeline. The judge calibration then "failed" two good control narratives. The judge was right: it was grading them against corrupted snapshots.

CI can't hit this (fresh checkout every run), but calibration could still be run locally on bad data. `calibrate` now refuses to run unless the reference check passes.

## Judge calibration

3 runs over 12 labeled narratives (9 bad, 3 good controls): **100% agreement, 12/12 verdicts identical across runs.** See `reports/calibration.md`.

Caveat: these traps were written to be clear-cut, and the judge is the same model as the summarizer. 100% here shows the judge isn't broken. It doesn't show the judge is sharp on borderline cases. Next steps: add ambiguous cases, and test a judge from a different model family.
