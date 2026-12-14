# ruff: noqa: E501
"""The outer loop v2: candidate record, outcomes, reference input, claims check, automatic update, revert."""

import json
from pathlib import Path

import pytest
from test_lessons import _fake_improver, _run
from test_lessons import settings as settings  # noqa: F401  (shared fixture)

from factory_poc.config import Settings
from factory_poc.schemas.models import LessonStatus, RunStatus
from factory_poc.services import kitstore, lessons, orchestrator, reference, run_store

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
    assert "Benchmark result" in lessons_page and "Development data" not in lessons_page
    assert (
        f'href="/lessons/{lesson.lesson_id}"' in lessons_page
    )  # the Lesson column links to the lesson's own page
    assert "Observed" not in lessons_page  # the lesson text is not on the list page any more
    detail = c.get(f"/lessons/{lesson.lesson_id}").text
    assert "Observed" in detail and lesson.lesson_id in detail
    assert "What the change does" in detail and "Lines added" in detail
    assert 'href="/kit"' in detail and "/kit?file=" in detail
    assert c.get("/lessons/L999").status_code == 404
    row = next(r for r in orchestrator.status(settings)["tasks"] if r["task_id"] == "patroni__patroni-1")
    assert "kit_version" in row and row["kit_after"] is None  # the lesson is not applied yet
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


def _two_step_improver(first_cand, second_cand):
    """The improver answers the first call with one candidate and the second call with another."""
    calls = []

    def run(s, out, work, token, model):
        base = _fake_improver(EDIT)
        credits = base(s, out, work, token, model)
        calls.append((out / "prompt.txt").read_text())
        (out / "candidate.json").write_text(json.dumps(first_cand if len(calls) == 1 else second_cand))
        return credits

    run.calls = calls
    return run


def test_a_fixable_rejection_gets_one_more_attempt_with_the_reason(settings, monkeypatch):
    _run(settings, "r1", 1, False)
    fake = _two_step_improver({**CAND, "trigger": ""}, CAND)
    monkeypatch.setattr(lessons, "_run_improver", fake)
    second = lessons.propose(settings, "patroni__patroni-1", "tok")
    assert len(fake.calls) == 2 and "YOUR PREVIOUS ATTEMPT WAS REJECTED" in fake.calls[1]
    assert "trigger" in fake.calls[1] and "YOUR PREVIOUS ATTEMPT" not in fake.calls[0]
    first = lessons.load(settings, second.revises)
    assert first.status is LessonStatus.REJECTED  # kept as history
    assert second.status is LessonStatus.PROPOSED and second.revises == first.lesson_id


def test_a_second_rejection_is_final(settings, monkeypatch):
    _run(settings, "r1", 1, False)
    fake = _two_step_improver({**CAND, "trigger": ""}, {**CAND, "trigger": ""})
    monkeypatch.setattr(lessons, "_run_improver", fake)
    second = lessons.propose(settings, "patroni__patroni-1", "tok")
    assert len(fake.calls) == 2 and second.status is LessonStatus.REJECTED


def test_an_empty_change_is_not_retried(settings, monkeypatch):
    lesson = _propose(settings, monkeypatch, {}, None, summary="")
    assert lesson.status is LessonStatus.REJECTED and lesson.revises is None


def test_the_improver_is_shown_the_lessons_that_already_exist(settings, monkeypatch):
    first = _propose(settings, monkeypatch, EDIT, CAND)
    lessons.approve(settings, first.lesson_id)
    _run(settings, "r2", 2, False)
    seen = {}

    def run(s, out, work, token, model):
        seen["text"] = (out / "evidence" / "existing_lessons.md").read_text()
        return 0.0

    monkeypatch.setattr(lessons, "_run_improver", run)
    lessons.propose(settings, "patroni__patroni-2", "tok")
    assert (
        first.title in seen["text"] or first.lesson_id in seen["text"] or "No existing lesson" in seen["text"]
    )


# ---- replay validation -------------------------------------------------------------------------------------


def _validating(settings: Settings) -> None:
    (settings.root / "experiment" / "protocol.yaml").write_text(
        "model:\n  copilot: pinned-model\nlearning:\n  validate_lessons: true\n"
    )


def _replay_gives(settings: Settings, resolved: bool | None, status="done"):
    """A replacement for the function that starts the replay run: it records a finished run."""
    from test_lessons import _run

    from factory_poc.schemas.models import Stage

    seen = {}

    def start(replay_settings, task_id, commit):
        seen.update(task_id=task_id, commit=commit, kit=replay_settings.kit_dir)
        _run(settings, "replay1", int(task_id.rsplit("-", 1)[1]), bool(resolved), stage=Stage.LEARNING_DEV)
        r = run_store.load(settings, "replay1")
        r.resolved = resolved
        r.status = RunStatus(status)
        run_store.save(settings, r)
        return r

    start.seen = seen
    return start


