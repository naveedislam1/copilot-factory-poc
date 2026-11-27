"""What the improver may learn from: the evidence files of failed factory runs in one cluster.

`evidence_for(cluster, up_to)` reads only runs/<run>/evidence.json for runs of the cluster's tasks up to and
including `up_to` (the learning factory learns only from tasks it has already tested). It never opens
anything outside the runs folder, and it raises if a path points at the answer key.
"""

import json
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, RunStatus, Stage
from factory_poc.services import clustering, run_store


class EvidenceFirewall(ValueError):
    """Raised when evidence would be read from the answer key or from outside the runs folder."""


def _read_evidence(settings: Settings, run_id: str) -> dict[str, Any] | None:
    path = (run_store.run_dir(settings, run_id) / "evidence.json").resolve()
    runs_root = settings.runs_dir.resolve()
    if "answer-key" in path.parts or runs_root not in path.parents:
        raise EvidenceFirewall(f"refusing to read {path}: evidence comes only from the runs folder")
    return json.loads(path.read_text()) if path.is_file() else None


def evidence_for(
    settings: Settings,
    cluster_id: str,
    up_to_task_id: str,
    stages: tuple[Stage, ...] = (Stage.MAIN,),
    failures_only: bool = True,
    allow_draft: bool = False,
) -> list[dict[str, Any]]:
    """Evidence of graded, counted factory runs for tasks up to `up_to_task_id`, oldest first."""
    doc = clustering.read_frozen(settings)
    if doc is None and allow_draft:
        doc = clustering.read_draft(settings)
    if doc is None:
        raise ValueError("clusters are not frozen yet")
    if doc.get("intact") is False:
        raise ValueError("the frozen clusters file was changed after it was frozen")
    cluster = next((c for c in doc["clusters"] if c["cluster_id"] == cluster_id), None)
    if cluster is None:
        raise ValueError(f"unknown cluster {cluster_id}")
    ids = list(cluster["task_ids"])
    if up_to_task_id not in ids:
        raise ValueError(f"{up_to_task_id} is not in cluster {cluster_id}")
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
            and (r.resolved is False or not failures_only)
        ):
            ev = _read_evidence(settings, r.run_id)
            if ev is not None:
                out.append({"run_id": r.run_id, "task_id": r.task_id, "resolved": r.resolved, "evidence": ev})
    out.sort(key=lambda e: (allowed.index(e["task_id"]), e["run_id"]))
    return out
