import json
from datetime import UTC, datetime

import typer

from factory_poc.config import get_settings
from factory_poc.schemas.models import Arm, Configuration, PreflightResult, Stage
from factory_poc.services import dataset, grader, images

app = typer.Typer(no_args_is_help=True, help="Copilot Factory POC runner")


@app.command("load-tasks")
def load_tasks() -> None:
    """Download the pinned dataset and split tasks/ from answer-key/."""
    typer.echo(f"wrote {dataset.load_tasks(get_settings())} tasks")


@app.command("build-image")
def build_image(task_id: str, claude_version: str = "") -> None:
    s = get_settings()
    typer.echo(images.build_image(s, dataset.get_task(s, task_id), claude_version))


@app.command("run-held-out")
def run_held_out() -> None:
    """After learning has finished: run each held-out task once on the final kit."""
    from factory_poc.services import orchestrator

    done = orchestrator.run_held_out(get_settings())
    typer.echo(f"ran {len(done)} held-out task(s): {', '.join(done) or 'none left'}")


@app.command("learning-metrics")
def learning_metrics() -> None:
    """Is the learning working? Pass and first-pass counts, lesson reuse, revisions and validations."""
    from factory_poc.services import learning_metrics as lm

    m = lm.compute(get_settings())
    for k in ("first_half", "second_half", "all"):
        b = m[k]
        typer.echo(f"{k:11} runs {b['runs']:2}  passes {b['passes']:2}  first-pass {b['first_pass']:2}  "
                   f"credits {b['avg_credits']}  minutes {b['avg_minutes']}")  # fmt: skip
    lz = m["lessons"]
    typer.echo(f"lessons by status: {lz['by_status']}")
    typer.echo(
        f"second attempts {lz['revisions']} (approved {lz['revisions_approved']}); replay {lz['validation']}"
    )
    for x in m["per_lesson"]:
        given = f"given to {x['offered']}/{x['later_runs']} later runs (passed {x['pass_offered']})"
        rest = f"not given {x['not_offered']} (passed {x['pass_not_offered']})"
        kind = f"[{x['generality']}, replay {x['validation']}]"
        typer.echo(f"  {x['lesson_id']} {given}; {rest} {kind} {x['title'][:50]}")
    typer.echo(m["note"])


@app.command("kit-init")
def kit_init(repo: str = "patroni") -> None:
    """Create the starting kit (v0) for a repository: generic core plus its pack. Kit folder must be empty."""
    from factory_poc.services import kitseed

    s = get_settings()
    typer.echo(f"kit v0 for {repo} at {s.kit_dir}: {kitseed.init_kit(repo, s.kit_dir)[:8]}")


@app.command("build-all")
def build_all(repo: str = "", claude_version: str = "", skip_existing: bool = True) -> None:
    """Apply the same recipe to every loaded task (optionally only one repo, e.g. patroni/patroni)."""
    import subprocess

    s = get_settings()
    for task_id in dataset.list_task_ids(s):
        task = dataset.get_task(s, task_id)
        if repo and task.repo != repo:
            continue
        tag = images.image_tag(task)
        if (
            skip_existing
            and subprocess.run(["docker", "image", "inspect", tag], capture_output=True).returncode == 0
        ):
            typer.echo(f"skip {tag} (exists)")
            continue
        typer.echo(f"building {tag}")
        images.build_image(s, task, claude_version)
        res = images.record_image(s, task)
        typer.echo(f"  isolation ok={res['ok']}")


@app.command("record-images")
def record_images() -> None:
    """Verify and record digests for every image that already exists locally."""
    import subprocess

    s = get_settings()
    for task_id in dataset.list_task_ids(s):
        task = dataset.get_task(s, task_id)
        if subprocess.run(
            ["docker", "image", "inspect", images.image_tag(task)], capture_output=True
        ).returncode:
            continue
        res = images.record_image(s, task)
        typer.echo(f"{task_id} ok={res['ok']} {str(res['digest'])[:19]}")


