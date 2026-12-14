"""Everything the UI does besides reading: start and stop runs, exclude runs, start setup jobs."""

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from factory_poc.api.deps import SettingsDep
from factory_poc.schemas.models import Configuration, RunRecord, RunRequest, RunStatus, Stage
from factory_poc.services import (
    budget,
    clustering,
    control,
    evaluation,
    jobs,
    kitdocs,
    kitstore,
    lessons,
    metrics,
    overview,
    pipeline,
    precision,
    reference,
    repair,
    run_store,
    validation,
)

router = APIRouter(tags=["control"])


class BatchRequest(BaseModel):
    task_ids: list[str] = Field(min_length=1, max_length=60)
    repetitions: int = Field(default=1, ge=1, le=5)
    configuration: Configuration = Configuration.BASELINE
    stage: Stage = Stage.VALIDATION


class ReasonRequest(BaseModel):
    reason: str


class JobRequest(BaseModel):
    kind: str
    arg: str | None = None


def _measured(settings: SettingsDep):  # noqa: ANN202 - settings pinned to the protocol model
    return settings.model_copy(update={"copilot_model": settings.pinned_model})


@router.get("/metrics")
def get_metrics(settings: SettingsDep) -> dict[str, Any]:
    return metrics.compute(settings)


@router.get("/precision")
def get_precision(settings: SettingsDep) -> dict[str, Any]:
    return precision.compute(settings)


class ClusterEdit(BaseModel):
    name: str
    description: str = ""
    task_ids: list[str]


class ClustersEdit(BaseModel):
    clusters: list[ClusterEdit]


@router.get("/clusters")
def get_clusters(settings: SettingsDep) -> dict[str, Any]:
    return {"frozen": clustering.read_frozen(settings), "draft": clustering.read_draft(settings)}


@router.put("/clusters/draft")
def put_clusters_draft(req: ClustersEdit, settings: SettingsDep) -> dict[str, Any]:
    try:
        saved = clustering.save_edits(settings, [c.model_dump() for c in req.clusters])
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return {"clusters": [c.model_dump() for c in saved]}


@router.post("/clusters/freeze")
def post_clusters_freeze(settings: SettingsDep) -> dict[str, Any]:
    try:
        return clustering.freeze(settings)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


class RejectRequest(BaseModel):
    reason: str = ""


@router.get("/learning")
def get_learning(settings: SettingsDep, practice: bool = False, track: str = "main") -> dict[str, Any]:
    from factory_poc.services import orchestrator

    try:
        return orchestrator.status(settings.for_track(track), practice)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


@router.get("/lessons")
def get_lessons(settings: SettingsDep, track: str = "main") -> list[dict[str, Any]]:
    return [x.model_dump() for x in lessons.list_lessons(settings.for_track(track))]


def _lesson_action(fn: Any, settings: Any, lesson_id: str, *args: Any) -> dict[str, Any]:
    """Approve or reject. A lesson id starting with C belongs to the clustered run, so its own kit is used."""
    from factory_poc.services import orchestrator

    settings = settings.for_track(lessons.track_of(lesson_id))
    try:
        lesson = fn(settings, lesson_id, *args)
        out: dict[str, Any] = lesson.model_dump()
        out["continued_job"] = orchestrator.continue_after_decision(settings, lesson)
        return out
    except KeyError:
        raise HTTPException(404, "unknown lesson") from None
    except (ValueError, kitstore.KitError) as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/lessons/{lesson_id}/approve")
def approve_lesson(lesson_id: str, settings: SettingsDep) -> dict[str, Any]:
    return _lesson_action(lessons.approve, settings, lesson_id)


@router.post("/lessons/{lesson_id}/reject")
def reject_lesson(lesson_id: str, req: RejectRequest, settings: SettingsDep) -> dict[str, Any]:
    return _lesson_action(lessons.reject, settings, lesson_id, req.reason)


@router.post("/lessons/{lesson_id}/revert")
def revert_lesson(lesson_id: str, req: RejectRequest, settings: SettingsDep) -> dict[str, Any]:
    """Take an applied lesson out of the kit again. The kit before it is kept; a new version is made."""
    settings = settings.for_track(lessons.track_of(lesson_id))
    try:
        return lessons.revert(settings, lesson_id, req.reason).model_dump()
    except KeyError:
        raise HTTPException(404, "unknown lesson") from None
    except (ValueError, kitstore.KitError) as exc:
        raise HTTPException(409, str(exc)) from None


@router.get("/tasks/{task_id}/reference")
def get_reference(task_id: str, settings: SettingsDep) -> dict[str, Any]:
    """The reference of a task, only once the task has been scored. Before that it stays hidden."""
    try:
        data = reference.read(settings, task_id)
    except reference.ReferenceNotAllowed as exc:
        raise HTTPException(403, str(exc)) from None
    if data is None:
        raise HTTPException(404, "no reference has been collected for this task yet")
    return data


@router.get("/budget")
def get_budget(settings: SettingsDep) -> dict[str, Any]:
    return budget.snapshot(settings)


@router.get("/results/export.xlsx")
def results_workbook(settings: SettingsDep) -> Response:
    """Results for all tasks in a standard format: an Excel workbook with a chart."""
    try:
        data = evaluation.workbook_bytes(settings)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return Response(
        data,
        media_type=evaluation.XLSX_TYPE,
        headers={"Content-Disposition": 'attachment; filename="factory-results.xlsx"'},
    )


@router.get("/results/curve.svg")
def results_graph(settings: SettingsDep) -> Response:
    """The improvement curve as a graph file."""
    try:
        svg = evaluation.curve_svg(settings)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return Response(
        svg,
        media_type="image/svg+xml",
        headers={"Content-Disposition": 'attachment; filename="factory-curve.svg"'},
    )


