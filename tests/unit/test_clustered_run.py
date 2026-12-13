# ruff: noqa: E501
"""The clustered learning run: grouping (one AI call, a person's check, a frozen hash) and a run that is
separate from the main one (own kit copy, own lessons, own stage). Fake improver, real git."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from test_lessons import _fake_improver, _run
from test_lessons import settings as settings  # noqa: F401  (shared fixture)

from factory_poc.api.deps import get_settings
from factory_poc.config import Settings
from factory_poc.main import create_app
from factory_poc.schemas.models import (
    Lesson,
    LessonKind,
    LessonStatus,
    RunStatus,
    Stage,
)
from factory_poc.services import (
    budget,
    clustering,
    evidence,
    jobs,
    kitstore,
    lessons,
    orchestrator,
    run_store,
)

T = [f"patroni__patroni-{i}" for i in (1, 2, 3, 4)]

# the answer a model might give: the first group has the oldest task, but its tasks are not 1 and 2
ANSWER = json.dumps(
    {
        "clusters": [
            {"name": "Failover", "description": "later", "task_ids": [T[3], T[1]]},
            {"name": "Config", "description": "earlier", "task_ids": [T[2], T[0]]},
        ]
    }
)


@pytest.fixture
def client(settings: Settings) -> TestClient:  # noqa: F811
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def _freeze(s: Settings) -> None:
    clustering.write_draft(s, clustering.parse_draft(ANSWER, clustering.patroni_tasks(s)), "ai")
    clustering.freeze(s)


def _clustered(s: Settings) -> Settings:
    cs = s.for_track("clusters")
    kitstore.init_track(cs)
    return cs


def _run_on(s: Settings, rid: str, task: int, resolved: bool) -> None:
    """A finished clustered-stage run on the clustered kit's current commit, with evidence."""
    _run(s, rid, task, resolved, stage=Stage.CLUSTERED)
    r = run_store.load(s, rid)
    r.kit_version = kitstore.head_commit(s)
    run_store.save(s, r)


# ---------------- grouping ----------------


def test_prompt_uses_only_the_issue_text(settings: Settings) -> None:  # noqa: F811
    prompt = clustering.build_prompt(clustering.patroni_tasks(settings))
    assert "something is wrong with part 3" in prompt
    assert "FAIL_TO_PASS" not in prompt and "test_quorum" not in prompt  # nothing from the answer key


def test_groups_and_the_tasks_in_them_are_ordered_oldest_first(settings: Settings) -> None:  # noqa: F811
    out = clustering.parse_draft("Sure! " + ANSWER + " done", clustering.patroni_tasks(settings))
    assert [c.name for c in out] == ["Config", "Failover"]  # the group with the oldest task comes first
    assert out[0].task_ids == [T[0], T[2]] and out[0].order == 1
    assert out[1].task_ids == [T[1], T[3]]


def test_missing_repeated_and_unknown_tasks_are_handled(settings: Settings) -> None:  # noqa: F811
    tasks = clustering.patroni_tasks(settings)
    raw = [{"name": "X", "task_ids": [T[0], T[0], "nope"]}, {"name": "Y", "task_ids": [T[1]]}]
    out = clustering.normalise(raw, tasks)
    assert out[0].task_ids == [T[0]]  # repeat and unknown id dropped
    assert out[-1].name == "Unsorted" and out[-1].task_ids == [T[2], T[3]]
    assert clustering.problems(out, tasks)  # cannot freeze with Unsorted
    for bad in ("no json here", '{"clusters": []}', "{not json}"):
        with pytest.raises(ValueError):
            clustering.parse_draft(bad, tasks)


def test_freeze_writes_a_hash_refuses_incomplete_drafts_and_never_overwrites(settings: Settings) -> None:  # noqa: F811
    tasks = clustering.patroni_tasks(settings)
    with pytest.raises(ValueError, match="no draft"):
        clustering.freeze(settings)
    clustering.write_draft(settings, clustering.normalise([{"name": "X", "task_ids": [T[0]]}], tasks), "ai")
    with pytest.raises(ValueError, match="cannot freeze"):  # the leftover Unsorted group
        clustering.freeze(settings)
    _freeze(settings)
    assert len(clustering.read_frozen(settings)["content_sha256"]) == 64  # type: ignore[index]
    with pytest.raises(ValueError, match="already frozen"):
        clustering.freeze(settings)
    with pytest.raises(ValueError, match="frozen"):
        clustering.save_edits(settings, [])


