"""Run records as JSON files: runs/<run_id>/record.json."""

import threading
from datetime import UTC, datetime
from pathlib import Path

from factory_poc.config import Settings
from factory_poc.schemas.models import RunRecord

_lock = threading.Lock()


def new_run_id(task_id: str, run_number: int, configuration: str, stage: str, kit: str) -> str:
    """Readable and sortable by start time: <UTC time>-<configuration>-<stage>-<kit>-<task>-r<repetition>.

    For example 20261202T120301-learning_factory-main-v2-patroni__patroni-3426-r1. The folder name is only a
    label: record.json is the authority for every field.
    """
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    return f"{stamp}-{configuration}-{stage}-{kit}-{task_id}-r{run_number}"


def run_dir(settings: Settings, run_id: str) -> Path:
    return settings.runs_dir / run_id


def save(settings: Settings, record: RunRecord) -> None:
    d = run_dir(settings, record.run_id)
    d.mkdir(parents=True, exist_ok=True)
    with _lock:
        (d / "record.json").write_text(record.model_dump_json(indent=2))


def load(settings: Settings, run_id: str) -> RunRecord:
    path = run_dir(settings, run_id) / "record.json"
    if not path.is_file():
        raise KeyError(run_id)
    return RunRecord.model_validate_json(path.read_text())


def list_runs(settings: Settings) -> list[RunRecord]:
    records = []
    for p in settings.runs_dir.glob("*/record.json"):
        records.append(RunRecord.model_validate_json(p.read_text()))
    return sorted(records, key=lambda r: r.run_id, reverse=True)
