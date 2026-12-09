# ruff: noqa: E501
"""The outer loop v2: candidate record, outcomes, reference input, claims check, automatic update, revert."""

import json
from pathlib import Path

import pytest
from test_lessons import _fake_improver, _run
from test_lessons import settings as settings  # noqa: F401  (shared fixture)

from factory_poc.config import Settings
from factory_poc.schemas.models import LessonStatus
from factory_poc.services import kitstore, lessons, orchestrator, reference

EDIT = {"knowledge/slots.md": "# slots\nline one\nCheck replica slots too.\n"}
CAND = {
    "outcome": "change",
    "observed": "The agent skipped the replica side.",
    "hypothesis": "It only read the primary code path.",
    "exact_change": "Added a line about checking replica slots.",
    "expected_behavior": "It checks both sides before finishing.",
    "applicability": "Tasks that change replication slot handling.",
    "generality": "repo",
    "trigger": "The issue is about which side of replication a change applies to.",
    "required_checks": ["Find the primary-side code path.", "Find the replica-side code path and compare."],
    "regression_tests": "One test for each side.",
}


def _improver(
    edit: dict[str, str], cand: dict | None, summary: str = "Check slots first\nThe agent skipped it."
):
    base = _fake_improver(edit, summary=summary)

    def run(s: Settings, out: Path, work: Path, token: str, model: str) -> float:
        credits = base(s, out, work, token, model)
        if cand is not None:
            (out / "candidate.json").write_text(json.dumps(cand))
        return credits

    return run


def _propose(settings: Settings, monkeypatch, edit, cand, **kw):
    _run(settings, "r1", 1, False)
    monkeypatch.setattr(lessons, "_run_improver", _improver(edit, cand, **kw))
    return lessons.propose(settings, "patroni__patroni-1", "tok")


