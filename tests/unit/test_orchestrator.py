# ruff: noqa: E501
"""Step 9: the learning orchestrator, with fake runs and a fake improver (real git, real files)."""

from pathlib import Path

import pytest
from test_lessons import settings as settings  # noqa: F401  (shared fixture)

from factory_poc.config import Settings
from factory_poc.schemas.models import (
    Configuration,
    Lesson,
    LessonKind,
    LessonStatus,
    RunRecord,
    RunStatus,
    Stage,
    Usage,
)
from factory_poc.services import kitstore, lessons, orchestrator, run_store


def _fake_runs(results: dict[int, bool]):
    """A start_run that records a finished run at once. results: task number -> resolved."""
    made: list[tuple[str, str]] = []

    def start(s: Settings, task_id: str, practice: bool) -> RunRecord:
        n = int(task_id.rsplit("-", 1)[1])
        learned = orchestrator.kit_has_learned(s)
        r = RunRecord(
            run_id=f"r{len(made) + 1:02d}", task_id=task_id, arm="copilot", model="m", status=RunStatus.DONE,
            configuration=Configuration.LEARNING_FACTORY if learned else Configuration.FACTORY,
            stage=orchestrator.stage_for(practice), resolved=results[n], kit_version=kitstore.head_commit(s),
        )  # fmt: skip
        run_store.save(s, r)
        made.append((task_id, r.configuration.value))
        return r

    start.made = made  # type: ignore[attr-defined]
    return start


def _fake_propose(settings: Settings, up_to: str, token: str, **kw: object) -> Lesson:
    lesson = Lesson(lesson_id=lessons.next_id(settings), source_task_ids=[up_to],
                    source_run_ids=[], kind=LessonKind.KNOWLEDGE, files=[], branch=None, trigger_task_id=up_to,
                    title="t", practice=bool(kw.get("practice")))  # fmt: skip
    lessons.save(settings, lesson)
    return lesson


def test_runs_tasks_in_order_and_stops_for_approval_after_a_wrong_fix(settings: Settings) -> None:  # noqa: F811
    settings.learn_auto_approve = False  # manual mode: the lesson waits
    start = _fake_runs({1: True, 2: False, 3: True, 4: True})
    act = orchestrator.drive(
        settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose
    )
    assert [t for t, _ in start.made] == ["patroni__patroni-1", "patroni__patroni-2"]
    assert act.kind == "wait_approval" and act.lesson_id == "L001"


def test_a_pass_that_needed_a_repair_also_asks_the_improver(settings: Settings) -> None:  # noqa: F811
    import json

    start = _fake_runs(dict.fromkeys(range(1, 30), True))
    act = orchestrator.drive(
        settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose
    )
    assert act.kind == "finished"  # clean passes: no lesson was asked for
    r = run_store.load(settings, "r01")
    (run_store.run_dir(settings, "r01") / "evidence.json").write_text(json.dumps({"repair_rounds": 2}))
    assert orchestrator.next_action(settings) == orchestrator.Action("propose", r.task_id)


def test_resumes_after_approval_and_uses_the_learning_configuration(settings: Settings) -> None:  # noqa: F811
    start = _fake_runs({1: True, 2: False, 3: True, 4: True})
    orchestrator.drive(settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose)
    les = lessons.load(settings, "L001")
    les.status, les.commit_sha = LessonStatus.APPROVED, kitstore.head_commit(settings)  # as if approved
    lessons.save(settings, les)
    act = orchestrator.drive(
        settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose
    )
    assert act.kind == "finished"
    assert start.made[2:] == [
        ("patroni__patroni-3", "learning_factory"),
        ("patroni__patroni-4", "learning_factory"),
    ]
    assert start.made[0][1] == "factory"  # before any lesson the kit is v0


def test_never_repeats_a_finished_step_and_reuses_existing_factory_runs(settings: Settings) -> None:  # noqa: F811
    first = _fake_runs({1: True, 2: True, 3: True, 4: True})
    orchestrator.drive(settings, "tok", poll=0, log=lambda _m: None, start_run=first, propose=_fake_propose)
    again = _fake_runs({1: True, 2: True, 3: True, 4: True})
    act = orchestrator.drive(
        settings, "tok", poll=0, log=lambda _m: None, start_run=again, propose=_fake_propose
    )
    assert act.kind == "finished" and again.made == [] and len(first.made) == 4


