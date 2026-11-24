"""Grading. This is the only module (with dataset.read_answer_key) that touches the answer key."""

import json
import subprocess
import sys
from pathlib import Path

from factory_poc.config import Settings
from factory_poc.schemas.models import PreflightResult
from factory_poc.services import dataset
from factory_poc.services.patch import drop_files, files_in_patch

# A harmless patch that adds an unused file. The harness skips EMPTY patches without running
# any tests, so an empty patch would prove nothing; this one makes the tests actually run.
NOOP_PATCH = (
    "diff --git a/poc_noop.txt b/poc_noop.txt\nnew file mode 100644\n"
    "--- /dev/null\n+++ b/poc_noop.txt\n@@ -0,0 +1 @@\n+noop\n"
)


def _evaluate(settings: Settings, task_id: str, patch: str | None, out_dir: Path) -> bool | None:
    """patch=None means: apply the gold patch (preflight)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    patch_arg = "gold"
    if patch is not None:
        preds = out_dir / "preds.json"
        preds.write_text(json.dumps({task_id: {"model_patch": patch}}))
        patch_arg = str(preds.resolve())
    cmd = [
        sys.executable,
        "-m",
        "evaluation.evaluation",
        "--dataset",
        str((settings.answer_key_dir / "dataset.jsonl").resolve()),
        "--platform",
        "linux",
        "--patch_dir",
        patch_arg,
        "--output_dir",
        str(out_dir.resolve()),
        "--workers",
        "1",
        "--overwrite",
        "1",
        "--instance_ids",
        task_id,
    ]
    # The harness puts <cwd>/launch on sys.path, so it must run from its own checkout.
    proc = subprocess.run(cmd, cwd=settings.harness_dir, capture_output=True, text=True, check=False)
    (out_dir / "eval_stdout.log").write_text(proc.stdout + "\n--- stderr ---\n" + proc.stderr)
    report = out_dir / task_id / "report.json"
    if not report.is_file():
        return None
    return bool(json.loads(report.read_text()).get("resolved"))


def preflight(settings: Settings, task_id: str, kind: str) -> PreflightResult:
    out_dir = settings.runs_dir / "_preflight" / f"{task_id}-{kind}"
    patch = NOOP_PATCH if kind == "noop" else None
    resolved = _evaluate(settings, task_id, patch, out_dir)
    expected = kind != "noop"
    return PreflightResult(
        task_id=task_id,
        kind=kind,
        resolved=resolved,
        expected=expected,  # type: ignore[arg-type]
        ok=resolved is expected,
        log_path=str(out_dir / "eval_stdout.log"),
    )


def grade_agent_patch(
    settings: Settings, task_id: str, run_dir: Path, raw_patch: str
) -> tuple[bool | None, str]:
    """Drop edits to files the hidden test patch touches, store them apart, then grade."""
    key = dataset.read_answer_key(settings, task_id)
    patch, removed = drop_files(raw_patch, files_in_patch(key["test_patch"]))
    (run_dir / "patch.diff").write_text(patch)
    (run_dir / "agent_test_changes.diff").write_text(removed)
    if not patch.strip():
        return False, str(run_dir / "patch.diff")
    resolved = _evaluate(settings, task_id, patch, run_dir / "eval")
    log = run_dir / "eval" / "eval_stdout.log"
    if resolved is None:
        raise RuntimeError(f"evaluator produced no verdict for {task_id}: {_log_tail(log)} (full log: {log})")
    return resolved, str(log)


def _log_tail(log: Path, lines: int = 8) -> str:
    """The last non-empty lines of the evaluator log, one line, so the real cause shows in the record."""
    if not log.is_file():
        return "no log written"
    tail = [ln.strip() for ln in log.read_text(errors="replace").splitlines() if ln.strip()][-lines:]
    return " | ".join(tail)[:600]


def classify_preflight(results: list[PreflightResult]) -> str:
    """ok | flaky | excluded: gold must resolve, no-op must not, a second gold run decides flaky."""
    by_kind = {r.kind: r for r in results}
    if not by_kind["gold"].ok or not by_kind["noop"].ok:
        return "excluded"
    repeat = by_kind.get("gold_repeat")
    return "ok" if repeat is None or repeat.ok else "flaky"
