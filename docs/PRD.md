# Copilot Factory POC: product requirements

Owner: Naveed. Status date: 2026-12-20. Audience: managers, reviewers and new engineers.
Sources: `docs/2026-11-18-progress-and-architecture.md`, `docs/2026-11-24-implementation-plan.md`,
`docs/2026-11-25-inner-loop-design.md`, `experiment/protocol.yaml`, `reports/`.

## 1. In one paragraph

We are testing whether GitHub Copilot, wrapped in a "factory", fixes real software bugs more often than
Copilot alone. The factory gives the agent a notebook of guides and checks (the **kit**), runs its work through
pass-or-fail **gates** and a second reviewing AI, and then learns from the bugs it fails, so the kit improves
over time. Success is measured only by **hidden tests** the agent never sees, on real bugs from the open-source
project Patroni.

## 2. Problem

AI coding agents fix some bugs and miss others, and a patch that looks right is often wrong. Teams can't tell
a good patch from a bad one without running hidden checks, and they don't know whether better process (notes,
checks, review) helps more than a better model. We need evidence, on real bugs, with a fair test.

## 3. Goal and hypothesis

- **Goal:** show, with a controlled experiment, whether a factory (knowledge + checks + review + learning)
  raises the share of bugs fixed correctly, and whether it improves as it learns.
- **Hypothesis:** with the same model, a factory run resolves more bugs than Copilot alone, and a kit built
  from earlier failures resolves more later bugs (a learning curve).
- **Non-goals:** building a product for end users, supporting other agents (a Claude Code arm exists but is
  not part of this experiment), or optimising model choice. One model is pinned for all measured runs.

## 4. Users and stakeholders

| Who | What they need |
|---|---|
| Experiment owner | Run the experiment, trust the numbers, explain the result |
| Engineering managers | A clear answer: does the factory help, at what cost |
| Reviewers | Approve or reject each lesson the improver proposes |
| Engineers extending the factory | A clear kit, prompts and gates they can change safely |

## 5. Scope

**In scope:** the benchmark (SWE-bench-Live, pinned revision: 39 tasks, 21 Patroni and 18 sqllineage;
Patroni is the focus), the baseline arm (Copilot alone), the factory arm, the learning loop, grading with the
official harness, cost and time limits, a web dashboard and a CLI.

**Out of scope:** production use on live tickets, scoping questions or spec approval with a person,
UI/visual proof, other benchmarks until the baseline decision is taken.

## 6. How it works

```
Bug report -> [Plan] -> [Independent tests] -> [Implement] -> [Gates G1-G9] -> [Review] -> up to 2 repairs -> patch + verdict
                                                     ^                                              |
                                             the kit (read-only)                                    v
                                                     ^                              hidden tests give the real score
                                                     |                                              |
                          [Improver writes one lesson] <---- failed runs -------------------------- +
                                  | person approves -> next kit version (v0 -> v1 -> v2 ...)
```

- **Inner loop (one bug):** a fixed driver program runs the steps in order and calls Copilot for the thinking.
  Pass-or-fail gates measure the work: a reproduction test that fails before and passes after (G1), nearby
  tests (G2), only source files changed (G3), style (G4, advisory), reviewer approval (G5), root cause
  written (G6), other places checked (G7), old tests still agree (G8), independent tests pass (G9). The reviewer
  is told to treat the change and the author's notes as claims to verify.
- **Outer loop (across bugs):** when a fix is wrong, an improver AI writes one short, principle-level lesson
  into the kit. A guard rejects anything that leaks task ids, hidden tests or the real fix. A person approves it.
- **Learning run:** all 21 Patroni tasks, oldest first. Each task is tested on the kit built from earlier
  tasks only, before any lesson is written from it, so no task is scored on its own lesson.

## 7. What "the kit" means

The kit is a versioned folder (a git repository, tagged v0, v1 ...) that every run receives read-only at `/kit`.
It is the factory's notebook, like the folder a new engineer gets in the first week:

| Part | Meaning | Who changes it |
|---|---|---|
| `INDEX.md` | Table of contents the agent reads first | Fixed |
| `skills/<name>/SKILL.md` | Short how-to guides: reproduce a bug, choose tests, when a patch is ready, the code-quality standard | Fixed (lessons cannot change them) |
| `companion/` | Good habits for editing any code | Improver may add |
| `knowledge/` | Facts about Patroni (layout, tests, config, the HA loop, slots, REST API) and notes on earlier cases | Improver may add |
| `checks/` | Small scripts: nearby tests, other places that use a name, old tests, source-only, style | Improver may add or edit |
| `profile.env` | Where this repository keeps source, tests and docs | Fixed |

