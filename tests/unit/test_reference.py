# ruff: noqa: E501
"""The reference collector: only after scoring, filtered for leaks, never mounted into a solving run."""

import json
from pathlib import Path

import pytest

from factory_poc.config import Settings
from factory_poc.schemas.models import RunRecord, RunStatus, Task
from factory_poc.services import reference, run_store

COPIED = "assert standby.sync_state == 'quorum' and primary.demoted_after_failover"


def _key(i: int) -> dict:
    return {
        "instance_id": f"patroni__patroni-{i}",
        "repo": "patroni/patroni",
        "issue_numbers": [f"{i}00"],
        "pull_number": 9000 + i,
        "hints_text": "Maybe look at how the standby list is built." if i == 1 else "",
        "FAIL_TO_PASS": [f"tests/test_ha.py::TestHa::test_quorum_switchover_{i}"],
        "PASS_TO_PASS": ["tests/test_ha.py::TestHa::test_existing_behaviour"],
        "patch": f"--- a/x\n+++ b/x\n+    value_{i} = compute_the_standby_list_{i}()\n",
        "test_patch": f"--- a/t\n+++ b/t\n+    {COPIED} {i}\n",
    }


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "experiment").mkdir()
    (tmp_path / "experiment" / "protocol.yaml").write_text("model:\n  copilot: pinned-model\n")
    (tmp_path / "tasks").mkdir()
    (tmp_path / "answer-key").mkdir()
    for i in (1, 2):
        t = Task(instance_id=f"patroni__patroni-{i}", repo="patroni/patroni", created_at=f"2025-0{i}-01T00:00:00Z",
                 base_commit="abc", problem_statement=f"issue {i}", docker_image="img")  # fmt: skip
        (tmp_path / "tasks" / f"{t.instance_id}.json").write_text(t.model_dump_json())
        (tmp_path / "answer-key" / f"{t.instance_id}.json").write_text(json.dumps(_key(i)))
    return Settings(root=tmp_path)


def _score(s: Settings, task: int, resolved: bool = True) -> None:
    run_store.save(s, RunRecord(run_id=f"r{task}", task_id=f"patroni__patroni-{task}", arm="copilot", model="m",
                                status=RunStatus.DONE, resolved=resolved))  # fmt: skip


def _fetch(url: str):
    if url.endswith("/pulls/9001"):
        return {
            "title": "Fix the standby list",
            "body": "Rebuild the list.",
            "user": {"login": "dev"},
            "created_at": "2025-01-02",
        }
    if url.endswith("/issues/9001/comments"):
        return [
            {"body": "Looks right to me.", "user": {"login": "rev"}, "created_at": "2025-01-03"},
            {
                "body": "also run test_quorum_switchover_1 please",
                "user": {"login": "rev2"},
                "created_at": "2025-01-04",
            },
            {
                "body": "this is the same as #9002 and patroni-2",
                "user": {"login": "rev3"},
                "created_at": "2025-01-05",
            },
        ]
    if url.endswith("/pulls/9001/reviews"):
        return [{"body": "approve", "user": {"login": "rev"}, "submitted_at": "2025-01-03"}]
    if url.endswith("/pulls/9001/comments"):
        return [
            {
                "body": f"add {COPIED} 1 here",
                "user": {"login": "rev"},
                "created_at": "2025-01-03",
                "path": "t.py",
            }
        ]
    raise AssertionError(url)


def test_hidden_until_the_task_is_scored(settings):
    with pytest.raises(reference.ReferenceNotAllowed):
        reference.collect(settings, "patroni__patroni-1", _fetch)
    with pytest.raises(reference.ReferenceNotAllowed):
        reference.read(settings, "patroni__patroni-1")
    assert reference.collect_safely(settings, "patroni__patroni-1", _fetch) is None
    run_store.save(
        settings,
        RunRecord(run_id="x", task_id="patroni__patroni-1", arm="copilot", model="m", status=RunStatus.DONE),
    )
    assert not reference.is_scored(settings, "patroni__patroni-1")  # finished but not graded


