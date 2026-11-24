import json

import typer

from factory_poc.config import get_settings
from factory_poc.schemas.models import Arm, Stage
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


@app.command("preflight")
def preflight(task_id: str) -> None:
    """Gold must resolve, a no-op must not; a repeated gold run marks the task flaky if it disagrees."""
    s = get_settings()
    results = [grader.preflight(s, task_id, k) for k in ("gold", "noop", "gold_repeat")]
    for r in results:
        typer.echo(r.model_dump_json(indent=2))
    status = grader.classify_preflight(results)
    path = s.root / "experiment" / "preflight.json"
    data = json.loads(path.read_text()) if path.is_file() else {}
    data[task_id] = {"status": status, "results": [r.model_dump() for r in results]}
    path.write_text(json.dumps(data, indent=2, sort_keys=True))
    typer.echo(f"preflight status: {status}")
    raise typer.Exit(0 if status != "excluded" else 1)


@app.command("run")
def run(task_id: str, arm: Arm = Arm.COPILOT, run_number: int = 1, stage: Stage = Stage.VALIDATION) -> None:
    """Run synchronously: agent, then grade. Prints the run record."""
    from factory_poc.schemas.models import RunRequest
    from factory_poc.services import pipeline, run_store

    s = get_settings()
    record = pipeline.create_run(s, RunRequest(task_id=task_id, arm=arm, repetition=run_number, stage=stage))
    pipeline._executor.shutdown(wait=True)  # noqa: SLF001 - CLI waits for the queued job
    final = run_store.load(s, record.run_id)
    typer.echo(final.model_dump_json(indent=2))
    if final.error:
        typer.secho(f"\nFAILED: {final.error}", fg=typer.colors.RED, err=True)
        typer.secho(f"Details: {run_store.run_dir(s, final.run_id) / 'error.txt'}", err=True)
        raise typer.Exit(1)


@app.command("serve")
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    import uvicorn

    uvicorn.run("factory_poc.main:app", host=host, port=port)
