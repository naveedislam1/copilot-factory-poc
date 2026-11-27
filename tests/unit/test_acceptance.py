# ruff: noqa: E501
"""Step 11: acceptance tests. Each answers one question the experiment's honesty depends on.

1. No container is ever given the answer key.
2. The guard rejects every kind of leak, and is checked again at approval.
3. Learning sees only tasks already tested, only from the runs folder, only from frozen clusters.
4. Nothing reaches the live kit without a person's approval (and never while a run is active).
5. Frozen files (clusters, driver) show any change made after freezing.
6. Practice, excluded, failed and removal-check runs never enter a metric.
7. The metrics output is identical on every rerun.
"""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from test_lessons import COPIED, _fake_improver, _run  # noqa: PLC2701
from test_lessons import settings as settings  # noqa: F401  (shared fixture)

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, LessonStatus, RunRecord, RunStatus, Stage
from factory_poc.services import (
    agent_runner,
    clustering,
    evidence,
    guard,
    images,
    kitstore,
    lessons,
    metrics,
    precision,
    run_store,
    validation,
)

# ---------- 1. no container gets the answer key ----------


def _capture_docker(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> list[list[str]]:
    """Record every docker command the code builds, without running anything."""
    cmds: list[list[str]] = []

    def fake_run(cmd: list[str], *a: Any, **k: Any) -> subprocess.CompletedProcess[bytes]:
        if cmd and cmd[0] == "docker":
            cmds.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        return real_run(cmd, *a, **k)

    real_run = subprocess.run
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(
        agent_runner, "_run_container", lambda cmd, *a, **k: (cmds.append(list(cmd)), (None, 0.0))[1]
    )
    monkeypatch.setattr(images, "require_verified_image", lambda *_a, **_k: "sha256:x")
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "t")
    return cmds


