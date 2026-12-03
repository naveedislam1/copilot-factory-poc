"""A timeline of the patch at each point of a factory run, built from what the driver already saved.

The driver is frozen, so it takes no extra snapshots. It does leave the reviewer's prompt for every round
(`scratch/review-<n>.prompt.txt`), and that prompt carries the full patch as it stood at that moment. So the
patch after implement and after each repair is read from there. A point we cannot read is marked missing with
the reason; nothing is rebuilt or guessed. Points inside a round (before a local check, after one edit) were
never captured, and the file says so.
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from factory_poc.services import factory_run

DIFF_MARK = "## The change (diff)\n"
DIFF_LIMIT = 40000  # review_prompt cuts the diff here, so a diff this long may be incomplete
NOT_CAPTURED = (
    "not captured: the driver is frozen and takes one patch per round; the agent's own edits and test runs "
    "inside a round are in its transcript, not as patches"
)


def _diff_from_review_prompt(path: Path) -> str | None:
    if not path.is_file():
        return None
    text = path.read_text(errors="replace")
    i = text.find(DIFF_MARK)
    return text[i + len(DIFF_MARK) :] if i >= 0 else None


def _numstat(diff: str) -> dict[str, Any]:
    files = sorted(set(re.findall(r"^diff --git a/(\S+) b/", diff, flags=re.M)))
    added = sum(1 for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---"))
    return {"files": files, "added": added, "removed": removed}


def _point(point: str, label: str, diff: str | None, source: str, failed: list[str] | None) -> dict[str, Any]:
    if diff is None:
        return {
            "point": point,
            "label": label,
            "status": "missing",
            "reason": f"no {source}",
            "failed_gates": failed,
        }
    if not diff.strip():
        return {"point": point, "label": label, "status": "captured", "source": source, "empty": True,
                "failed_gates": failed}  # fmt: skip
    return {
        "point": point,
        "label": label,
        "status": "captured",
        "source": source,
        "truncated": len(diff) >= DIFF_LIMIT,
        "sha256": hashlib.sha256(diff.encode()).hexdigest()[:16],
        "failed_gates": failed,
        **_numstat(diff),
        "diff": diff,
    }


def build(run_dir: Path) -> dict[str, Any] | None:
    """The snapshot timeline for one factory run, or None when the driver left no evidence."""
    ev = factory_run.read_evidence(run_dir)
    if ev is None:
        return None
    history = ev.get("history", [])
    scratch = run_dir / "scratch"
    points: list[dict[str, Any]] = []
    for h in history:
        n = h["round"]
        point = "after implement" if n == 0 else f"after repair {n}"
        diff = _diff_from_review_prompt(scratch / f"review-{n}.prompt.txt")
        points.append(_point(point, f"round {n}", diff, f"review-{n}.prompt.txt", h.get("failed")))
    final = run_dir / "patch.diff"
    points.append(
        _point("final patch", "submitted", final.read_text() if final.is_file() else None, "patch.diff", None)
    )
    return {
        "points": points,
        "inside_a_round": {"status": "missing", "reason": NOT_CAPTURED},
        "transcripts": sorted(p.name for p in scratch.glob("*.transcript.txt")) if scratch.is_dir() else [],
    }


def write(run_dir: Path) -> None:
    """Save snapshots.json beside the evidence. Never raises: a report must not fail a run."""
    try:
        data = build(run_dir)
        if data is not None:
            (run_dir / "snapshots.json").write_text(json.dumps(data, indent=2))
    except (OSError, ValueError, KeyError):
        return


def read(run_dir: Path) -> dict[str, Any] | None:
    p = run_dir / "snapshots.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())  # type: ignore[no-any-return]
    except json.JSONDecodeError:
        return None