def test_collect_keeps_discussion_and_withholds_leaks(settings):
    _score(settings, 1)
    data = reference.collect(settings, "patroni__patroni-1", _fetch)
    bodies = [c["body"] for c in data["comments"]]
    assert "Looks right to me." in bodies and "approve" in bodies
    assert any("standby list" in b for b in bodies)  # the dataset's issue discussion
    assert not any("test_quorum_switchover_1" in b or "#9002" in b or COPIED in b for b in bodies)
    reasons = {w["reason"] for w in data["withheld"]}
    assert {
        "mentions a hidden test",
        "refers to another benchmark task's issue or pull request",
        "copies the hidden test code",
    } <= reasons or len(reasons) >= 2
    assert all("body" not in w for w in data["withheld"])  # the rule only, never the text
    assert data["pr"]["title"] == "Fix the standby list" and data["pr"]["author"] == "dev"
    assert "compute_the_standby_list_1" in data["reference_diff"]
    assert COPIED not in json.dumps(data)  # the test patch never lands in the record
    assert reference.read(settings, "patroni__patroni-1")["task_id"] == "patroni__patroni-1"


def test_unavailable_pr_is_recorded_not_invented(settings):
    _score(settings, 1)

    def down(url: str):
        raise OSError("no network")

    data = reference.collect(settings, "patroni__patroni-1", down)
    assert data["pr"] is None and len(data["unavailable"]) == 4
    assert data["reference_diff"] and data["comments"]  # the dataset's own material stays


def test_development_marker(settings):
    _score(settings, 1)
    reference.collect(settings, "patroni__patroni-1", _fetch)
    assert reference.development_tasks(settings) == set()
    reference.mark_used(settings, "patroni__patroni-1")
    assert reference.development_tasks(settings) == {"patroni__patroni-1"}
    text = reference.reference_text(reference.read(settings, "patroni__patroni-1"))
    assert "Reference diff" in text and "rev2" not in text


def test_reference_folder_is_never_mounted():
    src = Path(__file__).resolve().parents[2] / "src" / "factory_poc"
    for rel in ("services/agent_runner.py", "services/factory_run.py", "services/pipeline.py"):
        assert "reference_dir" not in (src / rel).read_text(), rel


def test_different_approach_is_flagged_for_review_and_changes_nothing(settings):
    same = "diff --git a/x b/x\n--- a/x\n+++ b/x\n+    value_1 = compute_the_standby_list_1()\n"
    other = "diff --git a/y b/y\n--- a/y\n+++ b/y\n+    something_else_entirely = rebuild_everything()\n"
    assert reference.compare_patches(same, same)["differs"] is False
    found = reference.compare_patches(other, same)
    assert found["differs"] and found["patch_files"] == ["y"] and found["reference_files"] == ["x"]
    assert "kit is not changed" in found["description"]


def test_note_approach_stores_the_flag_and_links_the_handoff(settings):
    _score(settings, 1)
    run = run_store.load(settings, "r1")
    d = run_store.run_dir(settings, "r1")
    (d / "patch.diff").write_text(
        "diff --git a/y b/y\n--- a/y\n+++ b/y\n+    rebuild_everything_from_scratch = 1\n"
    )
    (d / "handoff.json").write_text(json.dumps({"reference": {"available": False}}))
    found = reference.note_approach(settings, run, _fetch)
    assert found and found["differs"] and found["run_id"] == "r1"
    saved = reference.read(settings, "patroni__patroni-1")
    assert saved["approach"]["patch_file"] == "runs/r1/patch.diff" and saved["used_for_learning"] is False
    linked = json.loads((d / "handoff.json").read_text())["reference"]
    assert linked["available"] and linked["approach"]["differs"] and "reference_diff" not in linked
    assert reference.development_tasks(settings) == set()  # a flag is not learning
    # an unsolved task has nothing to compare
    run_store.save(
        settings,
        RunRecord(
            run_id="r2",
            task_id="patroni__patroni-2",
            arm="copilot",
            model="m",
            status=RunStatus.DONE,
            resolved=False,
        ),
    )
    assert reference.note_approach(settings, run_store.load(settings, "r2"), _fetch) is None