def test_a_rejected_lesson_is_not_asked_for_again(settings: Settings) -> None:  # noqa: F811
    start = _fake_runs({1: False, 2: True, 3: True, 4: True})
    orchestrator.drive(settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose)
    lessons.reject  # noqa: B018
    les = lessons.load(settings, "L001")
    les.status, les.rejected_reason = LessonStatus.REJECTED, "no"
    lessons.save(settings, les)
    act = orchestrator.drive(
        settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose
    )
    assert act.kind == "finished" and len(lessons.list_lessons(settings)) == 1
    assert not orchestrator.kit_has_learned(settings)  # a rejected lesson changes nothing


def test_stops_when_a_task_keeps_failing_to_run(settings: Settings) -> None:  # noqa: F811
    for i in (1, 2):
        run_store.save(settings, RunRecord(run_id=f"b{i}", task_id="patroni__patroni-1", arm="copilot", model="m",
                                           status=RunStatus.FAILED, configuration=Configuration.FACTORY, stage=Stage.MAIN))  # fmt: skip
    act = orchestrator.next_action(settings)
    assert act.kind == "blocked" and act.task_id == "patroni__patroni-1"


def test_waits_while_a_run_is_active(settings: Settings) -> None:  # noqa: F811
    run_store.save(settings, RunRecord(run_id="a1", task_id="patroni__patroni-1", arm="copilot", model="m",
                                       status=RunStatus.RUNNING, configuration=Configuration.FACTORY, stage=Stage.MAIN))  # fmt: skip
    assert orchestrator.next_action(settings).kind == "wait_run"


def test_practice_uses_the_learning_dev_stage_and_marks_lessons(settings: Settings) -> None:  # noqa: F811
    start = _fake_runs({1: False, 2: True, 3: True, 4: True})
    orchestrator.drive(
        settings, "tok", practice=True, poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose
    )
    assert run_store.load(settings, "r01").stage is Stage.LEARNING_DEV
    assert lessons.load(settings, "L001").practice is True
    st = orchestrator.status(settings, practice=True)
    assert st["tasks"][0]["result"] == "wrong" and st["tasks"][0]["lessons"] == ["L001"]


def test_the_api_refuses_to_start_learning_runs_directly(settings: Settings) -> None:  # noqa: F811
    from factory_poc.schemas.models import RunRequest
    from factory_poc.services import pipeline

    with pytest.raises(ValueError, match="orchestrator"):
        pipeline.create_run(
            settings, RunRequest(task_id="patroni__patroni-1", configuration=Configuration.LEARNING_FACTORY)
        )


def test_stops_when_no_tasks_are_loaded(tmp_path: Path) -> None:
    (tmp_path / "experiment").mkdir()
    (tmp_path / "tasks").mkdir()
    with pytest.raises(ValueError, match="no tasks"):
        orchestrator.next_action(Settings(root=tmp_path))


def test_runs_all_tasks_oldest_to_latest(settings: Settings) -> None:  # noqa: F811
    assert orchestrator.task_order(settings) == [f"patroni__patroni-{i}" for i in (1, 2, 3, 4)]


def test_lessons_page_shows_the_learning_panel_and_jobs_exist(settings: Settings) -> None:  # noqa: F811
    from fastapi.testclient import TestClient

    from factory_poc.api.deps import get_settings
    from factory_poc.main import create_app
    from factory_poc.services import jobs

    assert {"learn", "learn-practice"} <= set(jobs.KINDS)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    page = TestClient(app).get("/lessons")
    assert page.status_code == 200 and "Learning run" in page.text and "Start / continue" in page.text
    assert "Next: test task 1" in page.text
    assert (
        "practice: nothing counts" not in page.text and "kind:'learn-practice'}" not in page.text
    )  # the old panel
    assert "learn-practice-select" in page.text and "Also write lessons" in page.text
    assert "Run tasks with the lessons" in page.text and "Run selected" in page.text
    assert 'type="checkbox"' in page.text and '<select id="rt">' not in page.text
    assert "on the current kit (<b>" in page.text  # the kit label was found
    assert "Kit after the lesson" in page.text
    assert 'href="/kit"' in page.text and "View the kit" in page.text