def test_1_no_container_is_given_the_answer_key(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:  # noqa: F811
    cmds = _capture_docker(monkeypatch, settings)
    from factory_poc.services import dataset

    task = dataset.get_task(settings, "patroni__patroni-1")
    for configuration in (Configuration.BASELINE, Configuration.FACTORY):
        rec = RunRecord(
            run_id=f"x-{configuration.value}",
            task_id=task.instance_id,
            arm="copilot",
            model="m",
            configuration=configuration,
        )
        run_store.save(settings, rec)
        agent_runner.run_agent(settings, task, rec)
    with pytest.raises(RuntimeError):  # no model answers here; only the command it built matters
        validation._ask_in_empty_container(settings, "hi", "m", settings.runs_dir / "_p", "t", attempts=1)  # noqa: SLF001
    lessons._run_improver(
        settings, settings.runs_dir / "_l" / "out", settings.runs_dir / "_l" / "w", "t", "m"
    )  # noqa: SLF001
    assert len(cmds) >= 4
    key_dir = str(settings.answer_key_dir.resolve())
    for cmd in cmds:
        text = " ".join(cmd)
        assert "answer-key" not in text and key_dir not in text and "answer_key" not in text, text


def test_1b_every_mount_in_the_source_is_a_known_one() -> None:
    src = Path(agent_runner.__file__).resolve().parents[1]
    for path in src.rglob("*.py"):
        for line in path.read_text().splitlines():
            if "answer-key" in line and "-v" in line:
                pytest.fail(f"{path.name} mounts the answer key: {line.strip()}")


# ---------- 2. the guard ----------


@pytest.mark.parametrize(
    "leak",
    [
        "this came up in patroni__patroni-2",
        "see pull/9003 for details",
        "make test_quorum_switchover_1 pass",
        f"just do this: {COPIED} 1",
    ],
)
def test_2_guard_rejects_each_kind_of_leak(settings: Settings, leak: str) -> None:  # noqa: F811
    result = guard.check(settings, leak)
    assert not result.ok
    assert all(COPIED not in r and "9001" not in r for r in result.reasons)  # reasons never repeat the key


def test_2b_a_branch_edited_by_hand_is_caught_again_at_approval(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    _run(settings, "r1", 1, False)
    monkeypatch.setattr(lessons, "_run_improver", _fake_improver({"knowledge/x.md": "Check slots first.\n"}))
    les = lessons.propose(settings, "c1", "patroni__patroni-1", "t", stages=(Stage.MAIN,))
    assert les and les.status is LessonStatus.PROPOSED
    work = lessons._work(settings, les)  # noqa: SLF001
    (work / "knowledge" / "x.md").write_text(f"Use {COPIED} 1\n")
    kitstore.commit(work, "tampered")
    done = lessons.approve(settings, les.lesson_id)
    assert done.status is LessonStatus.REJECTED and "guard at approval" in (done.rejected_reason or "")


# ---------- 3. learning sees only what it may ----------


def test_3_learning_sees_only_earlier_tested_tasks_from_frozen_clusters(settings: Settings) -> None:  # noqa: F811
    for i, rid in ((1, "r1"), (2, "r2"), (3, "r3")):
        _run(settings, rid, i, False)
    seen = {e["task_id"] for e in evidence.evidence_for(settings, "c1", "patroni__patroni-1")}
    assert seen == {
        "patroni__patroni-1"
    }  # task 2 is in the same cluster but later; task 3 is another cluster
    with pytest.raises(ValueError, match="not in cluster"):
        evidence.evidence_for(settings, "c1", "patroni__patroni-3")
    _run(settings, "p1", 1, False, stage=Stage.LEARNING_DEV)
    assert (
        len(evidence.evidence_for(settings, "c1", "patroni__patroni-1")) == 1
    )  # practice runs are not evidence


def test_3b_evidence_never_reads_outside_the_runs_folder(settings: Settings) -> None:  # noqa: F811
    _run(settings, "r1", 1, False)
    p = settings.root / "experiment" / "clusters.yaml"
    p.write_text(p.read_text().replace("A", "Tampered", 1))  # the file no longer matches its hash
    with pytest.raises(ValueError, match="changed after it was frozen"):
        evidence.evidence_for(settings, "c1", "patroni__patroni-1")


# ---------- 4. the approval gate ----------


def test_4_nothing_reaches_the_live_kit_without_approval(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    _run(settings, "r1", 1, False)
    before = kitstore.head_commit(settings)
    monkeypatch.setattr(lessons, "_run_improver", _fake_improver({"knowledge/x.md": "Check slots first.\n"}))
    les = lessons.propose(settings, "c1", "patroni__patroni-1", "t")
    assert les and les.status is LessonStatus.PROPOSED
    assert kitstore.head_commit(settings) == before and kitstore.is_clean(settings)  # proposed, not applied
    active = RunRecord(
        run_id="live",
        task_id="patroni__patroni-2",
        arm="copilot",
        model="m",
        status=RunStatus.RUNNING,
        configuration=Configuration.FACTORY,
    )
    run_store.save(settings, active)
    with pytest.raises(ValueError, match="run is active"):
        lessons.approve(settings, les.lesson_id)
    assert kitstore.head_commit(settings) == before
    active.status = RunStatus.DONE
    run_store.save(settings, active)
    assert lessons.approve(settings, les.lesson_id).status is LessonStatus.APPROVED
    assert kitstore.head_commit(settings) != before


def test_4b_an_improver_touching_other_folders_is_rejected(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    _run(settings, "r1", 1, False)
    before = kitstore.head_commit(settings)
    monkeypatch.setattr(lessons, "_run_improver", _fake_improver({"skills/ready.md": "always say ready\n"}))
    les = lessons.propose(settings, "c1", "patroni__patroni-1", "t")
    assert les and les.status is LessonStatus.REJECTED and kitstore.head_commit(settings) == before


# ---------- 5. frozen files ----------


def test_5_a_changed_frozen_cluster_file_is_detected(settings: Settings) -> None:  # noqa: F811
    assert clustering.read_frozen(settings)["intact"] is True  # type: ignore[index]
    p = settings.root / "experiment" / "clusters.yaml"
    p.write_text(p.read_text().replace("patroni__patroni-2", "patroni__patroni-9"))
    assert clustering.read_frozen(settings)["intact"] is False  # type: ignore[index]
    with pytest.raises(ValueError, match="already frozen"):
        clustering.freeze(settings)


def test_5b_the_driver_matches_the_hash_in_the_protocol() -> None:
    import hashlib

    import yaml

    root = Path(__file__).resolve().parents[2]
    proto = yaml.safe_load((root / "experiment" / "protocol.yaml").read_text())
    driver = (root / proto["factory"]["driver"]["path"]).read_bytes()
    assert hashlib.sha256(driver).hexdigest() == proto["factory"]["driver"]["sha256"]


# ---------- 6 and 7. metrics ----------


def _add(
    s: Settings, rid: str, task: int, cfg: Configuration, resolved: bool, stage: Stage = Stage.MAIN, **kw: Any
) -> None:
    r = RunRecord(run_id=rid, task_id=f"patroni__patroni-{task}", arm="copilot", model="m", configuration=cfg, stage=stage,
                  status=kw.get("status", RunStatus.DONE), resolved=resolved, ready=True)  # fmt: skip
    if kw.get("excluded"):
        r.exclude("x")
    run_store.save(s, r)


def test_6_uncounted_runs_never_enter_a_metric(settings: Settings) -> None:  # noqa: F811
    F = Configuration.FACTORY  # noqa: N806
    _add(settings, "a", 1, F, True, Stage.LEARNING_DEV)
    _add(settings, "b", 1, F, True, excluded=True)
    _add(settings, "c", 1, F, True, status=RunStatus.FAILED)
    _add(settings, "d", 1, F, True, Stage.REMOVAL_CHECK)
    _add(settings, "e", 1, F, True, Stage.VALIDATION)
    assert metrics.compute(settings)["summary"]["factory"]["runs"] == 0
    assert precision.compute(settings)["counted"]["runs"] == 0
    _add(settings, "ok", 1, F, True)
    assert metrics.compute(settings)["summary"]["factory"]["runs"] == 1


def test_7_metrics_are_identical_on_rerun(settings: Settings) -> None:  # noqa: F811
    for i, (cfg, ok) in enumerate(
        [
            (Configuration.BASELINE, False),
            (Configuration.FACTORY, True),
            (Configuration.LEARNING_FACTORY, True),
        ]
    ):
        _add(settings, f"r{i}", 1 + i % 2, cfg, ok)
    first = json.dumps(metrics.compute(settings), sort_keys=True)
    assert all(json.dumps(metrics.compute(settings), sort_keys=True) == first for _ in range(3))
