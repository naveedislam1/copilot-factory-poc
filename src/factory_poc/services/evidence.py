"""What the improver may learn from: evidence files of failed factory runs and of passes that needed a repair.

`evidence_for(up_to)` reads only runs/<run>/evidence.json for runs of the tasks up to and including `up_to`,
in the experiment's task order, oldest first (the learning factory learns only from tasks it has already
tested). It keeps the most recent failures, so one lesson is not asked to digest the whole history. It never
opens anything outside the runs folder, and it raises if a path points at the answer key.
"""

import json
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, RunStatus, Stage
from factory_poc.services import dataset, run_store

MAX_EVIDENCE_RUNS = 6  # the latest failures the improver is shown (the failure that triggered it included)


class EvidenceFirewall(ValueError):
    """Raised when evidence would be read from the answer key or from outside the runs folder."""


def _read_evidence(settings: Settings, run_id: str) -> dict[str, Any] | None:
    path = (run_store.run_dir(settings, run_id) / "evidence.json").resolve()
    runs_root = settings.runs_dir.resolve()
    if "answer-key" in path.parts or runs_root not in path.parents:
        raise EvidenceFirewall(f"refusing to read {path}: evidence comes only from the runs folder")
    return json.loads(path.read_text()) if path.is_file() else None


def was_corrected(r: Any, ev: dict[str, Any] | None) -> bool:
    """A graded pass that needed at least one repair round: the earlier failure is worth learning from."""
    return bool(r.resolved) and bool(ev) and (ev.get("repair_rounds") or 0) > 0


def _all_ids(settings: Settings) -> list[str]:
    return [t.instance_id for t in dataset.ordered_tasks(settings)]


def evidence_for(
    settings: Settings,
    up_to_task_id: str,
    stages: tuple[Stage, ...] = (Stage.MAIN,),
    failures_only: bool = True,
    limit: int = MAX_EVIDENCE_RUNS,
    scope_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Evidence of graded, counted factory runs for tasks up to `up_to_task_id`, oldest first.

    When there are more than `limit` of them, the latest `limit` are kept. `scope_ids` replaces the default
    task list (all tasks, oldest to latest) with a given one in its own order, for example one cluster.
    """
    ids = list(scope_ids) if scope_ids is not None else _all_ids(settings)
    if up_to_task_id not in ids:
        raise ValueError(f"unknown task {up_to_task_id}")
    allowed = ids[: ids.index(up_to_task_id) + 1]
    out = []
    for r in run_store.list_runs(settings):
        if (
            r.task_id in allowed
            and r.configuration in (Configuration.FACTORY, Configuration.LEARNING_FACTORY)
            and r.status is RunStatus.DONE
            and not r.excluded
            and r.stage in stages
            and r.resolved is not None
        ):
            ev = _read_evidence(settings, r.run_id)
            if ev is not None and (r.resolved is False or not failures_only or was_corrected(r, ev)):
                out.append(
                    {
                        "run_id": r.run_id,
                        "task_id": r.task_id,
                        "resolved": r.resolved,
                        "outcome": r.outcome,
                        "bug_tests": r.bug_tests,
                        "regression_tests": r.regression_tests,
                        "evidence": ev,
                    }
                )
    out.sort(key=lambda e: (allowed.index(e["task_id"]), e["run_id"]))
    return out[-limit:] if limit else out
