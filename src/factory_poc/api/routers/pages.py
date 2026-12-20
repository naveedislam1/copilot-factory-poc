"""Server-rendered web UI: everything is started, watched and reported from here."""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from factory_poc.api.deps import SettingsDep
from factory_poc.schemas.models import Cluster, RunRecord, RunStatus
from factory_poc.services import (
    budget,
    chart,
    clustering,
    control,
    evaluation,
    factory_run,
    handoff,
    jobs,
    kitdocs,
    kitstore,
    learning_metrics,
    lesson_check,
    lessons,
    metrics,
    orchestrator,
    overview,
    precision,
    removal,
    repair,
    report,
    run_store,
    snapshots,
)

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[2] / "web" / "templates"))
templates.env.globals["smooth_path"] = chart.smooth_path


def _page(request: Request, name: str, ctx: dict[str, Any]) -> HTMLResponse:
    return templates.TemplateResponse(request, name, ctx)


def _tail(path: str | None, limit: int = 40000) -> str:
    if not path or not Path(path).is_file():
        return ""
    return Path(path).read_text(errors="replace")[-limit:]


def _compare(runs: list[RunRecord]) -> list[dict[str, Any]]:
    """Per-model totals. Failed starts, cancelled and excluded runs are shown but never counted."""
    out = []
    for m in sorted({r.model for r in runs}):
        mine = [r for r in runs if r.model == m]
        graded = [r for r in mine if r.status is RunStatus.DONE and not r.excluded and r.resolved is not None]
        won = sum(1 for r in graded if r.resolved)
        usd = sum(r.usage.usd_estimate for r in graded if r.usage)
        mins = [r.minutes for r in graded if r.minutes is not None]
        out.append(
            {
                "model": m,
                "graded": len(graded),
                "failed": sum(1 for r in mine if r.status in (RunStatus.FAILED, RunStatus.CANCELLED)),
                "excluded": sum(1 for r in mine if r.excluded),
                "resolved": won,
                "credits": sum(r.usage.ai_credits for r in graded if r.usage),
                "usd": usd,
                "avg_min": sum(mins) / len(mins) if mins else None,
                "usd_per_resolved": usd / won if won else None,
            }
        )
    return out


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, settings: SettingsDep) -> HTMLResponse:
    runs = run_store.list_runs(settings)
    active = [r for r in runs if r.status in control.ACTIVE]
    return _page(
        request,
        "index.html",
        {
            "nav": "dashboard",
            "ready": overview.readiness(settings),
            "budget": budget.snapshot(settings),
            "exp": overview.experiment(settings),
            "m": metrics.compute(settings),
            "summary": _compare(runs),
            "active": active,
            "recent": runs[:8],
            "jobs": jobs.list_jobs(settings)[:5],
        },
    )


@router.get("/tasks", response_class=HTMLResponse)
def tasks(request: Request, settings: SettingsDep) -> HTMLResponse:
    return _page(
        request,
        "tasks.html",
        {
            "nav": "tasks",
            "rows": overview.tasks_overview(settings),
            "repair": repair.setup_errors(settings),
            "kinds": {k: v[2] for k, v in jobs.KINDS.items()},
        },
    )


@router.get("/preflight", response_class=HTMLResponse)
def preflight_page(request: Request, settings: SettingsDep) -> HTMLResponse:
    return _page(request, "preflight.html", {"nav": "preflight", "rep": overview.preflight_report(settings)})


@router.get("/runs", response_class=HTMLResponse)
def runs_page(request: Request, settings: SettingsDep) -> HTMLResponse:
    return _page(request, "runs.html", {"nav": "runs", "runs": run_store.list_runs(settings)})


