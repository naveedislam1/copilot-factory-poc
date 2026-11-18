"""Server-rendered web view for the manager: tasks, runs, one run's patch and transcript."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from factory_poc.api.deps import SettingsDep
from factory_poc.services import dataset, run_store

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parents[2] / "web" / "templates")
)


def _tail(path: str | None, limit: int = 20000) -> str:
    if not path or not Path(path).is_file():
        return ""
    return Path(path).read_text(errors="replace")[-limit:]


@router.get("/", response_class=HTMLResponse)
def index(request: Request, settings: SettingsDep) -> HTMLResponse:
    runs = run_store.list_runs(settings)
    done = [r for r in runs if r.resolved is not None]
    stats = {"runs": len(runs), "graded": len(done), "resolved": sum(1 for r in done if r.resolved)}
    return templates.TemplateResponse(
        request,
        "index.html",
        {"tasks": dataset.list_task_ids(settings), "runs": runs, "stats": stats},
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