def test_runs_made_on_an_older_kit_are_not_a_tasks_test_after_a_lesson(settings: Settings) -> None:  # noqa: F811
    """All tasks were run on v0 first. After a lesson changes the kit, later tasks must be run again on it."""
    v0 = kitstore.head_commit(settings)
    for n, ok in ((1, False), (2, False), (3, True), (4, True)):
        run_store.save(settings, RunRecord(run_id=f"v{n}", task_id=f"patroni__patroni-{n}", arm="copilot", model="m",
                                           status=RunStatus.DONE, configuration=Configuration.FACTORY, stage=Stage.MAIN,
                                           resolved=ok, kit_version=v0))  # fmt: skip
    row = orchestrator.status(settings)["tasks"][0]
    assert row["kit_version"] == "v0" and row["kit_after"] is None  # the kit each task ran on, by version
    assert row["credits"] is None and row["usd"] is None  # no usage recorded: shown as a dash
    first = run_store.load(settings, "v1")
    first.usage = Usage(ai_credits=12.5, usd_estimate=0.15, input_total=1, cache_read=0, cache_write=0,
                        output=1, reasoning=0, model_calls=1, tool_calls=1)  # fmt: skip
    run_store.save(settings, first)
    row = orchestrator.status(settings)["tasks"][0]
    assert row["credits"] == 12.5 and row["usd"] == 0.15
    act = orchestrator.next_action(settings)
    assert (
        act.kind == "propose" and act.task_id == "patroni__patroni-1"
    )  # task 1 was tested on v0: learn from it
    les = _fake_propose(settings, "patroni__patroni-1", "t")
    les.status, les.commit_sha = LessonStatus.APPROVED, "newkitcommit"
    lessons.save(settings, les)
    act = orchestrator.next_action(settings)
    assert (
        act.kind == "run" and act.task_id == "patroni__patroni-2"
    )  # its v0 run is not a test on the new kit


