# ruff: noqa: E501
"""Removal checks: the kit without one lesson is a clone; the live kit is never touched."""


import pytest
from test_lessons import _fake_improver, _run  # noqa: PLC2701
from test_lessons import settings as settings  # noqa: F401  (shared fixture)
from test_metrics import F, L, _r

from factory_poc.config import Settings
from factory_poc.schemas.models import RunRecord, RunRequest, RunStatus, Stage
from factory_poc.services import kitstore, lessons, metrics, pipeline, removal, run_store


def _approved_lesson(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> str:
    _run(settings, "r1", 1, False)
    monkeypatch.setattr(lessons, "_run_improver", _fake_improver({"knowledge/x.md": "Check slots first.\n"}))
    les = lessons.propose(settings, "c1", "patroni__patroni-1", "t")
    assert les
    return lessons.approve(settings, les.lesson_id).lesson_id


def test_kit_without_a_lesson_is_a_clone_and_the_live_kit_is_untouched(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    lid = _approved_lesson(settings, monkeypatch)
    live_head = kitstore.head_commit(settings)
    path, commit = removal.kit_without(settings, lid)
    assert not (path / "knowledge" / "x.md").exists()  # taken out in the clone
    assert (settings.root / "kit" / "knowledge" / "x.md").exists()  # still in the live kit
    assert kitstore.head_commit(settings) == live_head and kitstore.is_clean(settings)
    assert commit != live_head and kitstore.git(path, "status", "--porcelain").strip() == ""


def test_an_unapproved_or_unknown_lesson_cannot_be_removed(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    _run(settings, "r1", 1, False)
    monkeypatch.setattr(lessons, "_run_improver", _fake_improver({"knowledge/x.md": "Check slots first.\n"}))
    les = lessons.propose(settings, "c1", "patroni__patroni-1", "t")
    assert les
    with pytest.raises(removal.RemovalError, match="not an approved lesson"):
        removal.kit_without(settings, les.lesson_id)


def test_candidates_are_gains_with_a_lesson_in_the_kit_and_no_check_yet(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    lid = _approved_lesson(settings, monkeypatch)
    _r(settings, "f2", 2, F, False)
    _r(settings, "l2", 2, L, True)  # task 2 gained after the lesson
    assert removal.candidates(settings) == [{"task_id": "patroni__patroni-2", "lesson_id": lid}]
    _r(settings, "rc", 2, F, False, Stage.REMOVAL_CHECK, removed=lid)
    assert removal.candidates(settings) == []
    assert metrics.compute(settings)["tasks"][1]["attribution"].startswith("confirmed")


def test_run_check_mounts_the_clone_and_records_a_removal_check(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    lid = _approved_lesson(settings, monkeypatch)
    seen: dict[str, object] = {}

    def fake_create(s: Settings, req: RunRequest, learning: bool = False) -> RunRecord:
        seen.update(kit=s.kit_dir, req=req, learning=learning)
        rec = RunRecord(run_id="rc1", task_id=req.task_id, arm="copilot", model="m", status=RunStatus.DONE,
                        configuration=req.configuration, stage=req.stage, resolved=False,
                        removed_lesson_id=req.removed_lesson_id, kit_version=req.kit_version)  # fmt: skip
        run_store.save(settings, rec)
        return rec

    monkeypatch.setattr(pipeline, "create_run", fake_create)
    rec = removal.run_check(settings, "patroni__patroni-2", lid, poll=0)
    assert rec.stage is Stage.REMOVAL_CHECK and rec.removed_lesson_id == lid
    assert (
        seen["kit"] != settings.root / "kit" and "without-" in str(seen["kit"]) and seen["learning"] is True
    )