@router.get("/environment-repair")
def environment_repair(settings: SettingsDep) -> list[dict[str, Any]]:
    """Runs that ended in a setup or evaluator error: to repair the environment, not to learn from."""
    return repair.setup_errors(settings)


@router.get("/runs/{run_id}/handoff")
def run_handoff(run_id: str, settings: SettingsDep) -> dict[str, Any]:
    from factory_poc.services import handoff

    try:
        run_store.load(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
    record = handoff.read(run_store.run_dir(settings, run_id))
    if record is None:
        raise HTTPException(404, "this run has no handoff record yet")
    return record


@router.get("/runs/{run_id}/session", response_class=PlainTextResponse)
def run_session(run_id: str, settings: SettingsDep) -> PlainTextResponse:
    """The readable session of a run (Copilot's own export, or the copy written from the saved events)."""
    try:
        run_store.load(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
    path = run_store.run_dir(settings, run_id) / "session.md"
    if not path.is_file():
        raise HTTPException(404, "no session was saved for this run (marked as missing, not recreated)")
    return PlainTextResponse(path.read_text(errors="replace"), media_type="text/markdown; charset=utf-8")


@router.get("/runs/{run_id}/snapshots")
def run_snapshots(run_id: str, settings: SettingsDep) -> Any:
    try:
        run_store.load(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
    path = run_store.run_dir(settings, run_id) / "snapshots.json"
    if not path.is_file():
        raise HTTPException(404, "no snapshots were saved for this run (marked as missing, not recreated)")
    return json.loads(path.read_text())


@router.post("/runs/batch", response_model=list[RunRecord], status_code=202)
def start_batch(req: BatchRequest, settings: SettingsDep) -> list[RunRecord]:
    """Queue runs with the model pinned in protocol.yaml. `workers` of them run at once; the rest wait."""
    s = _measured(settings)
    out = []
    try:
        budget.check_can_queue(s, len(req.task_ids) * req.repetitions)  # the whole batch, before queueing any
        for tid in req.task_ids:
            for _ in range(req.repetitions):
                rep = pipeline.next_repetition(s, tid)
                out.append(
                    pipeline.create_run(
                        s,
                        RunRequest(
                            task_id=tid, repetition=rep, configuration=req.configuration, stage=req.stage
                        ),
                    )
                )
    except KeyError as exc:
        raise HTTPException(404, f"unknown task {exc}") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return out


@router.post("/runs/missing", response_model=list[RunRecord], status_code=202)
def start_missing(settings: SettingsDep) -> list[RunRecord]:
    """Queue exactly the baseline runs still missing for one counted run per task."""
    s = _measured(settings)
    out = []
    missing = validation.missing_runs(s, s.pinned_model)
    try:
        budget.check_can_queue(s, sum(missing.values()))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    for tid, n in missing.items():
        for _ in range(n):
            rep = pipeline.next_repetition(s, tid)
            out.append(pipeline.create_run(s, RunRequest(task_id=tid, repetition=rep)))
    return out


@router.post("/runs/{run_id}/stop", response_model=RunRecord)
def stop_run(run_id: str, settings: SettingsDep) -> RunRecord:
    try:
        return control.stop_run(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/runs/{run_id}/exclude", response_model=RunRecord)
def exclude_run(run_id: str, body: ReasonRequest, settings: SettingsDep) -> RunRecord:
    try:
        return control.exclude_run(settings, run_id, body.reason)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/runs/{run_id}/include", response_model=RunRecord)
def include_run(run_id: str, settings: SettingsDep) -> RunRecord:
    try:
        return control.include_run(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None


def _tail(path: str | Path | None, limit: int) -> str:
    return Path(path).read_text(errors="replace")[-limit:] if path and Path(path).is_file() else ""


@router.get("/runs/{run_id}/live")
def live(run_id: str, settings: SettingsDep) -> dict[str, object]:
    try:
        r = run_store.load(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
    d = run_store.run_dir(settings, run_id)
    return {
        "status": r.status.value,
        "active": r.status in (RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.GRADING),
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "transcript": _tail(d / "transcript.txt", 20000),
    }


@router.get("/jobs/kinds")
def job_kinds() -> dict[str, str]:
    return {k: v[2] for k, v in jobs.KINDS.items()}


@router.post("/jobs", status_code=202)
def start_job(body: JobRequest, settings: SettingsDep) -> dict[str, object]:
    try:
        return jobs.as_dict(jobs.start(settings, body.kind, body.arg))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/jobs")
def list_jobs(settings: SettingsDep) -> list[dict[str, object]]:
    return [jobs.as_dict(j) for j in jobs.list_jobs(settings)]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, settings: SettingsDep) -> dict[str, object]:
    try:
        j = jobs.load(settings, job_id)
    except KeyError:
        raise HTTPException(404, "unknown job") from None
    return {**jobs.as_dict(j), "running": jobs.is_running(j), "log": jobs.log_tail(settings, job_id)}


@router.post("/jobs/{job_id}/stop")
def stop_job(job_id: str, settings: SettingsDep) -> dict[str, object]:
    try:
        return jobs.as_dict(jobs.stop(settings, job_id))
    except KeyError:
        raise HTTPException(404, "unknown job") from None


@router.get("/kit/file")
def kit_file(path: str, settings: SettingsDep) -> dict[str, Any]:
    try:
        return {"path": path, "text": overview.kit_file(settings, path), "about": kitdocs.about(path)}
    except KeyError:
        raise HTTPException(404, "no such kit file") from None


@router.get("/preflight")
def preflight_report(settings: SettingsDep) -> dict[str, Any]:
    return overview.preflight_report(settings)