def test_a_lesson_that_fixes_its_own_task_is_marked_fixed(settings, monkeypatch):
    from factory_poc.services import replay

    _validating(settings)
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    start = _replay_gives(settings, True)
    out = replay.validate(settings, lesson, poll=0, start=start)
    assert (
        out.status is LessonStatus.PROPOSED
        and out.validation == "fixed"
        and out.validation_run_id == "replay1"
    )
    assert start.seen["task_id"] == "patroni__patroni-1" and start.seen["kit"] != settings.kit_dir
    assert lessons.load(settings, lesson.lesson_id).validation == "fixed"


def test_a_lesson_that_changes_nothing_is_still_applied_but_marked(settings, monkeypatch):
    from factory_poc.services import replay

    _validating(settings)
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    out = replay.validate(settings, lesson, poll=0, start=_replay_gives(settings, False))
    assert out.status is LessonStatus.PROPOSED and out.validation == "no_effect"


def test_a_lesson_that_breaks_a_passing_task_is_rejected(settings, monkeypatch):
    from factory_poc.services import replay

    _validating(settings)
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    src = run_store.load(settings, "r1")
    src.resolved = (
        True  # the source task had passed (it was only learned from because a repair round was needed)
    )
    run_store.save(settings, src)
    out = replay.validate(settings, lesson, poll=0, start=_replay_gives(settings, False))
    assert out.status is LessonStatus.REJECTED and "replay check" in out.rejected_reason
    assert out.validation == "regression" and kitstore.is_clean(settings)


def test_a_replay_that_cannot_finish_is_skipped_not_a_rejection(settings, monkeypatch):
    from factory_poc.services import replay

    _validating(settings)
    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    out = replay.validate(settings, lesson, poll=0, start=_replay_gives(settings, None, status="failed"))
    assert out.status is LessonStatus.PROPOSED and out.validation == "skipped"


def test_validation_is_off_unless_the_protocol_turns_it_on(settings, monkeypatch):
    from factory_poc.services import replay

    lesson = _propose(settings, monkeypatch, EDIT, CAND)
    called = []
    out = replay.validate(settings, lesson, poll=0, start=lambda *a: called.append(a))
    assert out.validation == "skipped" and not called


# ---- held-out tasks ----------------------------------------------------------------------------------------


def test_held_out_tasks_are_run_once_on_the_final_kit_after_learning(settings):
    from test_lessons import _run

    (settings.root / "experiment" / "protocol.yaml").write_text(
        "model:\n  copilot: pinned-model\nheld_out_tasks: [patroni__patroni-2]\n"
    )
    assert orchestrator.task_order(settings) == [f"patroni__patroni-{i}" for i in (1, 3, 4)]
    with pytest.raises(ValueError, match="not finished"):
        orchestrator.run_held_out(settings, poll=0, log=lambda _m: None)
    v0 = orchestrator._v0_commit(settings)  # noqa: SLF001
    for rid, n in (("a", 1), ("c", 3), ("d", 4)):
        _run(settings, rid, n, True)
        r = run_store.load(settings, rid)
        r.kit_version = v0
        run_store.save(settings, r)
    started = []

    def start(s, task_id, practice):
        started.append(task_id)
        _run(s, "held", 2, False)
        r = run_store.load(s, "held")
        r.kit_version = kitstore.head_commit(s)
        run_store.save(s, r)
        return r

    done = orchestrator.run_held_out(settings, poll=0, log=lambda _m: None, start_run=start)
    assert done == started == ["patroni__patroni-2"]
    assert (
        orchestrator.run_held_out(settings, poll=0, log=lambda _m: None, start_run=start) == []
    )  # not repeated


def test_a_budget_message_from_the_improver_is_an_error_not_a_lesson(settings, monkeypatch):
    _run(settings, "r1", 1, False)

    def refused(s, out, work, token, model):
        (out / "stderr.txt").write_text("Your organization or enterprise has exceeded its Copilot budget.")
        return 0.0

    monkeypatch.setattr(lessons, "_run_improver", refused)
    with pytest.raises(RuntimeError, match="budget"):
        lessons.propose(settings, "patroni__patroni-1", "tok")
    assert lessons.list_lessons(settings) == []


def test_a_diff_is_shown_as_before_and_after() -> None:
    from factory_poc.api.routers.pages import diff_files

    diff = (
        "diff --git a/companion/engineering.md b/companion/engineering.md\n--- a/companion/engineering.md\n"
        "+++ b/companion/engineering.md\n@@ -7,3 +7,4 @@\n - kept line\n"
        "-- Avoid new dependencies.\n-  Check the runtime.\n"
        "+- Never add a dependency.\n+  Gate on the version.\n"
        "diff --git a/knowledge/cases.md b/knowledge/cases.md\n--- a/knowledge/cases.md\n+++ b/knowledge/cases.md\n"
        "@@ -6,3 +6,5 @@\n   old\n+- Area: zip files.\n+  Symptom: missing.\n"
    )
    eng, cases = diff_files(diff)
    assert eng["changes"] == [
        {
            "before": ["- Avoid new dependencies. Check the runtime."],
            "after": ["- Never add a dependency. Gate on the version."],
        }
    ]
    assert cases["changes"] == [{"before": [], "after": ["- Area: zip files. Symptom: missing."]}]
    assert (eng["added"], eng["removed"], cases["added"]) == (2, 2, 2)
