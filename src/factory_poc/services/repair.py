"""The environment-repair list: runs that ended in a setup or evaluator error.

For example the task container did not start, a dependency was missing, or the evaluator crashed. Such a
run is not a failed patch and not a gap in the kit's knowledge, so the improver never sees it. It is listed
here for somebody to repair the environment and run the task again.
"""

from typing import Any

from factory_poc.config import Settings
from factory_poc.services import run_store


def setup_errors(settings: Settings) -> list[dict[str, Any]]:
    """Setup or evaluator errors that still need attention (excluded runs are treated as dealt with)."""
    return [
        {
            "run_id": r.run_id,
            "task_id": r.task_id,
            "configuration": r.configuration.value,
            "failed_stage": r.failed_stage,
            "error": r.error,
            "started_at": r.started_at.isoformat() if r.started_at else None,
        }
        for r in run_store.list_runs(settings)
        if r.task_status == "setup_error" and not r.excluded
    ]