def test_a_changed_frozen_file_is_detected_and_blocks_the_run(settings: Settings) -> None:  # noqa: F811
    _freeze(settings)
    doc = yaml.safe_load(clustering.frozen_path(settings).read_text())
    doc["clusters"][0]["name"] = "changed after the fact"
    clustering.frozen_path(settings).write_text(yaml.safe_dump(doc))
    assert clustering.read_frozen(settings)["intact"] is False  # type: ignore[index]
    with pytest.raises(ValueError, match="changed after it was frozen"):
        orchestrator.task_order(settings.for_track("clusters"))


def test_the_draft_is_one_model_call_that_sees_no_answers(
    settings: Settings,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from factory_poc.services import validation

    calls: list[dict[str, str]] = []

    def fake(_s: Settings, prompt: str, model: str, out: Path, token: str) -> str:
        calls.append({"prompt": prompt, "model": model})
        return ANSWER

    monkeypatch.setattr(validation, "_ask_in_empty_container", fake)
    out = clustering.draft(settings, "tok")
    assert len(calls) == 1 and calls[0]["model"] == "pinned-model" and "Issue 2" in calls[0]["prompt"]
    assert len(out) == 2 and clustering.read_draft(settings)["source"] == "ai"  # type: ignore[index]


def test_api_edit_freeze_and_the_page(client: TestClient, settings: Settings) -> None:  # noqa: F811
    clustering.write_draft(settings, clustering.parse_draft(ANSWER, clustering.patroni_tasks(settings)), "ai")
    page = client.get("/clusters").text
    assert "Config" in page and "Freeze" in page and "Save" in page
    moved = {
        "clusters": [
            {"name": "One", "description": "d", "task_ids": T[:3]},
            {"name": "Two", "description": "d", "task_ids": T[3:]},
        ]
    }
    assert client.put("/api/clusters/draft", json=moved).status_code == 200
    assert client.post("/api/clusters/freeze").status_code == 200
    assert client.post("/api/clusters/freeze").status_code == 409  # never frozen twice
    assert client.put("/api/clusters/draft", json=moved).status_code == 409
    html = client.get("/clusters").text
    assert "Frozen" in html and "unchanged" in html and "Clustered learning run" in html
    assert "Start / continue" in html and "Next: test task 1" in html


# ---------------- the separate run ----------------


def test_the_clustered_run_goes_group_by_group_the_main_run_still_oldest_to_latest(
    settings: Settings,
) -> None:  # noqa: F811
    _freeze(settings)
    assert orchestrator.task_order(settings.for_track("clusters")) == [T[0], T[2], T[1], T[3]]
    assert orchestrator.task_order(settings) == T  # the main run is not affected


def test_the_clustered_run_needs_frozen_groups_and_has_no_practice(settings: Settings) -> None:  # noqa: F811
    cs = settings.for_track("clusters")
    with pytest.raises(ValueError, match="not frozen"):
        orchestrator.next_action(cs)
    _freeze(settings)
    with pytest.raises(ValueError, match="no practice"):
        orchestrator.next_action(cs, practice=True)


def test_its_kit_is_a_copy_of_v0_with_no_later_history_and_no_link_to_the_main_kit(
    settings: Settings,
) -> None:  # noqa: F811
    main = settings.root / "kit"
    (main / "knowledge" / "slots.md").write_text("# slots\nmain learned something\n")
    kitstore.commit(main, "a main lesson")
    kitstore.git(main, "tag", "v1")
    cs = _clustered(settings)
    clone = settings.root / "kit-clusters"
    assert (
        cs.kit_dir == clone
        and kitstore.head_commit(cs) == kitstore.git(main, "rev-parse", "v0^{commit}").strip()
    )
    assert kitstore.git(clone, "tag").split() == ["v0"]  # no v1 from the main kit
    assert "main learned something" not in (clone / "knowledge" / "slots.md").read_text()
    assert kitstore.git(clone, "remote").strip() == ""  # nothing to pull from or push to
    assert len(kitstore.git(clone, "log", "--all", "--oneline").splitlines()) == 1  # no later commits at all
    kitstore.init_track(cs)  # a second call changes nothing
    assert kitstore.head_commit(cs) == kitstore.git(main, "rev-parse", "v0^{commit}").strip()


def test_runs_lessons_and_the_kit_of_the_two_runs_stay_apart(
    settings: Settings,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze(settings)
    cs = _clustered(settings)
    assert orchestrator.next_action(cs).kind == "run"
    assert orchestrator.next_action(cs).cluster_id == "c1"  # the Config group
    _run_on(cs, "c1", 1, False)
    act = orchestrator.next_action(cs)
    assert act.kind == "propose" and act.task_id == T[0] and act.cluster_id == "c1"
    # the main run does not see a clustered run as a test of its task
    assert (
        orchestrator.next_action(settings).kind == "run"
        and orchestrator.next_action(settings).task_id == T[0]
    )

    monkeypatch.setattr(
        lessons, "_run_improver", _fake_improver({"knowledge/slots.md": "# slots\nclustered lesson\n"})
    )
    group = orchestrator.cluster_of(cs, T[0])
    assert group is not None
    lesson = lessons.propose(
        cs, T[0], "tok", stages=(Stage.CLUSTERED,), scope_ids=group.task_ids, cluster_id="c1"
    )
    assert lesson is not None
    assert lesson.lesson_id == "C001" and lesson.cluster_id == "c1" and lesson.practice is False
    assert lessons.list_lessons(settings) == []  # the main run has no lesson
    assert (settings.root / "experiment" / "lessons-clusters" / "C001.json").is_file()

    done = lessons.approve(cs, "C001")
    assert done.status is LessonStatus.APPROVED and done.kit_version_after == "v1"
    assert "clustered lesson" in (settings.root / "kit-clusters" / "knowledge" / "slots.md").read_text()
    assert (
        "clustered lesson" not in (settings.root / "kit" / "knowledge" / "slots.md").read_text()
    )  # main kit untouched
    assert kitstore.git(settings.root / "kit", "tag").split() == ["v0"]
    assert orchestrator.kit_has_learned(cs) and not orchestrator.kit_has_learned(settings)


def test_the_improver_sees_only_failures_of_the_same_group(settings: Settings) -> None:  # noqa: F811
    _freeze(settings)
    cs = _clustered(settings)
    for rid, n in (("a", 1), ("b", 2), ("c", 3)):
        _run_on(cs, rid, n, False)
    group = orchestrator.cluster_of(cs, T[2])  # Config: tasks 1 and 3
    assert group is not None and group.task_ids == [T[0], T[2]]
    got = evidence.evidence_for(cs, T[2], (Stage.CLUSTERED,), scope_ids=group.task_ids)
    assert [e["run_id"] for e in got] == ["a", "c"]  # task 2 is in the other group
    assert [e["run_id"] for e in evidence.evidence_for(cs, T[2], (Stage.CLUSTERED,))] == ["a", "b", "c"]


def test_advance_gives_the_improver_the_group_and_continues_under_its_own_job_kind(
    settings: Settings,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze(settings)
    cs = _clustered(settings)
    _run_on(cs, "a", 1, False)
    seen: dict[str, object] = {}

    def fake_propose(s: Settings, up_to: str, token: str, **kw: object) -> Lesson:
        seen.update(kw)
        les = Lesson(lesson_id=lessons.next_id(s), source_task_ids=[up_to], source_run_ids=[], kind=LessonKind.KNOWLEDGE,
                     files=[], branch=None, trigger_task_id=up_to, title="t", status=LessonStatus.PROPOSED)  # fmt: skip
        lessons.save(s, les)
        return les

    act = orchestrator.advance(cs, "tok", propose=fake_propose)
    assert act.kind == "propose" and act.lesson_id == "C001"
    assert (
        seen["scope_ids"] == [T[0], T[2]]
        and seen["cluster_id"] == "c1"
        and seen["stages"] == (Stage.CLUSTERED,)
    )

    started: list[str] = []
    monkeypatch.setattr(
        jobs,
        "start",
        lambda _s, kind, arg=None: (
            started.append(kind) or jobs.Job(job_id="j", kind=kind, started_at=datetime.now(UTC))
        ),
    )
    lesson = lessons.load(cs, "C001")
    lesson.status, lesson.commit_sha = LessonStatus.APPROVED, "x"
    lessons.save(cs, lesson)
    assert orchestrator.continue_after_decision(cs, lesson) == "j" and started == ["learn-clusters"]


def test_the_clustered_run_is_not_a_main_result_and_its_credits_count_in_the_budget(
    settings: Settings,
) -> None:  # noqa: F811
    from factory_poc.services import metrics

    _freeze(settings)
    cs = _clustered(settings)
    _run_on(cs, "a", 1, True)
    row = metrics.compute(settings)["tasks"][0]
    assert row["factory"] is None  # a clustered-stage run is not in the main numbers
    for track, lid in (("main", "L001"), ("clusters", "C001")):
        s = settings.for_track(track)
        lessons.save(s, Lesson(lesson_id=lid, source_task_ids=[], source_run_ids=[], kind=LessonKind.KNOWLEDGE,
                               files=[], credits=7.0))  # fmt: skip
    assert budget.snapshot(settings)["spent"] == 14.0
    assert lessons.track_of("C001") == "clusters" and lessons.track_of("L001") == "main"


def test_only_one_learning_job_at_a_time_and_the_new_kinds_exist(settings: Settings) -> None:  # noqa: F811
    assert {"cluster-draft", "learn-clusters", "learn"} <= set(jobs.KINDS)
    running = jobs.Job(
        job_id="j-learn", kind="learn", status="running", pid=os.getpid(), started_at=datetime.now(UTC)
    )
    jobs._save(settings, running)  # noqa: SLF001
    with pytest.raises(ValueError, match="already running"):
        jobs.start(settings, "learn-clusters")


def test_a_clustered_lesson_is_approved_on_the_clustered_kit_through_the_api(
    client: TestClient,
    settings: Settings,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze(settings)
    cs = _clustered(settings)
    _run_on(cs, "a", 1, False)
    monkeypatch.setattr(
        lessons, "_run_improver", _fake_improver({"knowledge/slots.md": "# slots\nclustered lesson\n"})
    )
    lessons.propose(cs, T[0], "tok", stages=(Stage.CLUSTERED,), cluster_id="c1")
    page = client.get("/clusters").text
    assert "C001" in page and "checked, not applied yet" in page and ">Approve<" not in page
    assert "C001" not in client.get("/lessons").text  # not on the main Lessons page
    res = client.post("/api/lessons/C001/approve")
    assert res.status_code == 200 and res.json()["kit_version_after"] == "v1"
    assert kitstore.git(settings.root / "kit-clusters", "tag").split() == ["v0", "v1"]
    assert kitstore.git(settings.root / "kit", "tag").split() == ["v0"]
    assert [x.lesson_id for x in lessons.list_lessons(cs)] == ["C001"]
    assert run_store.load(settings, "a").status is RunStatus.DONE


# ---------------- learning on two levels: after a task, and after a whole group ----------------


def _rejected_task_lesson(s: Settings, lid: str, task: str) -> None:
    """A task lesson that was tried and rejected, so the kit stays on v0 and the task counts as learned from."""
    lessons.save(
        s,
        Lesson(
            lesson_id=lid,
            source_task_ids=[task],
            source_run_ids=[],
            kind=LessonKind.KNOWLEDGE,
            files=[],
            trigger_task_id=task,
            status=LessonStatus.REJECTED,
            rejected_reason="test",
        ),  # fmt: skip
    )


def test_after_the_last_task_of_a_group_with_two_failures_one_group_lesson_is_asked_for(
    settings: Settings,
) -> None:  # noqa: F811
    _freeze(settings)
    cs = _clustered(settings)
    _run_on(cs, "a", 1, False)  # Config group: tasks 1 and 3
    _rejected_task_lesson(cs, "C001", T[0])
    _run_on(cs, "b", 3, False)
    _rejected_task_lesson(cs, "C002", T[2])
    act = orchestrator.next_action(cs)
    assert act.kind == "propose_group" and act.task_id == T[2] and act.cluster_id == "c1"


def test_a_group_with_fewer_than_two_failures_gets_no_group_lesson(settings: Settings) -> None:  # noqa: F811
    _freeze(settings)
    cs = _clustered(settings)
    _run_on(cs, "a", 1, False)
    _rejected_task_lesson(cs, "C001", T[0])
    _run_on(cs, "b", 3, True)  # the only failure was already learned from by its own task lesson
    act = orchestrator.next_action(cs)
    assert act.kind == "run" and act.task_id == T[1]  # on to the next group


def test_the_group_lesson_is_asked_for_once_even_if_rejected_and_does_not_replace_the_task_lesson(
    settings: Settings,  # noqa: F811
) -> None:
    _freeze(settings)
    cs = _clustered(settings)
    _run_on(cs, "a", 1, False)
    _rejected_task_lesson(cs, "C001", T[0])
    _run_on(cs, "b", 3, False)  # the last task of the group failed and has no task lesson yet
    assert orchestrator.next_action(cs).kind == "propose" and orchestrator.next_action(cs).task_id == T[2]
    _rejected_task_lesson(cs, "C002", T[2])
    assert orchestrator.next_action(cs).kind == "propose_group"
    lessons.save(
        cs,
        Lesson(
            lesson_id="C003",
            source_task_ids=[T[0], T[2]],
            source_run_ids=[],
            kind=LessonKind.KNOWLEDGE,
            files=[],
            trigger_task_id=T[2],
            cluster_id="c1",
            level="group",
            status=LessonStatus.REJECTED,
            rejected_reason="test",
        ),  # fmt: skip
    )
    assert orchestrator.next_action(cs).kind == "run" and orchestrator.next_action(cs).task_id == T[1]


def test_advance_asks_the_improver_for_the_whole_group_and_marks_the_lesson(
    settings: Settings,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze(settings)
    cs = _clustered(settings)
    _run_on(cs, "a", 1, False)
    _rejected_task_lesson(cs, "C001", T[0])
    _run_on(cs, "b", 3, False)
    _rejected_task_lesson(cs, "C002", T[2])
    monkeypatch.setattr(
        lessons, "_run_improver", _fake_improver({"knowledge/slots.md": "# slots\ngroup lesson\n"})
    )
    cs.learn_auto_approve = False
    act = orchestrator.advance(cs, "tok")  # the real propose, with a fake improver
    assert act.kind == "propose_group" and act.lesson_id == "C003"
    lesson = lessons.load(cs, "C003")
    assert lesson.level == "group" and lesson.cluster_id == "c1" and lesson.trigger_task_id == T[2]
    assert sorted(lesson.source_task_ids) == [T[0], T[2]]  # both failures of the group, nothing from group 2
    prompt = (cs.runs_dir / "_lessons" / "C003" / "out" / "prompt.txt").read_text()
    assert "learning from a whole group" in prompt and "Find the weakness the failed runs share" in prompt
    # the task lessons' prompt does not carry the group note
    assert "whole group" not in lessons.SKILL.read_text()
    assert orchestrator.next_action(cs).kind == "wait_approval"  # the next group waits for a decision


def test_the_group_lesson_is_shown_next_to_the_last_task_of_its_group(settings: Settings) -> None:  # noqa: F811
    _freeze(settings)
    cs = _clustered(settings)
    lessons.save(
        cs,
        Lesson(
            lesson_id="C001",
            source_task_ids=[T[2]],
            source_run_ids=[],
            kind=LessonKind.KNOWLEDGE,
            files=[],
            trigger_task_id=T[2],
            cluster_id="c1",
            level="group",
            status=LessonStatus.REJECTED,
        ),  # fmt: skip
    )
    rows = {r["task_id"]: r for r in orchestrator.status(cs)["tasks"]}
    assert rows[T[2]]["lessons"] == ["C001 (group)"] and rows[T[0]]["lessons"] == []


def test_the_clustered_run_uses_every_task_including_held_out_ones_the_main_run_does_not(
    settings: Settings,  # noqa: F811
) -> None:
    _freeze(settings)
    (settings.root / "experiment" / "protocol.yaml").write_text(
        f"model:\n  copilot: pinned-model\nheld_out_tasks: [{T[3]}]\n"
    )
    cs = settings.for_track("clusters")
    assert orchestrator.task_order(cs) == [T[0], T[2], T[1], T[3]]  # the held-out task is learned from too
    assert [g.task_ids for g in clustering.frozen_order(cs)] == [[T[0], T[2]], [T[1], T[3]]]
    assert orchestrator.cluster_of(cs, T[3]) is not None
    assert orchestrator.task_order(settings) == [T[0], T[1], T[2]]  # the main run still leaves it out


def test_the_page_survives_a_clustered_task_that_is_not_in_the_task_list(
    client: TestClient,  # noqa: F811
    settings: Settings,  # noqa: F811
) -> None:
    clustering.write_draft(settings, clustering.parse_draft(ANSWER, clustering.patroni_tasks(settings)), "ai")
    assert client.post("/api/clusters/freeze").status_code == 200
    path = clustering.frozen_path(settings)
    path.write_text(path.read_text().replace(T[0], "patroni__patroni-9999"))  # a task the list no longer has
    page = client.get("/clusters")
    assert page.status_code == 200 and "not in the current task list" in page.text
