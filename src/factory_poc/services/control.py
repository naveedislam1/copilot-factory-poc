"""Run control from the UI: stop, exclude, and recovery of runs a restart left half-finished."""

import subprocess
from datetime import UTC, datetime

from factory_poc.config import Settings
from factory_poc.schemas.models import RunRecord, RunStatus
from factory_poc.services import run_store

ACTIVE = (RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.GRADING)


def container_name(run_id: str) -> str:
    return f"poc-{run_id}".replace("_", "-")


def stop_run(settings: Settings, run_id: str) -> RunRecord:
    """Ask a queued or running run to stop. A stopped run is cancelled and counts nowhere."""
    from factory_poc.services import pipeline

    record = run_store.load(settings, run_id)
    if record.status not in ACTIVE:
        raise ValueError(f"run is {record.status.value}, nothing to stop")
    d = run_store.run_dir(settings, run_id)
    (d / "stop.requested").write_text(datetime.now(UTC).isoformat())
    future = pipeline.futures.get(run_id)
    waiting = record.status is RunStatus.QUEUED and (future is None or future.cancel())
    if waiting:  # still in the queue: nothing started yet
        record.status = RunStatus.CANCELLED
        record.error = "stopped by user before it started"
        run_store.save(settings, record)
        return record
    subprocess.run(["docker", "kill", container_name(run_id)], check=False, capture_output=True)
    return run_store.load(settings, run_id)


def exclude_run(settings: Settings, run_id: str, reason: str) -> RunRecord:
    if not reason.strip():
        raise ValueError("a reason is required")
    record = run_store.load(settings, run_id)
    record.exclude(reason.strip())
    run_store.save(settings, record)
    return record


def include_run(settings: Settings, run_id: str) -> RunRecord:
    record = run_store.load(settings, run_id)
    record.excluded = False
    record.exclusion_reason = None
    run_store.save(settings, record)
    return record


def recover_orphans(settings: Settings) -> int:
    """At startup nothing can be running yet: runs saved as active were killed with the old process."""
    n = 0
    for r in run_store.list_runs(settings):
        if r.status in ACTIVE:
            r.status = RunStatus.FAILED
            r.failed_stage = r.failed_stage or "interrupted"
            r.error = "interrupted: the service restarted while this run was active"
            run_store.save(settings, r)
            n += 1
    return n
