# ruff: noqa: E501
"""Task status, evaluation flags, the handoff record and the environment-repair list."""

import json
from pathlib import Path

import pytest

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, RunRecord, RunStatus, Task
from factory_poc.services import handoff, outcome, repair, run_store


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "experiment").mkdir()
    (tmp_path / "experiment" / "protocol.yaml").write_text("model:\n  copilot: pinned-model\n")
    s = Settings(root=tmp_path)
    s.tasks_dir.mkdir(parents=True, exist_ok=True)
    task = Task(instance_id="p__p-1", repo="p/p", created_at="2024-01-01", base_commit="abc",
                problem_statement="The sync standby is wrong.", docker_image="img")  # fmt: skip
    (s.tasks_dir / "p__p-1.json").write_text(task.model_dump_json())
    return s


def _rec(**kw):
    kw.setdefault("status", RunStatus.DONE)
    return RunRecord(run_id="r1", task_id="p__p-1", arm="copilot", model="m", **kw)


def test_five_statuses():
    assert outcome.task_status(_rec(outcome="passed"), 0) == ("passed_without_correction", None)
    assert outcome.task_status(_rec(outcome="passed"), None) == ("passed_without_correction", None)
    assert outcome.task_status(_rec(outcome="passed"), 2) == ("passed_after_correction", None)
    assert outcome.task_status(_rec(outcome="regression"), 1) == ("failed_regression", None)
    assert outcome.task_status(_rec(outcome="failed"), 1) == ("other_failure", "failed_evaluation")
    assert outcome.task_status(_rec(outcome="no_patch"), 0) == ("other_failure", "no_patch")
    assert outcome.task_status(_rec(outcome="timeout"), 0) == ("other_failure", "timeout")
    assert outcome.task_status(_rec(outcome="failed", timed_out=True), 0) == ("other_failure", "timeout")
    failed = _rec(outcome="infra_error", status=RunStatus.FAILED)
    assert outcome.task_status(failed, None) == ("setup_error", None)
    assert outcome.task_status(_rec(outcome=None, status=RunStatus.CANCELLED), None) == (None, None)
    assert set(outcome.TASK_STATUS_LABELS) == set(outcome.TASK_STATUSES)


def test_unknown_regression_status_is_flagged_not_passed():
    flags = outcome.evaluation_flags(_rec(resolved=True, bug_tests="passed", regression_tests="unknown"))
    assert len(flags) == 1 and "regression" in flags[0]
    assert outcome.evaluation_flags(_rec(resolved=True, bug_tests="passed", regression_tests="passed")) == []
    assert outcome.evaluation_flags(_rec(status=RunStatus.FAILED)) == []


def test_stop_reasons():
    ready = {"verdict": {"ready": True, "reason": "all checks passed"}, "repair_rounds": 1}
    assert handoff.stop_reason(_rec(), ready, False).startswith("patch ready")
    stalled = {"verdict": {"ready": False, "reason": "G2: nearby tests fail"}, "repair_rounds": 2}
    assert handoff.stop_reason(_rec(), stalled, False).startswith("progress stalled")
    assert handoff.stop_reason(_rec(timed_out=True), None, True).startswith("work limit reached")
    assert handoff.stop_reason(_rec(), None, True) == "session ended with no patch"
    broken = _rec(status=RunStatus.FAILED, failed_stage="grading", error="evaluator crashed")
    assert "evaluator crashed" in handoff.stop_reason(broken, None, True)


def test_handoff_record_has_five_parts_and_no_test_details(settings):
    rec = _rec(configuration=Configuration.FACTORY, resolved=False, bug_tests="passed",
               regression_tests="failed", outcome="regression", ready=True, ready_reason="ok",
               kit_version="deadbeef")  # fmt: skip
    d = run_store.run_dir(settings, rec.run_id)
    d.mkdir(parents=True)
    (d / "patch.diff").write_text("diff --git a/x b/x\n+x\n")
    (d / "eval").mkdir()
    (d / "eval" / "report.json").write_text(
        json.dumps({"FAIL_TO_PASS": {"success": ["tests/secret_test.py::t"]}})
    )
    (d / "evidence.json").write_text(json.dumps({
        "verdict": {"ready": True, "reason": "all checks passed"}, "repair_rounds": 1,
        "gates": {"G1": {"status": "pass", "detail": ""}}, "history": [{"round": 0, "failed": ["G2"]}],
        "root_cause": "because",
    }))  # fmt: skip
    handoff.write(settings, rec, d)
    assert rec.task_status == "failed_regression"
    assert rec.stop_reason.startswith("patch ready")
    data = handoff.read(d)
    assert set(data) >= {"task", "kit", "work", "feedback", "reference"}
    assert data["task"]["issue"] == "The sync standby is wrong."
    assert data["feedback"]["reason"] == "unresolved: bug test passed, regression introduced"
    assert data["feedback"]["local_checks"] == {"G1": "pass"}
    assert data["work"]["earlier_attempts"] == [{"round": 0, "failed": ["G2"]}]
    assert data["reference"]["available"] is False
    assert "secret_test" not in json.dumps(data)  # nothing from the evaluator's folder
    assert data["work"]["files"]["final_patch"] == "patch.diff"
    assert data["work"]["files"]["session_markdown"] is None  # a missing file is marked missing


