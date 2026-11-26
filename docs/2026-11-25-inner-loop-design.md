# Inner loop design (Step 5): proposal

Status: **built, not yet run against a real task** (2026-11-26). The driver, gates, evidence, budgets and run-page view are in the code and covered by tests with a fake Copilot. Still open: the prototype on 3 Patroni tasks (section 9), the transcript parser for `files_read_before_first_edit`, and the UI precision/coverage view. It answers the open questions in the
design document, Part 1.6, and lists what Step 6 has to build. Decisions that are yours to make are
marked **Decision**.

## 1. What the inner loop has to do

One factory run on one task ends with two things: a **patch** and a **verdict** (ready or not ready,
with a reason). The rules it must respect (doc 1.6):

- same 30-minute wall-clock limit as the baseline
- nothing it writes may contain hidden tests, their names or output, or the real fix
- the evidence it leaves must say **why** a run failed, not only that it did

The score is still the hidden tests. The verdict never changes the score; it is what the factory
*claims*, so we can measure precision (of the patches it calls ready, how many are right) and coverage.

## 2. Main design choice: a scripted driver, not a hopeful prompt

If we only tell Copilot "follow the kit skills", we cannot tell whether it did, and the evidence is
whatever the model chooses to write. Instead a small **driver script** owned by the harness runs the
steps in order, calls Copilot for the thinking parts, and runs the kit's checks itself. Gates are
measured by the script, not self-reported by the model.

The driver lives in the harness repo, is mounted read-only next to the kit, and is not part of the kit
(so the improver cannot rewrite the rules of the loop, only the knowledge the agent uses).

## 3. The steps

All inside the one run container, one shared time budget (30 min) with a budget per phase.

| Phase | Who | What | Budget |
|---|---|---|---|
| 0. Prepare | script | Make a scratch folder outside `/testbed`; record the base commit; read `kit/INDEX.md` into the prompt | seconds |
| 1. Implement | Copilot call 1 | Prompt = issue + "use the kit; load only what you need; follow `skill.reproduce`; write a failing test first, fix, run nearby tests; write your root cause in `scratch/root_cause.md`" | 18 min |
| 2. Measure | script | Run the gates (section 4) on what the agent left in `/testbed` | 1 min |
| 3. Review | Copilot call 2, fresh context | Sees **only** the issue, the diff, the test output and the root cause. Writes `scratch/review.json`: approve or reject, with reasons | 4 min |
| 4. Repair (up to 2 rounds) | Copilot call 3/4, then script | Only if a gate failed or the reviewer rejected. Prompt = the failed gates and the review text. Then repeat phases 2 and 3 | 7 min total |
| 5. Verdict | script | Compute `verdict.json` and `evidence.json` (section 6) | seconds |
| 6. Patch | script | Same as today: `git add -A`, diff, write `patch_raw.diff` | seconds |

A phase that runs out of time is skipped and recorded; the run still ends with a patch and a verdict
(`ready: false, reason: timeout in <phase>`).

## 4. The ready rule

Each gate is computed by the driver. `ready` is true only if G1, G2, G3, G5 and G6 hold.

| Gate | Test | How it is measured |
|---|---|---|
| G1 reproduce | A test the agent added failed **before** its source change and passes **after** | Driver copies the agent's changed test files, reverts source files (not tests) in a temp copy, runs the new tests, expects failure; then runs them on the final tree, expects pass |
| G2 nearby tests | Tests of the changed modules and their callers pass | `check.nearby-tests` exits 0 |
| G3 source only | Diff touches only `patroni/`, `tests/`, `docs/`, `features/` | `check.source-only` exits 0 |
| G4 lint (advisory) | No new flake8 findings | `check.lint`; recorded, does not block |
| G5 review | Second agent approves | `review.json` says approve |
| G6 root cause | A non-empty root-cause statement exists | `root_cause.md` has at least one sentence |

Escape hatch: if the agent declares the bug cannot be reproduced in a unit test (needs a real
database), G1 is replaced by `ready_basis: "reasoned"`. Such runs can still be ready, but they are
labelled, so we can report precision separately for "proven" and "reasoned" ready verdicts.

**Decision:** keep the five blocking gates as above, or make G1 advisory too? I recommend blocking: it is
the habit the factory is supposed to teach.

## 5. Scorers recorded on every factory run

All computed by the harness from files, never by asking the model.