def test_learning_continues_by_itself_after_a_decision(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    from factory_poc.services import jobs

    started: list[str] = []

    class _J:
        job_id = "j1"

    monkeypatch.setattr(jobs, "start", lambda _s, kind, arg=None: (started.append(kind), _J())[1])
    start = _fake_runs({1: False, 2: True, 3: True, 4: True})
    orchestrator.drive(settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose)
    les = lessons.load(settings, "L001")
    les.status, les.commit_sha = LessonStatus.APPROVED, kitstore.head_commit(settings)
    lessons.save(settings, les)
    assert orchestrator.continue_after_decision(settings, les) == "j1" and started == ["learn"]
    # a lesson nobody asked for (made by hand) never starts a run
    les.trigger_task_id = None
    assert orchestrator.continue_after_decision(settings, les) is None
    # switched off in settings
    les.trigger_task_id = "patroni__patroni-1"
    off = settings.model_copy(update={"learn_auto_continue": False})
    assert orchestrator.continue_after_decision(off, les) is None and started == ["learn"]


def test_it_does_not_continue_while_another_lesson_waits_or_when_finished(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    from factory_poc.services import jobs

    monkeypatch.setattr(jobs, "start", lambda *_a, **_k: pytest.fail("must not start"))
    settings.learn_auto_approve = False
    start = _fake_runs({1: False, 2: False, 3: True, 4: True})
    orchestrator.drive(
        settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose
    )  # L001 waits
    les = lessons.load(settings, "L001")
    assert orchestrator.continue_after_decision(settings, les) is None  # L001 itself is still proposed


def _hold_out(settings: Settings, *task_ids: str) -> None:
    p = settings.root / "experiment" / "protocol.yaml"
    p.write_text(p.read_text() + "held_out_tasks: [" + ", ".join(task_ids) + "]\n")


def test_held_out_tasks_are_never_run_or_learned_from(settings: Settings) -> None:  # noqa: F811
    from factory_poc.services import evidence, metrics

    _hold_out(settings, "patroni__patroni-2", "patroni__patroni-4")
    assert orchestrator.task_order(settings) == ["patroni__patroni-1", "patroni__patroni-3"]
    start = _fake_runs(dict.fromkeys(range(1, 30), True))
    act = orchestrator.drive(
        settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose
    )
    assert act.kind == "finished"
    assert [t for t, _ in start.made] == ["patroni__patroni-1", "patroni__patroni-3"]
    with pytest.raises(ValueError, match="unknown task"):
        evidence.evidence_for(settings, "patroni__patroni-2")
    m = metrics.compute(settings)
    assert m["held_out"]["tasks"] == ["patroni__patroni-2", "patroni__patroni-4"]
    assert [r["task_id"] for r in m["tasks"]] == ["patroni__patroni-1", "patroni__patroni-3"]


def _failed_run_on_v0(settings: Settings) -> None:
    from test_lessons import _run

    _run(settings, "r1", 1, False)
    r = run_store.load(settings, "r1")
    r.kit_version = orchestrator._v0_commit(settings)  # noqa: SLF001
    run_store.save(settings, r)


def test_auto_approve_is_on_by_default_and_can_be_turned_off(settings: Settings, monkeypatch) -> None:  # noqa: F811
    from test_lessons import _fake_improver

    monkeypatch.setattr(
        lessons, "_run_improver", _fake_improver({"knowledge/slots.md": "# slots\nline one\nmore\n"})
    )
    assert settings.learn_auto_approve is True
    settings.learn_auto_approve = False
    _failed_run_on_v0(settings)
    act = orchestrator.advance(settings, "tok", poll=0)
    assert act.kind == "propose" and lessons.load(settings, act.lesson_id).status is LessonStatus.PROPOSED
    lessons.reject(settings, act.lesson_id, "redo")

    settings.learn_auto_approve = True
    for x in lessons.list_lessons(settings):  # a fresh turn for task 1
        x.trigger_task_id = "patroni__patroni-9"
        lessons.save(settings, x)
    act = orchestrator.advance(settings, "tok", poll=0)
    lesson = lessons.load(settings, act.lesson_id)
    assert lesson.status is LessonStatus.APPROVED and lesson.auto_approved


def test_a_checked_lesson_is_applied_by_the_loop_itself_or_it_says_why_not(settings: Settings) -> None:  # noqa: F811
    start = _fake_runs({1: False, 2: True, 3: True, 4: True})
    act = orchestrator.drive(
        settings, "tok", poll=0, log=lambda _m: None, start_run=start, propose=_fake_propose
    )
    # the fake lesson has no branch, so it cannot be applied: the loop stops and says so, it does not wait for a person
    assert act.kind == "blocked" and "could not be applied" in act.note
    assert orchestrator.next_action(settings).kind == "apply"
    settings.learn_auto_approve = False
    assert orchestrator.next_action(settings).kind == "wait_approval"


def test_lesson_check_page_lists_practice_runs_by_kit_and_the_lessons(settings: Settings) -> None:  # noqa: F811
    from fastapi.testclient import TestClient

    from factory_poc.api.deps import get_settings
    from factory_poc.main import create_app
    from factory_poc.schemas.models import Configuration, RunRecord, RunStatus, Stage
    from factory_poc.services import run_store

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    empty = TestClient(app).get("/lessons/check")
    assert empty.status_code == 200 and "No practice runs yet" in empty.text
    run_store.save(
        settings,
        RunRecord(
            run_id="20261215T000001-factory-learning_dev-abcdef1-patroni__patroni-1-r1",
            task_id="patroni__patroni-1",
            arm="copilot",
            model=settings.pinned_model,
            status=RunStatus.DONE,
            configuration=Configuration.FACTORY,
            stage=Stage.LEARNING_DEV,
            kit_version="abcdef1234567",
            resolved=False,
            ready_reason="held back",
        ),
    )
    page = TestClient(app).get("/lessons/check")
    assert page.status_code == 200 and "not passed" in page.text and "patroni__patroni-1" in page.text
    assert "Summary by kit version" in page.text and "Each task across kit versions" in page.text


def test_a_practice_learning_run_can_be_limited_to_chosen_tasks(settings: Settings) -> None:  # noqa: F811
    from factory_poc.services import jobs

    chosen = settings.model_copy(update={"learn_only": ["patroni__patroni-3", "patroni__patroni-1"]})
    assert orchestrator.task_order(chosen) == [
        "patroni__patroni-1",
        "patroni__patroni-3",
    ]  # still oldest first
    with pytest.raises(ValueError, match="none of the chosen"):
        orchestrator.task_order(settings.model_copy(update={"learn_only": ["nope"]}))
    assert "learn-practice-select" in jobs.KINDS and jobs.KINDS["learn-practice-select"][1] is True
