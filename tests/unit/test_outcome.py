import json

from factory_poc.schemas.models import RunRecord, RunStatus
from factory_poc.services import outcome


def _report(tmp_path, f2p, p2p):
    d = tmp_path / "t-1"
    d.mkdir()
    (d / "report.json").write_text(json.dumps({"FAIL_TO_PASS": f2p, "PASS_TO_PASS": p2p}))


def _rec(**kw):
    return RunRecord(run_id="r", task_id="t-1", arm="copilot", model="m", status=RunStatus.DONE, **kw)


def test_status_counts_only(tmp_path):
    _report(tmp_path, {"success": ["a"], "failure": []}, {"success": ["b"], "failure": ["c"]})
    assert outcome.test_status(tmp_path, "t-1") == ("passed", "failed")


def test_empty_group_or_missing_report_is_unknown(tmp_path):
    assert outcome.test_status(tmp_path, "t-1") == ("unknown", "unknown")
    _report(tmp_path, {"success": ["a"], "failure": []}, {"success": [], "failure": []})
    assert outcome.test_status(tmp_path, "t-1") == ("passed", "unknown")


def test_categories():
    assert outcome.categorize(_rec(resolved=True), False) == "passed"
    assert (
        outcome.categorize(_rec(resolved=False, bug_tests="passed", regression_tests="failed"), False)
        == "regression"
    )
    assert outcome.categorize(_rec(resolved=False, bug_tests="failed"), False) == "failed"
    assert outcome.categorize(_rec(resolved=False), True) == "no_patch"
    assert outcome.categorize(_rec(resolved=False, timed_out=True), True) == "timeout"
    failed = RunRecord(run_id="r", task_id="t", arm="copilot", model="m", status=RunStatus.FAILED)
    assert outcome.categorize(failed, False) == "infra_error"
    cancelled = RunRecord(run_id="r", task_id="t", arm="copilot", model="m", status=RunStatus.CANCELLED)
    assert outcome.categorize(cancelled, False) is None
