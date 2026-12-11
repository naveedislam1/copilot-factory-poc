"""Precision and coverage of the factory verdict, from graded runs only."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from factory_poc.api.deps import get_settings
from factory_poc.config import Settings
from factory_poc.main import create_app
from factory_poc.schemas.models import RunRecord, RunStatus
from factory_poc.services import precision, run_store


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "experiment").mkdir()
    (tmp_path / "experiment" / "protocol.yaml").write_text("model:\n  copilot: pinned-model\n")
    return Settings(root=tmp_path)


def _run(s: Settings, rid: str, stage: str, ready: bool, resolved: bool | None, **kw: object) -> None:
    r = RunRecord(
        run_id=rid, task_id="t", arm="copilot", model="m", status=kw.get("status", RunStatus.DONE),
        configuration="factory", stage=stage, ready=ready, resolved=resolved,
    )  # fmt: skip
    run_store.save(s, r)


def test_precision_and_coverage_from_the_two_by_two(settings: Settings) -> None:
    _run(settings, "a", "main", True, True)
    _run(settings, "b", "main", True, False)
    _run(settings, "c", "main", False, True)
    _run(settings, "d", "main", False, False)
    _run(settings, "e", "main", True, True)
    b = precision.compute(settings)["counted"]
    assert (b["ready_correct"], b["ready_wrong"], b["held_correct"], b["held_wrong"]) == (2, 1, 1, 1)
    assert b["precision"] == {"n": 2, "of": 3, "pct": 67}  # 2 of the 3 "ready" patches were correct
    assert b["coverage"] == {"n": 2, "of": 3, "pct": 67}  # 2 of the 3 correct patches were called ready
    assert b["resolve_rate"]["n"] == 3 and b["resolve_rate"]["of"] == 5


def test_practice_is_kept_apart_and_ungraded_or_excluded_runs_are_left_out(settings: Settings) -> None:
    _run(settings, "p", "learning_dev", True, False)
    _run(settings, "u", "main", True, None)  # never graded
    _run(settings, "f", "main", True, True, status=RunStatus.FAILED)
    out = precision.compute(settings)
    assert out["counted"]["runs"] == 0 and out["practice"]["runs"] == 1
    assert out["practice"]["precision"]["pct"] == 0


def test_api_and_experiment_page(settings: Settings) -> None:
    _run(settings, "p", "learning_dev", True, False)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    c = TestClient(app)
    assert c.get("/api/precision").json()["practice"]["ready_wrong"] == 1
    html = c.get("/experiment").text
    assert "Factory precision and coverage" in html and "Practice runs (not counted)" in html


def test_files_read_before_first_edit_is_stored_on_the_record(tmp_path: Path) -> None:
    from factory_poc.services import pipeline

    (tmp_path / "transcript.txt").write_text(
        " PY Read a.py L1:5\n\n PY Read b.py L1:5\n\n PY Edit a.py\n\n PY Read c.py L1:5\n"
    )
    r = RunRecord(run_id="x", task_id="t", arm="copilot", model="m")
    pipeline.record_reading(r, tmp_path)
    assert r.files_read_before_first_edit == 2
    empty = RunRecord(run_id="y", task_id="t", arm="copilot", model="m")
    pipeline.record_reading(empty, tmp_path / "missing")
    assert empty.files_read_before_first_edit is None


def test_tiers_are_read_from_the_verdict_or_worked_out_for_older_runs() -> None:
    assert precision.tier_of({"verdict": {"ready": True, "tier": "off_plan"}}) == "off_plan"
    assert precision.tier_of(None) == "held_back"
    assert precision.tier_of({"verdict": {"ready": False}, "repair_rounds": 0}) == "held_back"
    old_ready = {"verdict": {"ready": True}, "repair_rounds": 0, "root_cause": "x"}
    assert precision.tier_of(old_ready) == "first_pass"
    assert precision.tier_of({**old_ready, "repair_rounds": 2}) == "after_repair"
    assert precision.tier_of({**old_ready, "root_cause": "x\nPlan changed: y"}) == "off_plan"


def test_the_tier_table_counts_fixed_runs_per_tier(settings: Settings) -> None:
    from factory_poc.services import run_store as rs

    for rid, repairs, resolved, ready in [("a", 0, True, True), ("b", 0, False, True), ("c", 1, False, True),
                                          ("d", 1, True, True), ("e", 0, False, False)]:  # fmt: skip
        _run(settings, rid, "main", ready, resolved)
        d = rs.run_dir(settings, rid)
        d.mkdir(parents=True, exist_ok=True)
        ev = {"verdict": {"ready": ready}, "repair_rounds": repairs, "root_cause": "r"}
        (d / "evidence.json").write_text(json.dumps(ev))
    t = precision.compute(settings)["counted"]["tiers"]
    assert t["first_pass"] == {"n": 1, "of": 2, "pct": 50}  # 1 of 2 first-pass patches was fixed
    assert t["after_repair"] == {"n": 1, "of": 2, "pct": 50}
    assert t["held_back"] == {"n": 0, "of": 1, "pct": 0} and t["off_plan"]["of"] == 0