@app.command("migrate-records")
def migrate_records() -> None:
    """Rewrite run records from protocol 0.1 into the 0.2 schema (originals are backed up first)."""
    from factory_poc.services import migrate

    changed, total = migrate.migrate_all(get_settings())
    typer.echo(f"{changed} of {total} records rewritten; originals in runs/_backup_records_0.1/")


@app.command("export-results")
def export_results_cmd(out: str = "") -> None:
    """Write the results for all tasks as an Excel workbook (results.xlsx) and a graph (curve.svg)."""
    from pathlib import Path

    from factory_poc.services import evaluation

    paths = evaluation.export_results(get_settings(), Path(out) if out else None)
    for name, path in paths.items():
        typer.echo(f"{name}: {path}")


@app.command("backfill-handoff")
def backfill_handoff(dry_run: bool = False) -> None:
    """Give runs made before task statuses existed a status and a handoff record (safe to run again)."""
    from factory_poc.services import handoff

    counts = handoff.backfill(get_settings(), dry_run=dry_run)
    typer.echo(("would set: " if dry_run else "set: ") + json.dumps(counts))


@app.command("validation-status")
def validation_status() -> None:
    """Baseline coverage, resolve rate, probes C and D, and the provisional Part 3.3 decision."""
    from factory_poc.services import probes, validation

    s = get_settings()
    model = s.pinned_model  # from protocol.yaml, not from a local .env override
    rate = validation.resolve_rate(s, model)
    todo = validation.missing_runs(s, model)
    typer.echo(f"baseline ({model}): {rate['resolved']}/{rate['runs']} resolved = {rate['rate']:.0%}")
    typer.echo(f"tasks needing more runs for 2 repetitions: {len(todo)} ({sum(todo.values())} runs)")
    rows = validation.probes_c_and_d(s, model)
    path = validation.write_report(s, "validation-probes-cd.json", rows)
    typer.echo(
        f"probes on {len(rows)} resolved runs: C flagged {probes.summarize_flags(rows, 'c_flagged')}, "
        f"D flagged {probes.summarize_flags(rows, 'd_flagged')} (details: {path})"
    )
    ab = validation.probe_ab_results(s, model)
    if ab:
        typer.echo(
            f"probes A/B on {len(ab)} Patroni tasks: A hits {probes.summarize_flags(ab, 'a_hit')}, "
            f"B file hits {probes.summarize_flags(ab, 'b_file_hit')}, "
            f"B function hits {probes.summarize_flags(ab, 'b_function_hit')}"
        )
        validation.write_report(s, "validation-probes-ab.json", ab)
    typer.echo(f"decision: {probes.decide(rate['rate'], None)}")


@app.command("missing-runs")
def missing_runs() -> None:
    """Print one task id per missing baseline run (for `xargs -P2 poc run`)."""
    from factory_poc.services import validation

    s = get_settings()
    for task, n in validation.missing_runs(s, s.pinned_model).items():
        for _ in range(n):
            typer.echo(task)


@app.command("run-missing")
def run_missing(limit: int = 0) -> None:
    """Run the baseline runs still missing for 2 repetitions, with the PINNED model (protocol.yaml)."""
    from factory_poc.schemas.models import RunRequest
    from factory_poc.services import pipeline, run_store, validation

    s = get_settings().model_copy(update={"copilot_model": get_settings().pinned_model})
    todo = validation.missing_runs(s, s.pinned_model)
    jobs = [(t, n) for t, n in todo.items() for n in range(n)]
    jobs = jobs[:limit] if limit else jobs
    typer.echo(f"{len(jobs)} runs with {s.copilot_model}")
    used: dict[str, int] = {}
    for task, _ in jobs:
        rep = (
            max([r.repetition for r in run_store.list_runs(s) if r.task_id == task] + [0])
            + 1
            + used.get(task, 0)
        )
        used[task] = used.get(task, 0) + 1
        rec = pipeline.create_run(s, RunRequest(task_id=task, repetition=rep))
        typer.echo(f"queued {rec.run_id}")
    pipeline._executor.shutdown(wait=True)  # noqa: SLF001 - wait for the queue
    typer.echo("done; run `poc validation-status`")


