# Copilot Factory POC: implementation plan

Date: 2026-11-24. Source: "Copilot Factory POC on Patroni: Architecture, Operations and Experiment Design"
(November 2026), compared against this repository as of today.

Summary: this repo already covers most of Part 2 (the environment) and part of the validation stage.
Everything in Part 1 (the factory: inner loop, kit, improver) and most of Part 3 (experiment design and
metrics) is still to be built.

## 1. What exists today

| Area | Status | Notes |
|---|---|---|
| Runner (FastAPI dashboard, `poc` CLI, services layer) | Built | About 1,200 lines, 4 unit-test files. Only 2 commits; most current work is uncommitted. |
| Dataset split | Done | 39 tasks (21 Patroni, 18 sqllineage). `tasks/` is agent-visible; `answer-key/` is gitignored and read only by `grader.py`. |
| Pinned SWE-bench-Live harness and dataset revision | Done | Recorded in `experiment/protocol.yaml` v0.1 |
| Agent image (task image + Node 22 + Copilot CLI 1.0.114, git history stripped) | Done | `docker/agent.Dockerfile`; checked by `poc verify-image`. `build-all` untested at scale. |
| Grader preflight | Partial | Real fix and empty patch are checked; the third run (real fix again, for flakiness) is missing. All 21 tasks show "ok". |
| Patch extraction (leaves out files the hidden tests touch) | Done | `patch_raw.diff` -> `patch.diff` + `agent_test_changes.diff` |
| Unattended Copilot run, token kept out of argv and logs, usage and credit tracking | Done | `usage.json` + `otel.jsonl` |
| Baseline, 1 run per task | Done | 3 of 21 resolved (14%) with claude-sonnet-5.5, about 273 credits (~$2.73 at the inferred rate) |
| Reports | Ad hoc | CSV and markdown in `reports/`, produced outside the harness |

### Problems found in the existing setup

1. The 30-minute limit is not reliable: the `patroni__patroni-3370` run took 83 minutes and is recorded
   with `timed_out: false`.
2. The model pin does not match: `protocol.yaml` and `config.py` say `claude-sonnet-5`, but the runs used
   `claude-sonnet-5.5`.
3. The host does not match the design doc: a Mac emulating x86 with one worker, against a 16 to 32 core
   Linux host in the doc.
4. The run record is missing most Part 3 fields: `stage`, `configuration`, `repetition`, `kit_version`,
   `image_digest`, `cli_version`, `ready`, `scorers`, `kit_items_loaded`, `excluded`.
5. No network audit yet, and the model's training cutoff is still TODO.

## 2. Step-by-step plan

### Step 0: Housekeeping
- Commit the current work.
- Pin one model everywhere and fill in the training cutoff.
- Bump the protocol to v0.2, since the configuration and record schema will change.

### Step 1: Fix the environment gaps (doc Part 2.9 checklist)
- Make the time limit reliable: kill the container from outside the run, record `timed_out` correctly,
  and re-check the 3370 run.
- Add the third preflight run and mark flaky tasks.
- Record image digests and the git-history check result in a file; the harness refuses to run an image
  without a passing record.
- After each run, scan the transcript for Patroni GitHub URLs and set `excluded` with a reason.
- Decide on the host: a Linux box with parallel workers, or a serial schedule on the Mac.
- Confirm where Copilot CLI loads skills from and that a read-only mount under the home folder works.

### Step 2: Extend the data model (doc Part 3.2)
- Replace `Arm` with `configuration: baseline | factory | learning_factory`.
- Add the missing Run fields and the `Task.preflight` field.
- Add the `Lesson` model.
- One-off migration: map existing runs to `stage=validation, configuration=baseline`.

### Step 3: Finish the validation stage (doc Part 3.3)
- Baseline repetition 2 for all 21 tasks (at 14% so far, well under the 50% threshold).
- Memorization probes A and B in a container with no repository; answers scored against the real fix
  inside the grader process only.
- Probes C (difflib similarity of 0.8 or more) and D (two or fewer files read before the first edit;
  needs a transcript parser).
- Control set: 15 to 20 tasks created after the model's training cutoff. The 18 sqllineage tasks are
  probably too old to count; check their dates.
- Write down the decision against the table in doc Part 3.3.

### Step 4: Create the kit repository and kit v0 (doc Part 1.4)
- Private repository in the Emumba GitHub organization with `skills/ companion/ knowledge/ checks/` and
  an index file.
- Core skills: adapt Warp's MIT-licensed `common-skills` (reproduce the bug as a failing test, choose
  which tests to run, decide when a patch is ready).