| Scorer | Meaning | Computed from |
|---|---|---|
| `repro_failed_before` / `repro_passed_after` | G1 halves | driver |
| `nearby_tests_run` / `nearby_tests_pass` | G2 | driver |
| `source_only` | G3 | driver |
| `lint_clean` | G4 | driver |
| `reviewer_objected` | G5 failed at least once | `review.json` |
| `repair_rounds` | 0, 1 or 2 | driver |
| `first_failed_gate` | first gate that failed in round 0 | driver |
| `files_read_before_first_edit` | shallow-work signal (probe D) | transcript parser |
| `kit_items_loaded` | which kit files the agent read | transcript parser: reads under `/kit/` |
| `ready_but_failed` | said ready, hidden tests said no | harness, **after** grading, from the boolean `resolved` only |

## 6. What the improver receives

One file per run, `evidence.json`, plus the run's scratch files. It never contains grader logs.

```
{
  "run_id", "task_id", "cluster_id", "kit_version",
  "problem_statement",                 # agent-visible text
  "verdict": {"ready", "reason", "ready_basis"},
  "gates": {"G1": "pass|fail|na", ... "first_failed_gate": "G1"},
  "repair_rounds": 1,
  "review": {"approved": false, "reasons": ["..."]},
  "root_cause": "...",
  "test_output_tail": "...",           # the driver's own test runs (G1, G2), last 60 lines
  "patch_summary": {"files": [...], "lines_added": 12, "lines_removed": 3},
  "kit_items_loaded": ["companion/patroni.md"],
  "scorers": {...},
  "cost": {"minutes", "credits", "tokens"},
  "resolved": true|false               # the only value derived from the answer key
}
```

Excluded on purpose: the eval log, the hidden test names or output, the real fix, the `test_patch`.
`evidence_for(cluster, up_to)` reads only these files, and still raises if it is pointed at `answer-key/`.

## 7. Human failure notes

**Decision:** I recommend **not** requiring them in the main experiment. They are the strongest signal,
but they cost reviewer time on every failure and they make the learning gain harder to credit to the
factory. Plan: run without notes first. Keep an optional `human_note` field on `evidence.json`; if it is
ever used, report those results separately.

## 8. What Step 6 must build

1. `driver/driver.sh` (or Python) in the harness repo, mounted read-only at `/driver`.
2. Kit mount read-only at `/kit` at a recorded commit; record `kit_version` and check it matches.
3. Gate runner (G1 to G4) and `verdict.json` / `evidence.json` writers.
4. Transcript parser for `files_read_before_first_edit` and `kit_items_loaded`.
5. A per-call credit cap (the factory makes 2 to 6 Copilot calls, so the single `--max-ai-credits`
   becomes a per-call cap plus a run total).
6. `create_run` accepts `configuration=factory` (today it refuses).
7. UI: run page shows gates, reviewer text, repair rounds and the verdict; Experiment page shows
   precision and coverage.

## 9. Prototype plan (before Step 6 is final)

Decision (yours): the prototype runs on **Patroni**, not on sqllineage. The driver is then tested on the
same kind of code the experiment uses.

Risk to manage: Patroni's 21 tasks are also the benchmark. If we tune the driver by watching how it does on
a task, that task's factory score is no longer a fair test. Rules to keep it honest:

1. Use only 3 Patroni tasks. Prefer the two that are already excluded for infrastructure faults
   (patroni-3310 and patroni-3370 repetition 1, if you confirm the exclusion) plus one more.
2. Prototype runs use stage `learning_dev`. They never count toward any metric.
3. Tune only the mechanics (gates fire correctly, phase budgets, cost). Never tune the prompts or the
   ready rule on whether the hidden tests passed; use the known-bad and known-good patches instead.
4. After the prototype, freeze the driver and record its hash in `protocol.yaml`. In the main experiment
   the 3 prototype tasks are still run fresh; report their results separately as "seen during
   prototyping", so they can be left out of the headline numbers if needed.
5. Keep the 18 sqllineage tasks as a spare practice set if a gate needs more testing.

Steps:

1. Run the driver by hand in the images of the 3 chosen Patroni tasks.
2. Check each gate fires correctly on a known-bad patch and a known-good one.
3. Check the whole loop fits in 30 minutes and measure its credit cost.
4. Adjust phase budgets, then freeze the driver and record its hash in `protocol.yaml`.

Cost estimate: a baseline run is about 13 credits (about $0.13). A factory run makes 2 to 6 calls
(implement, review, and up to two repair rounds each followed by a review), so expect about 30 to 80
credits per run. Set the spending cap after these first measured runs.

## 10. Decisions needed from you

1. Approve the scripted-driver approach (section 2).
2. Block on G1, or make it advisory (section 4).
3. Human notes: not in the main experiment (section 7).
4. Phase time budgets (section 3), to be tuned during the prototype.