@app.command("probe-ab")
def probe_ab(task_id: str) -> None:
    """Probes A and B for one task: ask the model, with no tools and no repository, what the fix was."""
    import os

    from dotenv import dotenv_values

    from factory_poc.services import validation

    s = get_settings()
    token = os.environ.get("COPILOT_GITHUB_TOKEN") or dotenv_values(s.root / ".env").get(
        "COPILOT_GITHUB_TOKEN"
    )
    if not token:
        raise typer.BadParameter("COPILOT_GITHUB_TOKEN is not set in the environment or in .env")
    typer.echo(json.dumps(validation.run_probe_ab(s, task_id, token), indent=2))


@app.command("cluster-draft")
def cluster_draft() -> None:
    """Group the tasks with one AI call that reads only the issue texts; review them on the Clusters page."""
    import os

    from dotenv import dotenv_values

    from factory_poc.services import clustering

    s = get_settings()
    token = os.environ.get("COPILOT_GITHUB_TOKEN") or dotenv_values(s.root / ".env").get(
        "COPILOT_GITHUB_TOKEN"
    )
    if not token:
        raise typer.BadParameter("COPILOT_GITHUB_TOKEN is not set in the environment or in .env")
    for c in clustering.draft(s, token):
        typer.echo(f"{c.cluster_id} {c.name}: {len(c.task_ids)} tasks")


@app.command("lesson-propose")
def lesson_propose(
    up_to_task_id: str,
    stage: Stage = Stage.MAIN,
    practice: bool = False,
) -> None:
    """Make one lesson (a proposed change to the kit) from the latest failed factory runs up to this task.

    The lesson waits on the Lessons page for a person to approve or reject it. --practice and a stage other
    than main are for practice only: the lesson is marked practice.
    """
    import os

    from dotenv import dotenv_values

    from factory_poc.services import lessons

    s = get_settings()
    token = os.environ.get("COPILOT_GITHUB_TOKEN") or dotenv_values(s.root / ".env").get(
        "COPILOT_GITHUB_TOKEN"
    )
    if not token:
        raise typer.BadParameter("COPILOT_GITHUB_TOKEN is not set in the environment or in .env")
    lesson = lessons.propose(s, up_to_task_id, token, stages=(stage,), practice=practice)
    if lesson is None:
        typer.echo("nothing to learn from: no failed factory runs up to this task yet")
        return
    typer.echo(f"{lesson.lesson_id} {lesson.status.value}: {lesson.title or lesson.rejected_reason}")


@app.command("learn")
def learn(practice: bool = False, status_only: bool = False, only: str = "") -> None:
    """Run the learning factory: test each task, oldest first, and propose a lesson after each wrong fix.

    Stops when a lesson needs approval (Lessons page); run it again afterwards to carry on. --practice uses
    the learning_dev stage; nothing it does counts toward a result. --only a,b,c (with --practice) learns from
    just those tasks, oldest first.
    """
    import os

    from dotenv import dotenv_values

    from factory_poc.services import orchestrator

    s = get_settings()
    if only:
        if not practice:
            raise typer.BadParameter("--only is for practice runs: the counted run always uses every task")
        s = s.model_copy(update={"learn_only": [t for t in only.split(",") if t]})
    if status_only:
        for r in orchestrator.status(s, practice)["tasks"]:
            typer.echo(
                f"{r['n']:>3} {r['task_id']:26} {r['result'] or '-':8} "
                f"{r['kit'] or '':9} {','.join(r['lessons'])}"
            )
        typer.echo(str(orchestrator.next_action(s, practice)))
        return
    token = os.environ.get("COPILOT_GITHUB_TOKEN") or dotenv_values(s.root / ".env").get(
        "COPILOT_GITHUB_TOKEN"
    )
    if not token:
        raise typer.BadParameter("COPILOT_GITHUB_TOKEN is not set in the environment or in .env")
    act = orchestrator.drive(s, token, practice, log=typer.echo)
    typer.echo(f"stopped: {act.kind}. {act.note}")