- Patroni companion and knowledge pages, built from Patroni's docs and code only: layout, how tests are
  run, leader election, slots, failover, vacuum. No benchmark tasks are used.
- Checks: small scripts, for example "run nearby tests" and "diff touches only source files".
- Tag the result as `v0`.

### Step 5: Decide the inner loop (doc Part 1.6, the main open design item)
- Prototype on practice tasks that are not the 21 benchmark tasks: the sqllineage tasks, or older
  Patroni issues.
- Starting sketch from the doc: understand the issue -> write a failing reproduction test -> fix -> run
  that test and nearby tests -> second agent reviews -> repair at most twice -> verdict.
- Write down the steps, the rule for "ready", the scorers, and the improver's input format.
- Decide whether human failure notes are part of the evidence.

### Step 6: Add the factory configuration to the harness
- Mount the kit read-only at the recorded commit, plus a scratch folder outside `/testbed`.
- Driver prompt or wrapper that runs the inner loop and writes `verdict.json` (ready, reason).
- Parse `kit_items_loaded` and the scorers from the transcript.
- Check that `kit_version` matches the commit actually mounted.
- Same time limit as the baseline.

### Step 7: Task order (changed: clustering removed)
- Clustering was dropped (branch `no-clusters`). The experiment runs all tasks of the focus repo, oldest
  to latest by `created_at` (`dataset.ordered_tasks`).
- The improver is shown the latest failed runs of the earlier tasks (up to 6), not a cluster.
- Clustering is back, but only as a separate run (`poc learn-clusters`, Clusters page). One AI call reads the
  issue texts only and drafts 4 to 7 groups; a person checks them; they are frozen with a hash
  (`experiment/clusters.yaml`). The clustered run starts from kit v0 in its own copy (`kit-clusters`), goes
  through the groups one by one (each oldest first), shows the improver only the failures of the same group,
  numbers its lessons C001, C002 ... in `experiment/lessons-clusters/`, and uses the stage `clustered`. The main
  learning run, its kit, its lessons and its results are not touched. Clustered results are not in the
  Results page or the curve yet.
- The clustered run learns on two levels: a task lesson after a task whose fix was wrong or needed a repair
  (from the failures of its own group so far), and one group lesson after the last task of a group (from all
  of the group), asked for only when at least 2 runs of the group failed or needed a repair, once per group.

### Step 8: Improver, guard and approval gate (doc Parts 1.5 and 3.6)
- `evidence_for(up_to)` as a pluggable function that raises if it touches `answer-key/`.
- Improver skill based on Warp's `update-triage` (oz-for-oss): one principle-level edit, a branch and
  pull request via `gh`, listing the source runs.
- Guard in the harness, before the pull request opens: reject task IDs, issue numbers, hidden test
  names, and any string of 30+ characters copied from the real fix.
- Gate: the harness waits until the pull request is merged (new kit version) or closed (rejected lesson).

### Step 9: Learning-factory orchestrator (doc Part 3.5)
- Strictly sequential. Reuse factory runs while the kit is still v0.
- Learn only after a task has been tested.
- Improver reruns tagged `learning_dev`; they never count toward a metric.
- Resumable after a crash.

### Step 10: Metrics and reports (doc Parts 3.7 and 3.8)
- Deterministic `metrics.py` over run records:
  - resolve rate and per-task pass fraction
  - gain/regression categories: factory vs baseline (structure gain), learning factory vs factory
    (learning gain)
  - precision and coverage
  - attribution labels, learning curve, cost
- One report row per task, lesson list, excluded runs, curve chart.

### Step 11: Acceptance tests (doc Part 3.9)
- The 7 tests from the doc, including no answer-key mount in any container, the guard rejecting
  synthetic leaks, and identical metrics output on rerun.

### Step 12: Run the experiment
- Baseline to 3 repetitions, factory with kit v0 for 2 repetitions (parallel).
- Learning factory in sequence, with pull request reviews.
- Removal checks for each learning gain, then (optional) a run on an isolated set of tasks.
- Set the spending cap after measuring the first factory runs (baseline runs cost about 13 credits
  each; factory runs will cost more).

## 3. Progress log

### Steps 0 and 1 (2026-11-24): code done, partly verified

- Model pinned to `claude-sonnet-5.5` in `config.py`, `.env.example`, `protocol.yaml`; protocol is now v0.2
  and new run records carry `protocol_version: "0.2"`. Training cutoff is still TODO (needs the provider's
  documentation; not guessed).
- Time limit: the 83-minute `patroni-3370` run was the Mac sleeping (clamshell sleep in the power log), not
  a slow agent: the agent's own clock stopped while the lid was shut. The runner now enforces a wall-clock
  limit from the host, runs under `caffeinate -i`, records `host_slept_seconds`, and sets an exclusion
  reason when the host slept. The old 3370 record was not edited; treat it as an infrastructure fault.
