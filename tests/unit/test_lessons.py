# ruff: noqa: E501
"""Step 8: evidence, the leak guard, the improver flow and the approval gate (fake improver, real git)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from factory_poc.api.deps import get_settings
from factory_poc.config import Settings
from factory_poc.main import create_app
from factory_poc.schemas.models import LessonStatus, RunRecord, RunStatus, Stage, Task
from factory_poc.services import budget, evidence, guard, kitstore, lessons, run_store

COPIED = "self.dcs.touch_member(data, permanent=True) and then reset the leader timeline"  # 30+ chars


def _key(i: int) -> dict[str, object]:
    return {
        "instance_id": f"patroni__patroni-{i}",
        "issue_numbers": [f"{i}"],
        "pull_number": 9000 + i,
        "FAIL_TO_PASS": [f"tests/test_ha.py::TestHa::test_quorum_switchover_{i}"],
        "PASS_TO_PASS": ["tests/test_ha.py::TestHa::test_existing"],
        "patch": f"--- a/x\n+++ b/x\n+    {COPIED} {i}\n",
        "test_patch": "",
    }


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    root = tmp_path
    (root / "experiment").mkdir()
    (root / "experiment" / "protocol.yaml").write_text("model:\n  copilot: pinned-model\n")
    (root / "tasks").mkdir()
    (root / "answer-key").mkdir()
    for i in (1, 2, 3, 4):
        t = Task(
            instance_id=f"patroni__patroni-{i}", repo="patroni/patroni", created_at=f"2025-0{i}-01T00:00:00Z",
            base_commit="abc", problem_statement=f"# Issue {i}\nsomething is wrong with part {i}", docker_image="img",
        )  # fmt: skip
        (root / "tasks" / f"{t.instance_id}.json").write_text(t.model_dump_json())
        (root / "answer-key" / f"{t.instance_id}.json").write_text(json.dumps(_key(i)))
    kit = root / "kit"
    (kit / "knowledge").mkdir(parents=True)
    (kit / "skills").mkdir()
    (kit / "INDEX.md").write_text("# index\n")
    (kit / "knowledge" / "slots.md").write_text("# slots\nline one\n")
    (kit / "skills" / "ready.md").write_text("ready\n")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "v0"], ["tag", "v0"]):
        kitstore.git(kit, *args)
    s = Settings(root=root)
    return s


def _run(s: Settings, rid: str, task: int, resolved: bool, **kw: object) -> None:
    r = RunRecord(
        run_id=rid, task_id=f"patroni__patroni-{task}", arm="copilot", model="m", status=kw.get("status", RunStatus.DONE),
        configuration="factory", stage=kw.get("stage", Stage.MAIN), resolved=resolved, ready=True,
    )  # fmt: skip
    if kw.get("excluded"):
        r.exclude("test")
    run_store.save(s, r)
    ev = {
        "verdict": {"ready": True, "reason": "all checks passed", "ready_basis": "proven"},
        "gates": {"G1": {"status": "pass", "detail": "ok"}},
        "problem_statement": f"issue text {task}", "root_cause": "it was wrong",
        "review": {"approved": True, "reasons": ["fine"]}, "patch_summary": {"files": ["a.py"]},
        "kit_items_loaded": [], "test_output_tail": "5 passed",
    }  # fmt: skip
    (run_store.run_dir(s, rid) / "evidence.json").write_text(json.dumps(ev))


def _fake_improver(
    edit: dict[str, str], credits: float = 12.5, summary: str = "Check slots first\nThe agent skipped it."
):
    def run(_s: Settings, out: Path, work: Path, _token: str, _model: str) -> float:
        for name, text in edit.items():
            p = work / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        if summary:
            (out / "summary.txt").write_text(summary)
        return credits

    return run


# ---------------- guard ----------------


def test_guard_passes_clean_text_and_names_only_the_rule_that_fired(settings: Settings) -> None:
    assert guard.check(settings, "When you change slot handling, also check the replica side.").ok
    cases = {
        "names a benchmark task": "this happened in patroni__patroni-2 once",
        "names a benchmark task ": "see patroni-3 for an example",
        "refers to a benchmark issue or pull request number": "as in issue #4 and pull/9001",
        "contains the name of a hidden test": "run test_quorum_switchover_1 after changes",
        "contains 30 or more characters copied from a real fix": f"Use: {COPIED} 2 here",
    }
    for reason, text in cases.items():
        result = guard.check(settings, text)
        assert not result.ok and reason.strip() in result.reasons, (text, result)
        assert all(COPIED not in r and "9001" not in r for r in result.reasons)  # never echoes the answer


def test_guard_reads_test_lists_given_as_text(settings: Settings) -> None:
    key = _key(2)
    key["FAIL_TO_PASS"] = json.dumps(["tests/a.py::T::test_something_specific"])
    (settings.root / "answer-key" / "patroni__patroni-2.json").write_text(json.dumps(key))
    assert not guard.check(settings, "mentions test_something_specific by name").ok


# ---------------- evidence ----------------


def test_evidence_is_failures_up_to_the_task_only(settings: Settings) -> None:
    _run(settings, "r1", 1, False)
    _run(settings, "r2", 2, False)
    _run(settings, "r3", 1, True)  # solved: not evidence
    _run(settings, "r4", 3, False)  # a later task
    _run(settings, "r5", 1, False, excluded=True)
    _run(settings, "r6", 1, False, stage=Stage.LEARNING_DEV)  # practice stage is not read by default
    got = evidence.evidence_for(settings, "patroni__patroni-1")
    assert [e["run_id"] for e in got] == ["r1"]  # task 2 comes after task 1: not learned from yet
    got = evidence.evidence_for(settings, "patroni__patroni-2")
    assert [e["run_id"] for e in got] == ["r1", "r2"]
    assert [
        e["run_id"] for e in evidence.evidence_for(settings, "patroni__patroni-1", (Stage.LEARNING_DEV,))
    ] == ["r6"]


def test_evidence_keeps_only_the_latest_failures(settings: Settings) -> None:
    for i, task in enumerate((1, 2, 3, 4), start=1):
        _run(settings, f"r{i}", task, False)
    got = evidence.evidence_for(settings, "patroni__patroni-4", limit=2)
    assert [e["run_id"] for e in got] == ["r3", "r4"]  # the latest two, oldest first


def test_evidence_refuses_unknown_tasks_and_the_answer_key(settings: Settings) -> None:
    with pytest.raises(ValueError, match="unknown task"):
        evidence.evidence_for(settings, "patroni__patroni-99")
    with pytest.raises(evidence.EvidenceFirewall):
        evidence._read_evidence(settings, "../../answer-key/patroni__patroni-1")  # noqa: SLF001


def _repaired(settings: Settings, rid: str, task: int, rounds: int = 1) -> None:
    path = run_store.run_dir(settings, rid) / "evidence.json"
    ev = json.loads(path.read_text())
    ev["repair_rounds"] = rounds
    ev["history"] = [{"round": 0, "failed": ["G2"], "gates": {}}, {"round": 1, "failed": [], "gates": {}}]
    path.write_text(json.dumps(ev))


def test_a_pass_after_repair_is_evidence_but_a_clean_pass_is_not(settings: Settings) -> None:
    _run(settings, "r1", 1, True)  # clean pass
    _run(settings, "r2", 2, True)
    _repaired(settings, "r2", 2)
    got = evidence.evidence_for(settings, "patroni__patroni-2")
    assert [e["run_id"] for e in got] == ["r2"]
    text = lessons.evidence_text(got)
    assert "passed, but only after 1 repair round" in text and "round 0: failed G2" in text
    assert "patroni__patroni" not in text


def test_evidence_text_hides_task_ids(settings: Settings) -> None:
    _run(settings, "r1", 1, False)
    text = lessons.evidence_text(evidence.evidence_for(settings, "patroni__patroni-1"))
    assert "Run 1" in text and "patroni__patroni" not in text and "issue text 1" in text


# ---------------- propose, approve, reject ----------------


def _propose(settings: Settings, monkeypatch: pytest.MonkeyPatch, edit: dict[str, str], **kw: object):
    _run(settings, "r1", 1, False)
    monkeypatch.setattr(lessons, "_run_improver", _fake_improver(edit, **kw))
    return lessons.propose(settings, "patroni__patroni-1", "tok")


def test_a_good_lesson_waits_for_approval_and_leaves_the_live_kit_untouched(
    settings: Settings, monkeypatch
) -> None:
    lesson = _propose(
        settings, monkeypatch, {"knowledge/slots.md": "# slots\nline one\nCheck replica slots too.\n"}
    )
    assert lesson.status is LessonStatus.PROPOSED and lesson.title == "Check slots first"
    assert lesson.files == ["knowledge/slots.md"] and "Check replica slots too." in lesson.diff
    assert lesson.credits == 12.5 and lesson.source_run_ids == ["r1"]
    assert kitstore.is_clean(settings) and kitstore.current_branch(settings) == "main"
    assert "Check replica slots too." not in (settings.root / "kit" / "knowledge" / "slots.md").read_text()


def test_approving_merges_tags_the_next_version_and_cleans_up(settings: Settings, monkeypatch) -> None:
    lesson = _propose(
        settings, monkeypatch, {"knowledge/slots.md": "# slots\nline one\nCheck replica slots too.\n"}
    )
    done = lessons.approve(settings, lesson.lesson_id)
    assert done.status is LessonStatus.APPROVED and done.kit_version_after == "v1" and done.commit_sha
    assert "Check replica slots too." in (settings.root / "kit" / "knowledge" / "slots.md").read_text()
    assert kitstore.is_clean(settings) and "lesson/L001" not in kitstore.git(settings.root / "kit", "branch")
    with pytest.raises(ValueError, match="only a proposed"):
        lessons.approve(settings, lesson.lesson_id)


def test_approval_is_refused_while_a_run_is_active(settings: Settings, monkeypatch) -> None:
    lesson = _propose(settings, monkeypatch, {"knowledge/slots.md": "# slots\nmore\n"})
    run_store.save(
        settings, RunRecord(run_id="live", task_id="t", arm="copilot", model="m", status=RunStatus.RUNNING)
    )
    with pytest.raises(ValueError, match="run is active"):
        lessons.approve(settings, lesson.lesson_id)
    assert lessons.load(settings, lesson.lesson_id).status is LessonStatus.PROPOSED


def test_rejecting_deletes_the_branch_and_keeps_the_reason(settings: Settings, monkeypatch) -> None:
    lesson = _propose(settings, monkeypatch, {"knowledge/slots.md": "# slots\nmore\n"})
    out = lessons.reject(settings, lesson.lesson_id, "too vague")
    assert out.status is LessonStatus.REJECTED and out.rejected_reason == "too vague" and out.branch is None
    assert "lesson/L001" not in kitstore.git(settings.root / "kit", "branch")
    assert kitstore.next_version(settings) == "v1"  # nothing was tagged


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        ({"knowledge/slots.md": "# slots\nHappened in patroni__patroni-3 before.\n"}, "guard"),
        ({"knowledge/slots.md": f"# slots\n{COPIED} 1\n"}, "guard"),
        ({"skills/ready/SKILL.md": "ready, but changed\n"}, "outside companion/"),
        ({"knowledge/a.md": "a\n", "knowledge/b.md": "b\n", "knowledge/c.md": "c\n"}, "too large"),
        ({"knowledge/slots.md": "# slots\n" + "\n".join(f"line {i}" for i in range(60))}, "too large"),
        ({}, "no change"),
    ],
)
def test_bad_lessons_are_rejected_by_the_harness_and_leave_nothing_behind(
    settings: Settings, monkeypatch, edit, reason
) -> None:
    lesson = _propose(settings, monkeypatch, edit)
    assert lesson.status is LessonStatus.REJECTED and reason in lesson.rejected_reason and lesson.diff == ""
    assert COPIED not in lesson.rejected_reason
    assert kitstore.is_clean(settings) and "lesson/L001" not in kitstore.git(settings.root / "kit", "branch")
    assert kitstore.next_version(settings) == "v1"


def test_no_failures_means_nothing_to_learn(settings: Settings, monkeypatch) -> None:
    _run(settings, "r1", 1, True)
    monkeypatch.setattr(lessons, "_run_improver", _fake_improver({}))
    assert lessons.propose(settings, "patroni__patroni-1", "tok") is None


def test_lesson_credits_count_in_the_budget(settings: Settings, monkeypatch) -> None:
    _propose(settings, monkeypatch, {"knowledge/slots.md": "# slots\nmore\n"}, credits=20.0)
    assert budget.snapshot(settings)["spent"] == 20.0


def test_api_and_page(settings: Settings, monkeypatch) -> None:
    _propose(settings, monkeypatch, {"knowledge/slots.md": "# slots\nCheck replica slots too.\n"})
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    c = TestClient(app)
    page = c.get("/lessons/L001").text
    assert "Check slots first" in page and "Check replica slots too." in page
    assert "checked, not applied yet" in page and ">Approve<" not in page and "Reject</button>" not in page
    assert c.post("/api/lessons/L009/approve").status_code == 404
    assert c.post("/api/lessons/L001/approve").status_code == 200
    assert c.post("/api/lessons/L001/approve").status_code == 409
    assert c.get("/api/lessons").json()[0]["kit_version_after"] == "v1"
    page = c.get("/lessons/L001").text
    assert "Reverse this lesson" in page and "kit before it: <b>v0</b>" in page
    assert c.post("/api/lessons/L001/revert", json={"reason": "no good"}).status_code == 200
    assert c.post("/api/lessons/L001/revert", json={}).status_code == 409  # already reversed
    assert c.get("/api/lessons").json()[0]["status"] == "reverted"
    assert (
        "reversed" in c.get("/lessons/L001").text and "Reverse this lesson" not in c.get("/lessons/L001").text
    )


def test_every_kit_file_has_a_note(settings: Settings) -> None:
    """The Kit page explains each file: which loop uses it and the functions involved."""
    from factory_poc.services import kitdocs

    for rel in (
        "INDEX.md",
        "skills/reproduce/SKILL.md",
        "checks/lint.sh",
        "knowledge/cases.md",
        "knowledge/slots.md",
    ):
        a = kitdocs.about(rel)
        assert a["loop"] and a["what"] and a["used"], rel
    assert "driver.kit_check" in kitdocs.about("checks/lint.sh")["functions"]
    new = kitdocs.about("knowledge/added-by-a-lesson.md")  # a file a lesson created gets its folder's note
    assert new["loop"] == kitdocs.BOTH and new["what"]
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    c = TestClient(app)
    got = c.get("/api/kit/file", params={"path": "INDEX.md"}).json()
    assert got["about"]["loop"] == kitdocs.INNER and "driver.implement_prompt" in got["about"]["functions"]
    page = c.get("/kit").text
    assert "The steps of one run" in page and "In simple words" in page
    assert "What this project is doing" in page and "aboutBox" in page
