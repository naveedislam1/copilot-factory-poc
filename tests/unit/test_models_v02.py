import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from factory_poc.config import Settings
from factory_poc.schemas.models import (
    Cluster,
    Configuration,
    Lesson,
    RunRecord,
    RunRequest,
    Stage,
)
from factory_poc.services import migrate, pipeline

OLD = {
    "run_id": "20261121T125222-copilot-patroni__patroni-3018-r2",
    "task_id": "patroni__patroni-3018",
    "arm": "copilot",
    "model": "claude-sonnet-5.5",
    "run_number": 2,
    "protocol_version": "0.1",
    "status": "done",
    "resolved": False,
    "usage": {
        "ai_credits": 14.2,
        "usd_estimate": 0.14,
        "input_total": 1000,
        "cache_read": 0,
        "cache_write": 0,
        "output": 50,
        "reasoning": 0,
        "model_calls": 3,
        "tool_calls": 7,
    },
}


def test_old_record_loads_and_defaults_to_baseline_validation() -> None:
    r = RunRecord.model_validate(OLD)
    assert r.repetition == 2 and r.stage is Stage.VALIDATION and r.configuration is Configuration.BASELINE
    assert r.excluded is False and r.kit_version is None and r.scorers == {}


def test_exclusion_reason_implies_excluded() -> None:
    assert RunRecord.model_validate({**OLD, "exclusion_reason": "host slept"}).excluded is True
    r = RunRecord.model_validate(OLD)
    r.exclude("fetched upstream repo URL")
    assert r.excluded and r.exclusion_reason


def test_request_accepts_the_old_run_number_name() -> None:
    assert RunRequest(task_id="t", run_number=3).repetition == 3  # type: ignore[call-arg]


def test_lesson_may_only_touch_the_kit_lesson_folders() -> None:
    ok = Lesson(
        lesson_id="L1",
        cluster_id="C1",
        source_task_ids=["a"],
        source_run_ids=["r"],
        kind="companion",
        files=["companion/slots.md"],
    )  # type: ignore[arg-type]
    assert ok.status.value == "proposed"
    with pytest.raises(ValidationError, match="may only touch"):
        Lesson(
            lesson_id="L2",
            cluster_id="C1",
            source_task_ids=[],
            source_run_ids=[],
            kind="check",
            files=["skills/core.md"],
        )  # type: ignore[arg-type]


def test_cluster_requires_a_positive_order() -> None:
    with pytest.raises(ValidationError):
        Cluster(cluster_id="C1", name="x", description="y", order=0, task_ids=[])


def test_learning_factory_is_refused_outside_the_orchestrator(tmp_path: Path) -> None:
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "t.json").write_text(
        json.dumps(
            {
                "instance_id": "t",
                "repo": "o/r",
                "created_at": "2024-01-01",
                "base_commit": "abc",
                "problem_statement": "p",
                "docker_image": "img",
            }
        )
    )
    s = Settings(root=tmp_path)
    with pytest.raises(ValueError, match="only by the learning orchestrator"):
        pipeline.create_run(s, RunRequest(task_id="t", configuration=Configuration.LEARNING_FACTORY))


def test_migration_rewrites_once_and_backs_up(tmp_path: Path) -> None:
    s = Settings(root=tmp_path)
    d = s.runs_dir / OLD["run_id"]
    d.mkdir(parents=True)
    (d / "record.json").write_text(json.dumps(OLD))
    (d / "otel.jsonl").write_text(
        json.dumps(
            {
                "type": "span",
                "resource": {"attributes": {"service.name": "github-copilot", "service.version": "1.0.114"}},
            }
        )
        + "\n"
    )
    assert migrate.migrate_all(s) == (1, 1)
    new = json.loads((d / "record.json").read_text())
    assert new["repetition"] == 2 and "run_number" not in new
    assert (new["stage"], new["configuration"]) == ("validation", "baseline")
    assert (new["tokens"], new["agent_steps"], new["cli_version"]) == (1050, 7, "1.0.114")
    assert new["image_digest"] is None and new["protocol_version"] == "0.1"  # nothing invented
    assert json.loads((s.runs_dir / "_backup_records_0.1" / OLD["run_id"] / "record.json").read_text()) == OLD
    assert migrate.migrate_all(s) == (0, 1)  # idempotent