- Preflight: `poc preflight` now runs gold, no-op and a repeated gold; the task is `ok`, `flaky` or
  `excluded`, saved to `experiment/preflight.json`. Not yet re-run for the 21 tasks (about 4.5 min each).
- Images: `experiment/images.json` holds digest and isolation result for all 21 images (all pass). A run is
  refused when its image has no passing record or its digest has changed. `poc record-images` refreshes it.
- Network audit: a run is flagged when it used a web fetch/search tool and touched a URL into the upstream
  repo. Re-scanning the existing runs flags only `patroni-3310-r1` (6 `web_fetch` calls on Patroni issues).
  Plain mentions of repo links in debug logs are not flagged.
- Open: Copilot CLI has `--deny-url` / `--excluded-tools`, so web fetches could be blocked instead of
  audited. Not enabled, because it would change the agent's behaviour; decide before the measured runs.
- Not done in Steps 0 and 1: host decision (Mac serial vs Linux), skills mount check, parallel workers.

### Step 2 (2026-11-24): done

- Models follow doc Part 3.2: `Stage` (with `learning_dev`), `Configuration`, `Preflight`; `RunRecord` gains
  `stage`, `configuration`, `repetition` (old `run_number` still loads), `kit_version`,
  `removed_lesson_id`, `cli_version`, `tokens`, `agent_steps`, `files_read_before_first_edit`,
  `kit_items_loaded`, `ready`, `ready_reason`, `scorers`, `excluded`. New `Lesson` model;
  a lesson may only list files under `companion/`, `knowledge/` or `checks/`.
- `Task` gains `preflight`, `underspecified`, `image_digest`. They are
  filled in when a task is read, from `preflight.json`, `images.json` and the human review; the
  task files are unchanged. `test_cmds` is deliberately not on `Task` (it belongs to the answer-key side).
- `arm` (which agent CLI) stays; `configuration` says baseline / factory / learning factory. Starting a
  factory or learning-factory run is refused until the kit mount exists (Step 6).
- `poc migrate-records` moved all 65 existing records to the new schema (stage validation, configuration
  baseline, tokens, agent steps, CLI version from the OTel data). Originals are in
  `runs/_backup_records_0.1/`. `image_digest` and `kit_version` are left empty for old runs, not guessed.
  17 of the 65 are marked excluded; those already had an exclusion reason.
- Still to set per run later: `ready`, `ready_reason`, `scorers` (Step 5/6), `files_read_before_first_edit`
  and `kit_items_loaded` (transcript parser, Steps 3 and 6).

### Step 3 (2026-11-24): done except the control set

- Baseline (claude-sonnet-5.5, 2 counted runs on every task): **8 of 45 resolved = 18%**, under the 50%
  threshold. Four runs failed to start on network timeouts and were rerun; they were never counted as losses.
- Probe C (similarity to the real fix): 1 of 8 resolved runs flagged (`patroni-3045`, 0.865).
- Probe D (two or fewer files read before the first edit): 6 of 8 resolved runs flagged. Treat with care: a
  small, well-specified fix can also be fixed after reading one file.
- Probe A (recall the issue from repo + number): **0 of 21 hits**; every answer was "I do not recall".
- Probe B (file/function from the issue text, no tools, no repo): file hit 18 of 21, function hit 9 of 21.
  The issue text often names the module, so these numbers mean little until compared with the control set.
- Decision so far: **provisional proceed**. The probe comparison needs the control set.
- Blocked: the pinned dataset ends on 2025-09-02, so no task in it is newer than the model's training
  cutoff. A control set needs the model's real training cutoff plus a newer SWE-bench-Live revision or
  SWE-rebench V2 tasks.
- Commands: `poc validation-status`, `poc run-missing`, `poc probe-ab <task>`. The validation commands read
  the pinned model from `protocol.yaml`, because the local `.env` overrides the default to `mai-code-2`.
- `patroni-3310-r1` (fetched upstream issues) and `patroni-3370-r1` (host slept) are still counted; whether
  to exclude them is the owner's decision.

## 4. Decisions needed

- Which model to pin, and its training cutoff.
- Which host (Mac serial, or a Linux box).
- Where the control set comes from.
- The inner-loop design (Step 5) and whether human failure notes are part of the evidence.
- Confirmation of the validation thresholds and a budget cap.

Steps 1 to 3 can start now. Steps 4 and 5 are the critical path: everything from Step 6 onward depends
on the inner-loop decision.
