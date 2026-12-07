"""Coarse result of a graded run: the bug-test and regression-test status, and one reporting category.

Only counts leave the evaluator report, never test names, assertions or logs. A group with no test
results at all is "unknown", not "passed".
"""

import json
from pathlib import Path

from factory_poc.schemas.models import RunRecord, RunStatus

PASSED, FAILED, UNKNOWN = "passed", "failed", "unknown"
CATEGORIES = ("passed", "regression", "failed", "no_patch", "timeout", "infra_error")
TASK_STATUSES = (
    "passed_after_correction",
    "passed_without_correction",
    "failed_regression",
    "other_failure",
    "setup_error",
)
TASK_STATUS_LABELS = {
    "passed_after_correction": "Passed after a correction",
    "passed_without_correction": "Passed without a correction",
    "failed_regression": "Failed because of a regression",
    "other_failure": "Other failure or no patch",
    "setup_error": "Setup or evaluator error",
}


def _group(report: dict, name: str) -> str:
    g = report.get(name) or {}
    ok, bad = len(g.get("success") or []), len(g.get("failure") or [])
    return FAILED if bad else PASSED if ok else UNKNOWN


def test_status(eval_dir: Path, task_id: str) -> tuple[str, str]:
    """(bug_tests, regression_tests) from the evaluator's report.json; unknown when it is missing."""
    path = eval_dir / task_id / "report.json"
    if not path.is_file():
        return UNKNOWN, UNKNOWN
    report = json.loads(path.read_text())
    return _group(report, "FAIL_TO_PASS"), _group(report, "PASS_TO_PASS")


def categorize(record: RunRecord, patch_empty: bool) -> str | None:
    """One reporting category per run, or None for a run that was cancelled or is not finished."""
    if record.status is RunStatus.FAILED:
        return "infra_error"
    if record.status is not RunStatus.DONE or record.resolved is None:
        return None
    if record.resolved:
        return "passed"
    if patch_empty:
        return "timeout" if record.timed_out else "no_patch"
    if record.bug_tests == PASSED and record.regression_tests == FAILED:
        return "regression"
    return "failed"


def task_status(record: RunRecord, repair_rounds: int | None) -> tuple[str | None, str | None]:
    """The manager's task status and, for an other failure, what kind (failed_evaluation, timeout, no_patch).

    `repair_rounds` is how many repair rounds the factory driver needed (None for a run without a driver).
    A run that was stopped by a person or is not finished has no status.
    """
    cat = record.outcome
    if cat == "infra_error":
        return "setup_error", None
    if cat == "passed":
        return ("passed_after_correction" if (repair_rounds or 0) > 0 else "passed_without_correction"), None
    if cat == "regression":
        return "failed_regression", None
    if cat in ("failed", "no_patch", "timeout"):
        detail = (
            "timeout"
            if cat == "timeout" or record.timed_out
            else ("no_patch" if cat == "no_patch" else "failed_evaluation")
        )
        return "other_failure", detail
    return None, None


def evaluation_flags(record: RunRecord) -> list[str]:
    """Flags for evaluation evidence that is incomplete. The official result is kept as it is."""
    if record.status is not RunStatus.DONE or record.resolved is None:
        return []
    flags = []
    if record.regression_tests == UNKNOWN:
        flags.append("regression tests missing, skipped or absent: regression status unknown, not passed")
    if record.bug_tests == UNKNOWN:
        flags.append("bug tests missing or absent: bug-test status unknown")
    return flags
