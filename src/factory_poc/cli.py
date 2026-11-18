import json

import typer

from factory_poc.config import get_settings
from factory_poc.schemas.models import Arm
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


@app.command("verify-image")
def verify_image(task_id: str) -> None:
    s = get_settings()
    res = images.verify_isolation(s, dataset.get_task(s, task_id))
    typer.echo(json.dumps(res, indent=2))
    raise typer.Exit(0 if res["ok"] else 1)


@app.command("preflight")
def preflight(task_id: str) -> None:
    """Gold patch must resolve; a no-op patch must not."""
    s = get_settings()
    results = [grader.preflight(s, task_id, k) for k in ("gold", "noop")]
    for r in results:
        typer.echo(r.model_dump_json(indent=2))
    raise typer.Exit(0 if all(r.ok for r in results) else 1)


@app.command("run")
def run(task_id: str, arm: Arm = Arm.COPILOT, run_number: int = 1) -> None:
    """Run synchronously: agent, then grade. Prints the run record."""
    from factory_poc.schemas.models import RunRequest
    from factory_poc.services import pipeline, run_store

    s = get_settings()
    record = pipeline.create_run(s, RunRequest(task_id=task_id, arm=arm, run_number=run_number))
    pipeline._executor.shutdown(wait=True)  # noqa: SLF001 - CLI waits for the queued job
    typer.echo(run_store.load(s, record.run_id).model_dump_json(indent=2))


@app.command("serve")
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    import uvicorn

    uvicorn.run("factory_poc.main:app", host=host, port=port)
