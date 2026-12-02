"""Coarse result of a graded run: the bug-test and regression-test status, and one reporting category.

Only counts leave the evaluator report, never test names, assertions or logs. A group with no test
results at all is "unknown", not "passed".
"""

import json
from pathlib import Path

from factory_poc.schemas.models import RunRecord, RunStatus

PASSED, FAILED, UNKNOWN = "passed", "failed", "unknown"
CATEGORIES = ("passed", "regression", "failed", "no_patch", "timeout", "infra_error")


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