def test_setup_error_gets_a_status_and_is_listed_for_repair(settings):
    rec = _rec(
        status=RunStatus.FAILED,
        outcome="infra_error",
        failed_stage="agent",
        error="[agent] container did not start",
    )
    d = run_store.run_dir(settings, rec.run_id)
    d.mkdir(parents=True)
    handoff.write(settings, rec, d)
    run_store.save(settings, rec)
    assert rec.task_status == "setup_error"
    listed = repair.setup_errors(settings)
    assert [x["run_id"] for x in listed] == ["r1"] and "did not start" in listed[0]["error"]
    rec.exclude("environment repaired")
    run_store.save(settings, rec)
    assert repair.setup_errors(settings) == []


def test_backfill_gives_old_runs_a_status_and_is_safe_to_repeat(settings):
    old = RunRecord(
        run_id="old1", task_id="p__p-1", arm="copilot", model="m", status=RunStatus.DONE, resolved=True
    )
    d = run_store.run_dir(settings, "old1")
    run_store.save(settings, old)
    (d / "patch.diff").write_text("diff --git a/x b/x\n+x\n")
    (d / "eval" / "p__p-1").mkdir(parents=True)
    (d / "eval" / "p__p-1" / "report.json").write_text(
        json.dumps({"FAIL_TO_PASS": {"success": ["a"], "failure": []}, "PASS_TO_PASS": {"success": ["b"], "failure": []}})
    )  # fmt: skip
    done = RunRecord(run_id="done1", task_id="p__p-1", arm="copilot", model="m", status=RunStatus.DONE, resolved=False,
                     outcome="failed", task_status="other_failure", status_detail="failed_evaluation")  # fmt: skip
    run_store.save(settings, done)
    stopped = RunRecord(
        run_id="stop1", task_id="p__p-1", arm="copilot", model="m", status=RunStatus.CANCELLED
    )
    run_store.save(settings, stopped)
    assert handoff.backfill(settings, dry_run=True) == {"skipped": 2, "passed_without_correction": 1}
    assert run_store.load(settings, "old1").task_status is None  # a dry run writes nothing
    assert handoff.backfill(settings) == {"skipped": 2, "passed_without_correction": 1}
    again = run_store.load(settings, "old1")
    assert again.task_status == "passed_without_correction" and again.outcome == "passed"
    assert again.bug_tests == "passed" and again.resolved is True
    assert handoff.read(d)["feedback"]["task_status"] == "passed_without_correction"
    assert handoff.backfill(settings) == {"skipped": 3}  # nothing left to do
    assert run_store.load(settings, "done1").task_status == "other_failure"  # an existing status is untouched


def test_local_commands_come_from_the_saved_session_events(tmp_path):
    from factory_poc.services import session_events

    assert session_events.local_commands(tmp_path)["captured"] is False  # nothing saved: said so, not guessed
    ev = tmp_path / "session-state" / "abc"
    ev.mkdir(parents=True)
    lines = [
        {
            "type": "tool.execution_start",
            "timestamp": "t1",
            "data": {"toolCallId": "1", "toolName": "bash", "arguments": {"command": "pytest -q"}},
        },
        {
            "type": "tool.execution_complete",
            "data": {"toolCallId": "1", "success": False, "result": {"content": "1 failed"}},
        },
        {
            "type": "tool.execution_start",
            "data": {"toolCallId": "2", "toolName": "view", "arguments": {"path": "a.py"}},
        },
        "not json",
    ]
    (ev / "events.jsonl").write_text("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines))
    got = session_events.local_commands(tmp_path)
    assert got["captured"] and len(got["commands"]) == 1  # file views are not commands
    assert got["commands"][0] == {
        "tool": "bash",
        "command": "pytest -q",
        "success": False,
        "output_tail": "1 failed",
        "time": "t1",
    }


def _kit_repo(settings: Settings) -> tuple[Path, str]:
    import subprocess

    kit = settings.kit_dir
    (kit / "skills").mkdir(parents=True)
    (kit / "knowledge").mkdir()
    (kit / "INDEX.md").write_text("# Kit index (v0)\n- `skill.reproduce`\n")
    (kit / "skills" / "reproduce.md").write_text("write a failing test first\n")
    (kit / "knowledge" / "layout.md").write_text("project layout\n")
    env = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(kit)]
    subprocess.run([*env[:5], "init", "-q"], check=True, cwd=kit)  # noqa: S603
    subprocess.run([*env, "add", "-A"], check=True)  # noqa: S603
    subprocess.run([*env, "commit", "-qm", "v0"], check=True)  # noqa: S603
    sha = subprocess.run(
        [*env, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()  # noqa: S603
    return kit, sha


def test_handoff_lists_what_the_kit_offered_at_the_version_used(settings):
    _, sha = _kit_repo(settings)
    rec = _rec(outcome="passed", configuration=Configuration.FACTORY, kit_version=sha)
    avail = handoff.build(settings, rec, settings.runs_dir / "r1")["kit"]["available_to_the_agent"]
    assert "Kit index (v0)" in avail["index"]
    assert avail["files_by_folder"]["skills"] == ["skills/reproduce.md"]
    assert avail["files_by_folder"]["knowledge"] == ["knowledge/layout.md"]
    # a later lesson changes the kit, but this run still shows what it had
    (settings.kit_dir / "knowledge" / "layout.md").write_text("changed\n")
    again = handoff.build(settings, rec, settings.runs_dir / "r1")["kit"]["available_to_the_agent"]
    assert again == avail


def test_handoff_says_plain_copilot_has_no_kit(settings):
    rec = _rec(outcome="passed")
    avail = handoff.build(settings, rec, settings.runs_dir / "r1")["kit"]["available_to_the_agent"]
    assert "no kit" in avail["note"]
