from fastapi import APIRouter, HTTPException

from factory_poc.api.deps import SettingsDep
from factory_poc.schemas.models import RunRecord, RunRequest
from factory_poc.services import pipeline, run_store

router = APIRouter(prefix="/runs", tags=["runs"])


@router.post("", response_model=RunRecord, status_code=202)
def start_run(req: RunRequest, settings: SettingsDep) -> RunRecord:
    """Queue a run and return at once; poll GET /runs/{id}. A run takes many minutes."""
    try:
        return pipeline.create_run(settings, req)
    except KeyError:
        raise HTTPException(404, "unknown task") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("", response_model=list[RunRecord])
def list_runs(settings: SettingsDep) -> list[RunRecord]:
    return run_store.list_runs(settings)


@router.get("/{run_id}", response_model=RunRecord)
def get_run(run_id: str, settings: SettingsDep) -> RunRecord:
    try:
        return run_store.load(settings, run_id)
    except KeyError:
        raise HTTPException(404, "unknown run") from None
