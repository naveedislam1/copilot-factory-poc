"""Server-rendered web view for the manager: tasks, runs, one run's patch and transcript."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from factory_poc.api.deps import SettingsDep
from factory_poc.schemas.models import RunRecord, RunStatus
from factory_poc.services import dataset, run_store

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[2] / "web" / "templates"))


def _tail(path: str | None, limit: int = 20000) -> str:
    if not path or not Path(path).is_file():
        return ""
    return Path(path).read_text(errors="replace")[-limit:]


def _compare(runs: list[RunRecord]) -> tuple[list[dict], list[str], list[dict]]:
    """Per-model totals and a task x model grid. Failed starts are shown but never counted as losses."""
    models = sorted({r.model for r in runs})
    summary = []
    for m in models:
        mine = [r for r in runs if r.model == m]
        counted = [r for r in mine if r.status is RunStatus.DONE and not r.exclusion_reason]
        graded = [r for r in counted if r.resolved is not None]
        won = sum(1 for r in graded if r.resolved)
        usd = sum(r.usage.usd_estimate for r in graded if r.usage)
        mins = [r.minutes for r in graded if r.minutes is not None]
        summary.append(
            {
                "model": m,
                "graded": len(graded),
                "failed": sum(1 for r in mine if r.status is RunStatus.FAILED),
                "resolved": won,
                "credits": sum(r.usage.ai_credits for r in graded if r.usage),
                "usd": usd,
                "avg_min": sum(mins) / len(mins) if mins else None,
                "usd_per_resolved": usd / won if won else None,
            }
        )
    grid = []
    for t in sorted({r.task_id for r in runs}):
        cells = {m: [r for r in runs if r.task_id == t and r.model == m] for m in models}
        grid.append({"task": t, "cells": cells})
    return summary, models, grid


@router.get("/", response_class=HTMLResponse)
def index(request: Request, settings: SettingsDep) -> HTMLResponse:
    runs = run_store.list_runs(settings)
    done = [r for r in runs if r.resolved is not None]
    stats = {
        "runs": len(runs),
        "graded": len(done),
        "resolved": sum(1 for r in done if r.resolved),
        "credits": sum(r.usage.ai_credits for r in runs if r.usage),
        "usd": sum(r.usage.usd_estimate for r in runs if r.usage),
    }
    summary, models, grid = _compare(runs)
    active = any(r.status in (RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.GRADING) for r in runs)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "tasks": dataset.list_task_ids(settings),
            "runs": runs,
            "stats": stats,
            "summary": summary,
            "models": models,
            "grid": grid,
            "active": active,
        },
    )


@router.get("/runs/{run_id}", response_class=HTMLResponse)
def run_detail(request: Request, run_id: str, settings: SettingsDep) -> HTMLResponse:
    try:
        record = run_store.load(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
    return templates.TemplateResponse(
        request,
        "run.html",
        {
            "r": record,
            "patch": _tail(record.patch_path),
            "transcript": _tail(record.transcript_path),
        },
    )
