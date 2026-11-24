# Copilot Factory POC: progress and architecture

Date: 2026-11-18. Status: runner built and smoke-tested; first real task run not done yet.

## 1. What we are doing

Measure whether GitHub Copilot, wrapped in a "factory" (domain knowledge, checks, improvement loop),
produces patches a reviewer accepts far more often than Copilot alone. Part 1 validates the benchmark
(SWE-bench-Live, Patroni and sqllineage slice). Part 2 is prequential evaluation. This repo is the
experiment runner: it prepares tasks, runs the agent in a container, grades with the official evaluator
and records every run.

## 2. Done today

| # | Item | Result |
|---|---|---|
| 1 | Project folder `~/emumba/copilot-factory-poc`, git, Python 3.12 (uv) | done |
| 2 | SWE-bench-Live harness cloned and pinned (`afac77f`, launch submodule `c4b623d`), installed | done |
| 3 | Pinned dataset loaded: 39 tasks (21 patroni, 18 sqllineage), split into agent-visible `tasks/` and grader-only `answer-key/` (gitignored) | done |
| 4 | FastAPI app + web view + Typer CLI (`poc ...`), services layer | done, 7 tests pass, ruff clean |
| 5 | First task chosen: `patroni__patroni-3207` (1 file, 5 lines, 1 hidden test) | done |
| 6 | Task image pulled (amd64, ~473 MB) | done |
| 7 | Grader preflight: gold patch resolves, no-op patch does not (hidden test 1/1 vs 0/1, 649 existing tests pass in both) | passed, about 1.5 min |
| 8 | Derived agent image (task image + Node 22.12 + Copilot CLI 1.0.114, git history stripped); isolation check passes | passed |
| 9 | Copilot access confirmed on the seat: haiku-5.5, haiku-4.5, gpt-5.6-luna, gpt-5.3-codex, sonnet-5, sonnet-5.5 all answered a one-word test | done |
| 10 | Token handling: read from shell env or gitignored `.env`, passed to Docker by variable name, never on argv | done |
| 11 | Smoke test of the full pipeline in the container (Haiku, trivial prompt): agent ran, record, transcript, usage files written | passed, 0.10 credits |
| 12 | Usage tracking: `usage.json` + `otel.jsonl` parsed into the run record; shown on the web view; per-run credit cap 400 | done |
| 13 | `poc build-all` applies the same image recipe to every task | written, untested at scale |

Default model is `claude-sonnet-5` (config, `.env.example`, `protocol.yaml`).

## 3. Not done yet

- First real run (Sonnet 5, real issue) on `patroni__patroni-3207`.
- Second gold run (flakiness check) and image digest recorded in `protocol.yaml`.
- Logging proxy and egress allowlist; check that the agent never fetched `github.com/patroni`.
- Claude Code arm: deferred, not required now (code exists but is untested; needs an `ANTHROPIC_API_KEY`).
- Probes A to E, baseline x2 for all tasks, prequential loop, reports.
- Model training cutoff in `protocol.yaml` (TODO), and the real USD value of an AI credit (0.01 is inferred).
- Nothing from today is committed after the first two scaffold commits.

## 4. Architecture

```
                    +------------------------------+
   you / manager -> |  FastAPI app  (src/factory_poc)|
                    |  /            dashboard       |
                    |  /runs/{id}   patch+transcript|
                    |  /api/...     JSON API + docs |
                    +---------------+---------------+
                                    |   POST /api/runs (202, queued)
   Typer CLI  `poc ...` ------------+   one background worker
                                    v
                    +------------------------------+
                    |  services/pipeline.py         |
                    +--+---------+----------+------+
                       |         |          |
          agent_runner.py     usage.py    grader.py
          (docker run)        (parse)     (official harness)
                 |                              |
                 v                              v
   +-----------------------------+   +------------------------------+
   | derived image (per task)    |   | vendor/SWE-bench-Live        |
   | task image + Node 22 +      |   | evaluation.evaluation        |
   | Copilot CLI 1.0.114,        |   | runs on the ORIGINAL task    |
   | git history stripped        |   | image, reads answer-key only |
   | mounts only runs/<id>:/out  |   +------------------------------+
   +-----------------------------+
```

Data and folders:

```
tasks/        agent-visible fields only (issue text, base commit, image name)
answer-key/   hidden tests, real fix, dataset.jsonl; gitignored; only grader.py reads it
runs/<id>/    record.json, prompt.txt, transcript.txt, patch_raw.diff, patch.diff,
              usage.json, otel.jsonl, eval/
docker/       agent.Dockerfile  (the per-task image recipe)
experiment/   protocol.yaml     (pins; change = new protocol version)
src/factory_poc/{api,schemas,services,web}   (run_store lives in services)
```

One run, step by step:
1. `create_run` writes a queued record, the worker picks it up.
2. `agent_runner` writes `prompt.txt` (fixed wrapper + issue), starts the derived container with the token
   as an env var, runs `copilot -p ...` under `timeout`, then inside the container runs
   `git add -A && git diff --cached <base_commit>` to `patch_raw.diff`.
3. `usage.parse_usage` reads `usage.json` and `otel.jsonl` into the record.
4. `grader.grade_agent_patch` drops edits to files the hidden test patch touches, saves them apart,
   and runs the official evaluator; an empty patch is not evaluated.
5. Record is saved as done or failed.

## 5. Decisions and rules

- Answer-key firewall: only `grader.py` and `dataset.read_answer_key` read `answer-key/`; no API route
  returns it; agent containers mount only the run folder.
- Isolation: remotes, tags and all refs except the current branch removed, reflog expired, gc run;
  verified per image (`poc verify-image`).
- The harness skips empty patches, so the "should not resolve" check uses a harmless one-file patch.
- Grading runs on the original task image, never on the derived one.
- Pin one model for all measured runs; never `auto`.
- Tokens live only in `.env` (gitignored) or the shell; never in images, argv, logs or git.
- One worker, because tasks are x86 images emulated on Apple Silicon.

## 6. Cost notes

- Billing is in AI credits. Plan prices ($19 / 1,900 and $39 / 3,900 credits) imply about $0.01 per
  credit, but GitHub states no rate; confirm before quoting dollars.
- Observed: Sonnet 5 one-word call about 6 credits, Haiku 5.5 about 0.1 to 0.3. Every call carries about
  24k tokens of CLI prompt, mostly cached after the first call.
- Real runs make many calls; measure the first one before budgeting 145 to 355 runs.

## 7. Commands

```bash
poc load-tasks                              # pinned dataset -> tasks/ and answer-key/
poc preflight patroni__patroni-3207         # gold must pass, no-op must fail
poc build-image patroni__patroni-3207       # derived image
poc verify-image patroni__patroni-3207      # history-stripping check
poc build-all --repo patroni/patroni        # same recipe for every task
poc run patroni__patroni-3207               # agent + grade (needs token in .env)
poc serve --port 8765                       # web view and API (8000 is used by another project)
```

## 8. Open items (from the experiment doc)

Model training cutoff; hosts Copilot CLI needs and whether web tools can be disabled; whether Patroni
tests need a live PostgreSQL (the preflight ran 650 tests without one, so likely mocks); SWE-rebench V2
counts for the fallback.
