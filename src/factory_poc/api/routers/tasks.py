from fastapi import APIRouter, HTTPException

from factory_poc.api.deps import SettingsDep
from factory_poc.schemas.models import Task
from factory_poc.services import dataset

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[str])
def list_tasks(settings: SettingsDep) -> list[str]:
    return dataset.list_task_ids(settings)


@router.get("/{task_id}", response_model=Task)
def get_task(task_id: str, settings: SettingsDep) -> Task:
    try:
        return dataset.get_task(settings, task_id)
    except KeyError:
        raise HTTPException(404, "unknown task") from None