@router.get("/runs/{run_id}", response_class=HTMLResponse)
def run_detail(request: Request, run_id: str, settings: SettingsDep) -> HTMLResponse:
    try:
        record = run_store.load(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
    d = run_store.run_dir(settings, run_id)
    return _page(
        request,
        "run.html",
        {
            "nav": "runs",
            "r": record,
            "patch": _tail(record.patch_path),
            "transcript": _tail(record.transcript_path or str(d / "transcript.txt")),
            "error_txt": _tail(str(d / "error.txt"), 6000),
            "eval_log": _tail(record.eval_log_path, 6000),
            "active": record.status in control.ACTIVE,
            "evidence": factory_run.read_evidence(d),
            "snapshots": snapshots.read(d),
            "handoff": handoff.read(d),
            "saved": {
                "session": (d / "session.md").is_file(),
                "snapshots": (d / "snapshots.json").is_file(),
                "events": (d / "session-state").is_dir(),
            },
            "ref": handoff.reference_part(settings, record),
        },
    )


@router.get("/runs/{run_id}/report", response_class=HTMLResponse)
def run_report(request: Request, run_id: str, settings: SettingsDep) -> HTMLResponse:
    try:
        record = run_store.load(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
    rp = report.build(record, run_store.run_dir(settings, run_id))
    ctx = {
        "nav": "runs",
        "r": record,
        "rp": rp,
        "m": metrics.compute(settings),
        "ref": handoff.reference_part(settings, record),
    }
    return _page(request, "report.html", ctx)


@router.get("/clusters", response_class=HTMLResponse)
def clusters_page(request: Request, settings: SettingsDep) -> HTMLResponse:
    tasks = clustering.patroni_tasks(settings)
    frozen = clustering.read_frozen(settings)
    draft = clustering.read_draft(settings)
    shown = frozen or draft
    cl = [Cluster(**c) for c in shown["clusters"]] if shown else []
    cs = settings.for_track("clusters")
    run: dict[str, Any] = {}
    if frozen and frozen.get("intact"):
        try:
            run = orchestrator.status(cs)
        except ValueError as exc:
            run = {"error": str(exc)}
    running = [j for j in jobs.list_jobs(settings) if j.kind.startswith("learn") and jobs.is_running(j)]
    return _page(
        request,
        "clusters.html",
        {
            "nav": "clusters",
            "frozen": frozen,
            "draft": draft,
            "clusters": [c.model_dump() for c in cl],
            "tasks": {
                t.instance_id: {"title": clustering.title(t), "date": t.created_at[:10]} for t in tasks
            },
            "problems": [] if frozen or not cl else clustering.problems(cl, tasks),
            "n_tasks": len(tasks),
            "run": run,
            "lessons": [x.model_dump() for x in reversed(lessons.list_lessons(cs))],
            "learn_job": running[0] if running else None,
        },
    )


KIT_PART = {
    "companion": "general habits the agent reads before it starts",
    "knowledge": "facts about the project and notes on earlier cases, read before it starts",
    "checks": "a script the agent runs on its own work",
    "skills": "how to work (reproduce, choose tests, decide ready)",
}


def _items(lines: list[str]) -> list[str]:
    """Join wrapped lines into one text per bullet: an indented line continues the one before."""
    out: list[str] = []
    for raw in lines:
        text = raw.strip()
        if not text:
            continue
        if out and raw[:1] == " ":
            out[-1] += " " + text
        else:
            out.append(text)
    return out


def diff_files(diff: str) -> list[dict[str, Any]]:
    """One row per file in a lesson's diff: lines added and removed, what the file is for, and the changes as
    readable before/after pairs (`changes`: each has `before` and `after`, a list of texts; `before` is empty
    when text was only added)."""
    rows: list[dict[str, Any]] = []
    gone: list[str] = []
    came: list[str] = []

    def close() -> None:
        if rows and (gone or came):
            rows[-1]["changes"].append({"before": _items(gone), "after": _items(came)})
        gone.clear()
        came.clear()

    for line in diff.splitlines():
        if line.startswith("diff --git "):
            close()
            name = line.split(" b/", 1)[-1].strip()
            part = name.split("/", 1)[0]
            rows.append(
                {
                    "file": name,
                    "added": 0,
                    "removed": 0,
                    "role": KIT_PART.get(part, "a kit file"),
                    "changes": [],
                }
            )
        elif not rows or line.startswith(("+++", "---", "@@", "index ", "new file", "deleted file")):
            close()
        elif line.startswith("+"):
            rows[-1]["added"] += 1
            came.append(line[1:])
        elif line.startswith("-"):
            rows[-1]["removed"] += 1
            gone.append(line[1:])
        else:
            close()  # an unchanged line ends the group
    close()
    return rows


@router.get("/lessons", response_class=HTMLResponse)
def lessons_page(request: Request, settings: SettingsDep) -> HTMLResponse:
    items = [
        {**x.model_dump(), "diff_files": diff_files(x.diff)} for x in reversed(lessons.list_lessons(settings))
    ]
    try:
        learn = {False: orchestrator.status(settings, False)}
    except ValueError as exc:
        learn = {False: {"error": str(exc)}}
    try:
        kit = kitstore.version_label(settings)
    except Exception:  # noqa: BLE001 - the page must open even when the kit is missing
        kit = ""
    running = [j for j in jobs.list_jobs(settings) if j.kind.startswith("learn") and jobs.is_running(j)]
    return _page(
        request,
        "lessons.html",
        {
            "nav": "lessons",
            "lessons": items,
            "learn": learn,
            "learn_job": running[0] if running else None,
            "kit": kit,
            "task_rows": overview.tasks_overview(settings),
        },
    )


@router.get("/lessons/check", response_class=HTMLResponse)
def lessons_check_page(request: Request, settings: SettingsDep) -> HTMLResponse:
    return _page(request, "lesson_check.html", {"nav": "lessons", "c": lesson_check.compute(settings)})


@router.get("/lessons/{lesson_id}", response_class=HTMLResponse)
def lesson_page(request: Request, lesson_id: str, settings: SettingsDep) -> HTMLResponse:
    try:
        item = lessons.load(settings, lesson_id)
    except (KeyError, ValueError, FileNotFoundError):
        raise HTTPException(404, "unknown lesson") from None
    return _page(
        request,
        "lesson.html",
        {"nav": "lessons", "lesson": {**item.model_dump(), "diff_files": diff_files(item.diff)}},
    )


@router.get("/learning", response_class=HTMLResponse)
def learning_page(request: Request, settings: SettingsDep) -> HTMLResponse:
    return _page(request, "learning.html", {"nav": "learning", "m": learning_metrics.compute(settings)})


@router.get("/results", response_class=HTMLResponse)
def results(request: Request, settings: SettingsDep) -> HTMLResponse:
    return _page(
        request,
        "results.html",
        {
            "nav": "results",
            "m": metrics.compute(settings),
            "cmp": evaluation.comparison(settings),
            "removal": removal.candidates(settings),
        },
    )


@router.get("/runbook", response_class=HTMLResponse)
def runbook(request: Request) -> HTMLResponse:
    return _page(request, "runbook.html", {"nav": "runbook"})


@router.get("/experiment", response_class=HTMLResponse)
def experiment(request: Request, settings: SettingsDep) -> HTMLResponse:
    return _page(
        request,
        "experiment.html",
        {
            "nav": "experiment",
            "prec": precision.compute(settings),
            "budget": budget.snapshot(settings),
            "exp": overview.experiment(settings),
            "excluded": overview.excluded_runs(settings),
            "protocol": overview.protocol_text(settings),
            "runs": run_store.list_runs(settings),
        },
    )


@router.get("/kit", response_class=HTMLResponse)
def kit(request: Request, settings: SettingsDep) -> HTMLResponse:
    info = overview.kit_info(settings)
    notes = {f: kitdocs.oneline(f) for files in (info.get("files") or {}).values() for f in files}
    return _page(
        request,
        "kit.html",
        {
            "nav": "kit",
            "kit": info,
            "steps": kitdocs.STEPS,
            "notes": notes,
            "folder_lines": kitdocs.FOLDER_LINES,
            "warp_intro": kitdocs.WARP_INTRO,  # the kit follows Warp's factory skill layout
            "warp_map": kitdocs.WARP_MAP,
            "project_summary": kitdocs.PROJECT_SUMMARY,  # the product summary for managers (docs/PRD.md)
            "glossary": kitdocs.GLOSSARY,
            "start_here": kitdocs.START_HERE,
            "overview": kitdocs.OVERVIEW,
            "loops_intro": kitdocs.LOOPS_INTRO,
            "inner_steps": kitdocs.INNER_STEPS,
            "outer_steps": kitdocs.OUTER_STEPS,
            "checks_purpose": kitdocs.CHECKS_PURPOSE,
            "specific_intro": kitdocs.SPECIFIC_INTRO,
            "specific_table": kitdocs.SPECIFIC_TABLE,
            "specific_steps": kitdocs.SPECIFIC_STEPS,
            "specific_other": kitdocs.SPECIFIC_OTHER,
            "patroni_intro": kitdocs.PATRONI_INTRO,
            "patroni_terms": kitdocs.PATRONI_TERMS,
            "warp_urls": (kitdocs.WARP_URL, kitdocs.WARP_EXAMPLES_URL),
        },
    )


@router.get("/jobs", response_class=HTMLResponse)
def jobs_page(request: Request, settings: SettingsDep) -> HTMLResponse:
    return _page(request, "jobs.html", {"nav": "jobs", "jobs": jobs.list_jobs(settings)})


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_detail(request: Request, job_id: str, settings: SettingsDep) -> HTMLResponse:
    try:
        job = jobs.load(settings, job_id)
    except KeyError:
        raise HTTPException(404, "unknown job") from None
    return _page(
        request,
        "job.html",
        {"nav": "jobs", "job": job, "log": jobs.log_tail(settings, job_id), "running": jobs.is_running(job)},
    )


@router.get("/system", response_class=HTMLResponse)
def system(request: Request, settings: SettingsDep) -> HTMLResponse:
    return _page(request, "system.html", {"nav": "system", "s": overview.system_info(settings)})
