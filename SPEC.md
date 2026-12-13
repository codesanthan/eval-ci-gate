# SPEC: what "correct" means for a close summary

A checker can only verify rules someone has written down. Before this file, the rules for a correct summary were spread across the summarizer prompt, the judge rubric and the code, and no one could say which of them were enforced. This file lists every rule, what enforces it, and who decides when it's wrong.

**Owner:** the repo owner decides every rule here. A change to this file is a product decision, not a code cleanup, and needs the same review as a prompt change.

## How each rule is enforced

- **code:** a deterministic check in `src/evalgate/`. It's free, gives the same answer every run, and must pass 100%.
- **judge:** the LLM judge (`prompts/judge.md`). Used only where a rule needs judgment.
- **both:** code decides the cases it can parse. Where it can't, it abstains and the judge decides. A code rule that guesses would make the gate flaky in a new way.

Every code rule must catch its planted bad case and stay silent on the good controls (`rules_selftest`, run in the free preflight).

## Numbers

| ID | Rule | Why | Enforced by |
|---|---|---|---|
| N1 | Every % move in the input matches the verified source. | The Nov 16 incident: a correct calculation against the wrong prior close. | code: `pipeline.reference_check` (stage 0) |
| N2 | Every number in the structured output equals the snapshot, within the source's precision. | One wrong number *was* the incident. | code: `checks.check_fact` (Tier 1) |
| R4 | Every number written in the headline or narrative is in the snapshot exactly as given: no rounding, no ranges, no derived numbers. A written sign must match. | Run 5 passed every gate while its headline said "NVDA slides 14%" for −14.01%. No stage read the headline. | code: `rules.R4` |

## Structure

| ID | Rule | Enforced by |
|---|---|---|
| R1 | `indices` lists every index in the snapshot, in snapshot order. | code |
| R2 | `top_movers` lists every tracked stock, largest absolute move first. | code |
| R7 | The headline is 1 to 14 words. | code |
| R8 | The narrative is 2 to 4 sentences. | code |

## What the data can't support

| ID | Rule | Why | Enforced by |
|---|---|---|---|
| R3 | No placeholder text (null, None, N/A) in the headline or narrative. | "The VIX closed at null" shipped in run 3 and again in run 6, despite a prompt rule against it. | code |
| R5 | The VIX has a level and no direction. If the snapshot has no VIX, the text doesn't mention it. | There's no prior VIX in the data, so any direction is invented. Run 1 did this in 3 of 8 summaries. | code |
| R6 | A direction word about a named index or stock matches the sign of its move. "Flat" only for moves within ±0.25%. | Direction was the incident's real-world harm: a down day reported as up. | both: code for named instruments, judge for unnamed claims ("stocks rallied") |
| J1 | No cause, news, earnings, sector or sentiment claim that isn't in the snapshot. | The snapshot has no news. A plausible invented reason is the hardest error for a reader to spot. | judge: `faithful` |
| J2 | The stocks are tracked names, not the market. Never call one the session's biggest mover. | Only a handful of names are tracked. | judge |

## What mattered that day

| ID | Rule | Enforced by |
|---|---|---|
| J3 | Each day's narrative covers its day-specific points (`golden/qualitative.jsonl`), such as the Fed's 25bp hike on 12/09. | judge |

## Conflicts this file found

Writing the rules down surfaced places where two parts of the system disagreed:

1. **Golden item Q007 contradicted the summarizer prompt.** Q007 asked the narrative to call TSLA "the largest single-stock move", and the prompt forbids exactly that (J2). The prompt was right, because only a few names are tracked. Q007 now reads "the largest move among the tracked names."
2. **The judge was checking numbers.** The rubric said "stating a figure that IS in the snapshot is allowed", which made the judge an unreliable number checker. R4 now owns numbers in prose, and the rubric tells the judge to ignore figures.
3. **Nothing checked the headline.** Tier 1 read the structured fields, and the judge read only the narrative. The headline, the line most people read, was ungraded. R4 now checks it in code, and the judge grades headline and narrative together.

## Not enforced, on purpose

- **Readability.** Once R4 required exact numbers, the model's headlines became lists of figures ("SPX −2.91%, NDX −3.25%, DJI −3.13%; NVDA −5.46%"). That's accurate and dull. Whether a headline is engaging is a product call, not a correctness rule, so no check enforces it.
- **Formal verification.** These rules are simple enough that plain code checks them completely. Proof tools would add cost without catching anything more.