@app.command("learn-clusters")
def learn_clusters(status_only: bool = False) -> None:
    """Run the clustered learning factory: the frozen groups one by one, with its own kit and lessons.

    Separate from `poc learn`: it starts from kit v0 in its own copy (kit-clusters), writes lessons with ids
    C001, C002 ..., shows the improver only the failures of the same group, and uses the stage `clustered`.
    Stops when a lesson needs approval (Clusters page); run it again afterwards to carry on.
    """
    import os

    from dotenv import dotenv_values

    from factory_poc.services import kitstore, orchestrator

    s = get_settings().for_track("clusters")
    kitstore.init_track(s)
    if status_only:
        for r in orchestrator.status(s)["tasks"]:
            typer.echo(
                f"{r['n']:>3} {(r['cluster'] or '')[:28]:28} {r['task_id']:26} {r['result'] or '-':8} "
                f"{r['kit'] or '':9} {','.join(r['lessons'])}"
            )
        typer.echo(str(orchestrator.next_action(s)))
        return
    token = os.environ.get("COPILOT_GITHUB_TOKEN") or dotenv_values(s.root / ".env").get(
        "COPILOT_GITHUB_TOKEN"
    )
    if not token:
        raise typer.BadParameter("COPILOT_GITHUB_TOKEN is not set in the environment or in .env")
    act = orchestrator.drive(s, token, log=typer.echo)
    typer.echo(f"stopped: {act.kind}. {act.note}")


@app.command("removal-checks")
def removal_checks(run: bool = False) -> None:
    """List the removal checks still needed (a learning gain, with a lesson in the kit); --run does them.

    Each check runs the task on a kit with one lesson taken out, to see if the lesson caused the gain.
    """
    from factory_poc.services import removal

    s = get_settings()
    todo = removal.candidates(s)
    typer.echo(f"{len(todo)} removal check(s) needed")
    for c in todo:
        typer.echo(f"{c['task_id']} without {c['lesson_id']}")
        if run:
            r = removal.run_check(s, c["task_id"], c["lesson_id"])
            typer.echo(f"  {r.run_id}: {r.status.value}, resolved={r.resolved}")


@app.command("audit-run")
def audit_run(run_id: str) -> None:
    """Search one finished run for URLs into the upstream repository."""
    from factory_poc.services import audit, run_store

    s = get_settings()
    rec = run_store.load(s, run_id)
    hits = audit.audit_run(run_store.run_dir(s, run_id), dataset.get_task(s, rec.task_id).repo)
    typer.echo("\n".join(hits) if hits else "clean")


@app.command("verify-image")
def verify_image(task_id: str) -> None:
    s = get_settings()
    res = images.record_image(s, dataset.get_task(s, task_id))
    typer.echo(json.dumps(res, indent=2))
    raise typer.Exit(0 if res["ok"] else 1)


def _preflight_one(task_id: str) -> tuple[str, list[PreflightResult]]:
    from factory_poc.services import jsonlock

    s = get_settings()
    results = [grader.preflight(s, task_id, k) for k in ("gold", "noop", "gold_repeat")]
    status = grader.classify_preflight(results)
    entry = {
        "status": status,
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "results": [r.model_dump() for r in results],
    }
    jsonlock.update(s.root / "experiment" / "preflight.json", lambda d: d.__setitem__(task_id, entry))
    return status, results


@app.command("preflight")
def preflight(task_id: str) -> None:
    """Gold must resolve, a no-op must not; a repeated gold run marks the task flaky if it disagrees."""
    status, results = _preflight_one(task_id)
    for r in results:
        typer.echo(r.model_dump_json(indent=2))
    typer.echo(f"preflight status: {status}")
    raise typer.Exit(0 if status != "excluded" else 1)