def test_candidate_record_is_kept_in_four_parts(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    assert lesson.status is LessonStatus.PROPOSED
    assert lesson.observed == CAND["observed"] and lesson.hypothesis == CAND["hypothesis"]
    assert (
        lesson.exact_change == CAND["exact_change"] and lesson.expected_behavior == CAND["expected_behavior"]
    )


def test_applicability_is_kept_with_the_lesson(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    assert lesson.applicability == CAND["applicability"]
    assert lessons.load(settings, lesson.lesson_id).applicability == CAND["applicability"]


def test_without_candidate_file_the_summary_fills_the_record(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, EDIT, None)
    assert lesson.status is LessonStatus.PROPOSED and lesson.observed == "The agent skipped it."
    assert lesson.hypothesis == lessons.NOT_STATED


def test_an_incomplete_candidate_record_is_rejected(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, EDIT, {**CAND, "hypothesis": ""})
    assert (
        lesson.status is LessonStatus.REJECTED
        and "incomplete candidate record: hypothesis" in lesson.rejected_reason
    )
    assert kitstore.is_clean(settings)


@pytest.mark.parametrize("outcome", ["no_change", "needs_investigation"])
def test_no_change_and_needs_investigation_are_outcomes_not_failures(settings, monkeypatch, outcome):
    lesson = _propose(
        settings, monkeypatch, {}, {"outcome": outcome, "reason": "the kit already covers it"}, summary=""
    )
    expected = LessonStatus.NO_CHANGE if outcome == "no_change" else LessonStatus.NEEDS_INVESTIGATION
    assert lesson.status is expected and lesson.outcome_reason == "the kit already covers it"
    assert lesson.rejected_reason is None and lesson.branch is None and kitstore.is_clean(settings)
    assert "lesson/L001" not in kitstore.git(settings.root / "kit", "branch")


@pytest.mark.parametrize(
    "text",
    [
        "Matches what the hidden tests check",
        "the benchmark expects this",
        "as in the real fix",
        "see the pull request",
    ],
)
def test_claims_about_hidden_tests_or_the_real_fix_are_rejected(settings, monkeypatch, text):
    lesson = _propose(settings, monkeypatch, EDIT, {**CAND, "observed": text})
    assert lesson.status is LessonStatus.REJECTED and lesson.rejected_reason.startswith("claims check")
    assert kitstore.is_clean(settings)


def test_the_improver_reads_handoff_and_reference_after_scoring(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    text = (settings.runs_dir / "_lessons" / "L001" / "out" / "evidence" / "evidence.md").read_text()
    assert "# Reference for Run 1" in text and "Reference diff" in text
    assert lesson.reference_used and "Provenance only" in lesson.source_note
    assert reference.development_tasks(settings) == {"patroni__patroni-1"}
    kit_text = "".join(p.read_text() for p in (settings.root / "kit").rglob("*.md"))
    assert "Provenance" not in kit_text  # the source stays out of the kit


def test_reference_is_not_given_when_turned_off(settings, monkeypatch):
    settings.learn_use_reference = False
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    text = (settings.runs_dir / "_lessons" / "L001" / "out" / "evidence" / "evidence.md").read_text()
    assert "# Reference for" not in text and not lesson.reference_used
    assert reference.development_tasks(settings) == set()


def test_applying_keeps_the_previous_kit_and_reverting_restores_it(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    done = lessons.approve(settings, lesson.lesson_id)
    assert done.previous_kit_version == "v0" and done.previous_commit_sha and done.kit_version_after == "v1"
    slots = settings.root / "kit" / "knowledge" / "slots.md"
    assert "Check replica slots too." in slots.read_text()

    rev = lessons.revert(settings, "L001", "made things worse")
    assert rev.status is LessonStatus.REVERTED and rev.reverted_reason == "made things worse"
    assert "Check replica slots too." not in slots.read_text()
    assert kitstore.is_clean(settings) and kitstore.next_version(settings) == "v3"  # v1 lesson, v2 reversal
    assert kitstore.git(settings.root / "kit", "rev-parse", "v1").strip() == done.commit_sha  # still there
    assert rev.revert_after_task_id == "patroni__patroni-1"

    order = orchestrator.task_order(settings)
    kits = orchestrator.expected_kits(settings, order, False)
    assert kits[order[1]] == rev.revert_commit_sha  # tasks after the reversal use the reversed kit
    assert kits[order[1]] != done.commit_sha

    with pytest.raises(ValueError):  # only an applied lesson can be reversed
        lessons.revert(settings, "L001")


def test_the_loop_continues_when_there_is_nothing_to_learn_from(settings):
    from test_orchestrator import _failed_run_on_v0

    _failed_run_on_v0(settings)
    act = orchestrator.advance(settings, "tok", poll=0, propose=lambda *a, **k: None)
    lesson = lessons.load(settings, act.lesson_id)
    assert lesson.status is LessonStatus.NEEDS_INVESTIGATION and "no usable" in lesson.outcome_reason
    assert orchestrator.next_action(settings).kind != "blocked"


def test_pages_and_reference_api(settings, monkeypatch):
    from fastapi.testclient import TestClient

    from factory_poc.api.deps import get_settings
    from factory_poc.main import create_app

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    c = TestClient(app)
    # nothing is scored yet: the reference of a task stays hidden
    assert c.get("/api/tasks/patroni__patroni-1/reference").status_code == 403

    lesson = _propose(settings, monkeypatch, EDIT, CAND)  # scores task 1 and collects its reference
    assert c.get("/api/tasks/patroni__patroni-1/reference").json()["task_id"] == "patroni__patroni-1"
    assert c.get("/api/tasks/patroni__patroni-2/reference").status_code == 403  # a later task: still hidden

    lessons_page = c.get("/lessons").text
    assert (
        "Observed" in lessons_page
        and "Benchmark result" in lessons_page
        and "Development data" in lessons_page
    )
    assert lesson.lesson_id in lessons_page
    results = c.get("/results").text
    assert "Task status" in results and "Passed after correction" in results and "Development data" in results
    tasks = c.get("/tasks").text
    assert "Environment repair" in tasks and "Nothing to repair" in tasks
    assert (
        'value="factory' not in tasks and "Factory on kit v0" not in tasks
    )  # setup 2 is not offered as a first run
    assert "optional run for later" in results  # setup 2 is described as optional on the results page
    run_dir = settings.runs_dir / "r1"
    assert c.get("/api/runs/r1/session").status_code == 404  # nothing saved: marked missing, not recreated
    (run_dir / "session.md").write_text("# a saved session\n")
    assert c.get("/api/runs/r1/session").text.startswith("# a saved session")
    assert c.get("/api/runs/r1/snapshots").status_code == 404
    assert c.get("/api/runs/nope/session").status_code == 404
    (
        settings.runs_dir / "r1" / "evidence.json"
    ).unlink()  # the fake evidence is too sparse for the factory block
    run = c.get("/runs/r1").text
    assert "Reference (after scoring)" in run and "development data" in run
    assert "Session (readable)" in run and "/api/runs/r1/session" in run and "Snapshots" in run
    assert c.get("/runs/r1/report").status_code == 200
    assert "development data" in c.get("/runs/r1/report").text.lower()


def test_structured_fields_are_kept_with_the_lesson(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    assert lesson.generality == "repo" and lesson.trigger == CAND["trigger"]
    assert (
        lesson.required_checks == CAND["required_checks"]
        and lesson.regression_tests == CAND["regression_tests"]
    )
    assert lessons.load(settings, lesson.lesson_id).required_checks == CAND["required_checks"]


@pytest.mark.parametrize("part", ["trigger", "required_checks", "generality"])
def test_a_candidate_without_the_structured_parts_is_rejected(settings, monkeypatch, part):
    lesson = _propose(settings, monkeypatch, EDIT, {**CAND, part: ""})
    assert lesson.status is LessonStatus.REJECTED and part in lesson.rejected_reason


def test_generality_must_be_general_or_repo(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, EDIT, {**CAND, "generality": "sometimes"})
    assert lesson.status is LessonStatus.REJECTED and "generality must be" in lesson.rejected_reason


def test_a_general_lesson_cannot_go_in_the_repository_knowledge(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, EDIT, {**CAND, "generality": "general"})
    assert lesson.status is LessonStatus.REJECTED and "wrong place" in lesson.rejected_reason


def test_a_repo_lesson_cannot_go_in_the_general_habits(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, {"companion/engineering.md": "# e\nCheck both sides.\n"}, CAND)
    assert lesson.status is LessonStatus.REJECTED and "wrong place" in lesson.rejected_reason