A **kit version** is a snapshot. Each approved lesson makes the next one, and every run records which version
it used, so results can be compared across versions. The skills layout and the reviewer's severity labels follow
Warp's factory format (https://docs.warp.dev/factories/factory-skills); we left out scoping questions and
approvals because a benchmark run has no person to ask.

## 8. Requirements

| # | Requirement |
|---|---|
| R1 | Split the dataset into agent-visible `tasks/` and grader-only `answer-key/`. No route or prompt may return the key. |
| R2 | Run each agent in a container whose git history is stripped, with only its run folder mounted for output. |
| R3 | Grade every patch with the official SWE-bench-Live evaluator on the original task image. |
| R4 | Baseline arm: Copilot alone with a fixed prompt wrapper, same model and time limit. |
| R5 | Factory arm: the driver runs plan, independent tests, implement, gates, review and at most two repairs. |
| R6 | Every run records a verdict (ready or not, with an evidence tier) and an `evidence.json`; the verdict never changes the score. |
| R7 | The kit is mounted read-only at a recorded commit, and each run records the kit version. |
| R8 | The improver may edit only `companion/`, `knowledge/`, `checks/`; a leak guard checks every lesson; a person approves. |
| R9 | Limits: 30 minutes wall clock per run, a credit cap per call and per run (250 credits). A budget or quota message is an error, not a result. |
| R10 | The driver is frozen: its hash is pinned in `experiment/protocol.yaml`, and any change gets a new protocol version. |
| R11 | Dashboard and CLI: tasks, runs, lessons, kit, results and learning curve, readable by a non-technical reader. |

## 9. Success metrics

| Metric | Meaning |
|---|---|
| Resolve rate | Share of tasks whose hidden tests pass, baseline against factory on the same tasks |
| Learning curve | Resolve rate on later tasks as the kit grows |
| Ready precision and coverage | Of the patches called ready, how many are right, and how many right patches were called ready |
| Cost per resolved bug | Credits per fixed bug (credits are inferred at about $0.01 each; GitHub states no rate) |
| Leakage | Zero cases of task ids, hidden tests or the real fix reaching the agent, the kit or a lesson |

Decision thresholds on the baseline resolve rate are recorded in `experiment/protocol.yaml`
(`baseline_resolve_rate_proceed: 0.5`, `baseline_resolve_rate_switch: 0.7`).

## 10. Where we are

- **Baseline (Copilot alone, claude-sonnet-5.5, one run per Patroni task):** 3 of 21 resolved (14%),
  about 273 credits. That is far below the 50% threshold, so there is room for the factory to show a gain.
- **Ceiling:** after the fact, 7 of the 18 failures were labelled as not fixable from the issue text alone
  (5 need a name only the real fix invents, 2 depend on maintainer discussion the agent never sees). That label
  was made after seeing results, so it is reported next to the plain count and never replaces it. A realistic
  ceiling is about 14 of 21.
- **Factory arm:** built and tested. The driver, nine gates, the reviewer with severities, the improver, the
  leak guard, the lesson approval gate and the dashboard are done. The kit follows Warp's skill layout, and
  its pages have plain-language explanations.
- **On the server (8 vCPU, 32 GB, two runs at a time):** the first full factory runs completed on 2026-12-20. One
  patroni-2998 run took about 6 minutes and 98 credits, ran every step (plan, independent tests, implement, nine
  gates, review, two repairs) and was graded by the hidden tests: not resolved. The reviewer rejected it because the
  author dropped the planned fix and patched one consumer instead of the shared place. This task is one of the seven
  labelled as hard to fix from the issue text alone, so it is a test of the machinery, not a measure of the factory.
  An earlier run could not be graded because a deploy step removed a grader package; that is fixed.
- **Not yet done:** measured factory results against the baseline on all tasks, the full learning run, and a
  held-out check on the sqllineage tasks.

## 11. Risks

| Risk | Handling |
|---|---|
| A tuned factory fits the 21 tasks, not bugs in general | Use the sqllineage tasks as a held-out check; report tasks "seen during prototyping" separately |
| Some tasks cannot be fixed from the issue text | Report the labelled split next to the plain count |
| Model or quota changes mid-experiment | One model pinned; a quota message is an error, not a result |
| Leaks of the answer key | Key kept apart, firewall in code, leak guard on lessons, history-stripped images |
| Cost | Per-call and per-run credit caps; one practice task costs about 30 to 110 credits |
| Rule changes mixing results | Frozen driver hash and a protocol version on every run record |

## 12. Open items

- Run the factory on all 14 fixable Patroni tasks and compare with the baseline.
- Decide whether to turn on a sampled lesson-replay check (a lesson must not break tasks that passed before).
- Decide how to remove the repeated method text between prompts, `INDEX.md` and skills, with a measured change.
- Record the model's training cutoff and the real dollar value of a credit (both still unknown).