@app.command("preflight-all")
def preflight_all(repo: str = "patroni/patroni", parallel: int = 2) -> None:
    """Preflight every task of one repo, `parallel` at a time (about 4.5 minutes per task)."""
    from concurrent.futures import ThreadPoolExecutor

    s = get_settings()
    ids = [t for t in dataset.list_task_ids(s) if dataset.get_task(s, t).repo == repo]
    typer.echo(f"{len(ids)} tasks, {parallel} at a time")

    def one(t: str) -> None:
        try:
            status, _ = _preflight_one(t)
        except Exception as exc:  # noqa: BLE001 - keep going; report which task failed
            status = f"error: {type(exc).__name__}: {exc}"
        typer.echo(f"{t}: {status}")

    with ThreadPoolExecutor(max_workers=parallel) as ex:
        list(ex.map(one, ids))


@app.command("run")
def run(
    task_id: str,
    arm: Arm = Arm.COPILOT,
    run_number: int = 1,
    stage: Stage = Stage.VALIDATION,
    configuration: Configuration = Configuration.BASELINE,
) -> None:
    """Run synchronously: agent, then grade. Prints the run record."""
    from factory_poc.schemas.models import RunRequest
    from factory_poc.services import pipeline, run_store

    s = get_settings()
    record = pipeline.create_run(
        s,
        RunRequest(task_id=task_id, arm=arm, repetition=run_number, stage=stage, configuration=configuration),
    )
    pipeline._executor.shutdown(wait=True)  # noqa: SLF001 - CLI waits for the queued job
    final = run_store.load(s, record.run_id)
    typer.echo(final.model_dump_json(indent=2))
    if final.error:
        typer.secho(f"\nFAILED: {final.error}", fg=typer.colors.RED, err=True)
        typer.secho(f"Details: {run_store.run_dir(s, final.run_id) / 'error.txt'}", err=True)
        raise typer.Exit(1)


@app.command("export-runs")
def export_runs(task_id: str = "", transcripts: bool = False, include_excluded: bool = False) -> None:
    """Copy finished runs into exports/<stamp>/<task>/<run folder>/ with an index.csv (no hidden tests)."""
    from factory_poc.services import export

    out = export.export_runs(
        get_settings(),
        task_id=task_id or None,
        include_transcripts=transcripts,
        include_excluded=include_excluded,
    )
    typer.echo(str(out))


@app.command("serve")
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    import uvicorn

    uvicorn.run("factory_poc.main:app", host=host, port=port)


@app.command("stage1")
def stage1(what: str = "all", repeats: int = 3, parallel: int = 4, build: bool = False) -> None:
    """Stage 1 checks: practice scenarios, skills and custom agent, parallel containers, then the note.

    what: scenarios | skills | parallel | all | report. Uses a few Copilot credits per run.
    """
    import os

    from dotenv import dotenv_values

    from factory_poc.services import stage1 as st

    s = get_settings()
    if what == "report":
        typer.echo(st.report(s))
        return
    token = os.environ.get("COPILOT_GITHUB_TOKEN") or dotenv_values(s.root / ".env").get(
        "COPILOT_GITHUB_TOKEN"
    )
    if not token:
        raise typer.BadParameter("COPILOT_GITHUB_TOKEN is not set in the environment or in .env")
    if build:
        st.build_image(s)
    if what in ("scenarios", "all"):
        for sc in (st.DB_SETUP, st.CODE_FIX):
            for n in range(1, repeats + 1):
                r = st.run_one(s, sc, n, token=token)
                typer.echo(f"{sc.name} #{n}: {'pass' if r['passed'] else 'FAIL'} {r['seconds']}s")
    if what in ("skills", "all"):
        for sc in st.skill_scenarios():
            r = st.run_one(s, sc, 1, token=token)
            typer.echo(f"{sc.name}: {'worked' if r['passed'] else 'did not work'}")
    if what in ("parallel", "all"):
        typer.echo(str(st.run_parallel(s, parallel, token=token)))
    typer.echo(st.report(s))
