import json
from pathlib import Path

from factory_poc.services import snapshots

DIFF = (
    "diff --git a/patroni/ha.py b/patroni/ha.py\n--- a/patroni/ha.py\n+++ b/patroni/ha.py\n"
    "@@ -1 +1,2 @@\n-a\n+b\n+c\n"
)


def _run(tmp_path: Path, rounds: int = 2) -> Path:
    d = tmp_path / "run"
    (d / "scratch").mkdir(parents=True)
    history = [{"round": n, "failed": ["G2"] if n < rounds - 1 else [], "gates": {}} for n in range(rounds)]
    (d / "evidence.json").write_text(json.dumps({"history": history}))
    for n in range(rounds):
        (d / "scratch" / f"review-{n}.prompt.txt").write_text(f"REVIEW\n## The change (diff)\n{DIFF}")
    (d / "patch.diff").write_text(DIFF)
    return d


def test_reads_one_patch_per_round_and_the_final_patch(tmp_path):
    out = snapshots.build(_run(tmp_path))
    names = [p["point"] for p in out["points"]]
    assert names == ["after implement", "after repair 1", "final patch"]
    first = out["points"][0]
    assert first["status"] == "captured" and first["files"] == ["patroni/ha.py"]
    assert (first["added"], first["removed"]) == (2, 1)
    assert first["failed_gates"] == ["G2"]


def test_a_missing_review_prompt_is_marked_missing_not_rebuilt(tmp_path):
    d = _run(tmp_path)
    (d / "scratch" / "review-1.prompt.txt").unlink()
    out = snapshots.build(d)
    assert out["points"][1]["status"] == "missing"
    assert "diff" not in out["points"][1]


def test_inside_a_round_is_always_marked_missing(tmp_path):
    assert snapshots.build(_run(tmp_path))["inside_a_round"]["status"] == "missing"


def test_a_long_diff_is_flagged_as_cut(tmp_path):
    d = _run(tmp_path, rounds=1)
    (d / "scratch" / "review-0.prompt.txt").write_text("## The change (diff)\n" + "+x\n" * 20000)
    assert snapshots.build(d)["points"][0]["truncated"] is True


def test_no_evidence_means_no_snapshots_file(tmp_path):
    (tmp_path / "r").mkdir()
    snapshots.write(tmp_path / "r")
    assert not (tmp_path / "r" / "snapshots.json").exists()


def test_write_then_read_round_trips(tmp_path):
    d = _run(tmp_path)
    snapshots.write(d)
    assert snapshots.read(d)["points"][-1]["point"] == "final patch"
