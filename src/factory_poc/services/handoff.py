"""The handoff record: one file per task run, built from run files, for the outer loop.

The record has five parts: Task, Kit, Work, Feedback and Reference. It holds links to the run's files,
not copies of them. Nothing from the evaluator's folder goes in: no hidden test names, assertions or logs,
only the overall result and the coarse bug-test and regression-test status.

Reference (the reference diff and the PR discussion) is available only after a task has been scored. It is
collected by `services/reference.py`, which then links it here; until then the record says so.
"""

import json
from pathlib import Path
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import RunRecord, RunStatus
from factory_poc.services import (
    dataset,
    factory_run,
    kitstore,
    outcome,
    reference,
    run_store,
    session_events,
    session_markdown,
)

SESSION_FILES = ("session.md", "session-state")  # the readable export, and the CLI's own session events


def stop_reason(record: RunRecord, ev: dict[str, Any] | None, patch_empty: bool) -> str:
    """Why the session ended, in the manager's words: patch ready, progress stalled or work limit reached."""
    if record.status is RunStatus.FAILED:
        where = record.failed_stage or "unknown stage"
        return f"run did not finish ({where}): {record.error or 'no error text'}"
    if record.timed_out:
        return "work limit reached: the time limit ended the session"
    if ev is not None:
        verdict = ev.get("verdict", {})
        rounds = ev.get("repair_rounds") or 0
        if verdict.get("ready"):
            return "patch ready: all required checks passed" + (
                f" after {rounds} repair round(s)" if rounds else ""
            )
        reason = str(verdict.get("reason", "")).strip()
        if reason.split(":", 1)[0] in ("time", "budget", "implement", "review", "repair"):
            return f"work limit reached: {reason}"
        return f"progress stalled: checks still failing after {rounds} repair round(s): {reason}"
    if patch_empty:
        return "session ended with no patch"
    return "session ended with a patch (no factory driver, so no check results)"


def _links(run_dir: Path) -> dict[str, str | None]:
    """Paths of the run's files, relative to the run folder. A file that is missing is None."""

    def rel(name: str) -> str | None:
        return name if (run_dir / name).exists() else None

    return {
        "final_patch": rel("patch.diff"),
        "patch_snapshots": rel("snapshots.json"),
        "driver_events": rel("driver_events.json"),
        "evidence": rel("evidence.json"),
        "transcript": rel("transcript.txt"),
        "session_markdown": rel("session.md"),
        "session_events": rel("session-state"),
        "usage": rel("usage.json"),
    }


def kit_available(settings: Settings, record: RunRecord) -> dict[str, Any]:
    """What the kit offered the agent for this run: its contents list and files at the version that was used.

    Read from the kit's own git history at the recorded commit, so a later lesson never changes what an
    earlier run is shown to have had. Plain Copilot gets no kit.
    """
    if record.kit_version is None:
        return {"note": "no kit: plain Copilot gets only the issue"}
    repo = kitstore.kit_dir(settings)
    try:
        listing = kitstore.git(repo, "ls-tree", "-r", "--name-only", record.kit_version, check=False)
        index = kitstore.git(repo, "show", f"{record.kit_version}:INDEX.md", check=False)
    except (OSError, RuntimeError, kitstore.KitError):
        return {"note": "the kit version used by this run could not be read"}
    files = [f for f in listing.splitlines() if f]
    if not files:
        return {"note": "the kit version used by this run could not be read"}
    groups: dict[str, list[str]] = {}
    for f in files:
        groups.setdefault(f.split("/")[0] if "/" in f else "(top level)", []).append(f)
    return {"index": index[:4000], "files_by_folder": groups}


def reference_part(settings: Settings, record: RunRecord) -> dict[str, Any]:
    """Links to the reference once it has been collected (only possible after scoring), else a plain note."""
    path = reference.reference_path(settings, record.task_id)
    if record.resolved is not None and path.is_file():
        try:
            return reference.summary_of(json.loads(path.read_text()))
        except (OSError, ValueError):
            pass
    return {"available": False, "note": "the reference is collected after the task is scored"}


def build(settings: Settings, record: RunRecord, run_dir: Path) -> dict[str, Any]:
    ev = factory_run.read_evidence(run_dir)
    patch = run_dir / "patch.diff"
    patch_empty = not patch.is_file() or not patch.read_text().strip()
    task = dataset.get_task(settings, record.task_id)
    gates = {k: v.get("status") for k, v in (ev or {}).get("gates", {}).items()}
    if record.resolved is None:
        overall = "not scored"
    elif record.resolved:
        overall = "resolved"
    else:
        overall = "unresolved"
    reason = None
    if (
        record.resolved is False
        and record.bug_tests == outcome.PASSED
        and record.regression_tests == outcome.FAILED
    ):
        reason = "unresolved: bug test passed, regression introduced"
    return {
        "run_id": record.run_id,
        "task": {
            "task_id": record.task_id,
            "issue": task.problem_statement,
            "historical_code": {"repo": task.repo, "base_commit": task.base_commit},
        },
        "kit": {
            "configuration": record.configuration.value,
            "version": record.kit_version,
            "available_to_the_agent": kit_available(settings, record),
            "items_loaded_by_the_agent": record.kit_items_loaded,
        },
        "work": {
            "stop_reason": record.stop_reason,
            "repair_rounds": (ev or {}).get("repair_rounds"),
            "earlier_attempts": (ev or {}).get("history", []),
            "root_cause_written_by_agent": (ev or {}).get("root_cause", ""),
            "minutes": record.minutes,
            "timed_out": record.timed_out,
            "files": _links(run_dir),
            "local_commands": session_events.local_commands(run_dir),
        },
        "feedback": {
            "local_checks": gates,
            "factory_verdict": None
            if record.ready is None
            else {"ready": record.ready, "reason": record.ready_reason},
            "overall_verdict": overall,
            "bug_tests": record.bug_tests,
            "regression_tests": record.regression_tests,
            "reason": reason,
            "outcome": record.outcome,
            "task_status": record.task_status,
            "status_detail": record.status_detail,
            "evaluation_flags": record.evaluation_flags,
        },
        "reference": reference_part(settings, record),
        "patch_empty": patch_empty,
    }


def write(settings: Settings, record: RunRecord, run_dir: Path) -> None:
    """Set the status fields and write handoff.json. Never raises: a record must not fail a run."""
    session_markdown.ensure(
        run_dir
    )  # a readable session.md from the saved events (never replaces an existing one)
    try:
        ev = factory_run.read_evidence(run_dir)
        patch = run_dir / "patch.diff"
        patch_empty = not patch.is_file() or not patch.read_text().strip()
        record.task_status, record.status_detail = outcome.task_status(
            record, (ev or {}).get("repair_rounds") if ev is not None else None
        )
        record.evaluation_flags = outcome.evaluation_flags(record)
        record.stop_reason = stop_reason(record, ev, patch_empty)
        (run_dir / "handoff.json").write_text(json.dumps(build(settings, record, run_dir), indent=2))
    except (OSError, ValueError, KeyError):
        return


def read(run_dir: Path) -> dict[str, Any] | None:
    p = run_dir / "handoff.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())  # type: ignore[no-any-return]
    except json.JSONDecodeError:
        return None


def backfill(settings: Settings, dry_run: bool = False) -> dict[str, int]:
    """Give runs made before the task statuses existed a status and a handoff record.

    Only runs without a task status are touched, so it is safe to run again. Nothing already recorded is
    changed: a missing outcome is worked out from the run's own files, and the result, the exclusion and the
    usage stay as they are. A run still going, or stopped by a person, is skipped.
    """
    counts: dict[str, int] = {"skipped": 0}
    for record in run_store.list_runs(settings):
        if record.task_status is not None or record.status not in (RunStatus.DONE, RunStatus.FAILED):
            counts["skipped"] += 1
            continue
        d = run_store.run_dir(settings, record.run_id)
        if record.outcome is None:
            patch = d / "patch.diff"
            patch_empty = not patch.is_file() or not patch.read_text().strip()
            if record.status is RunStatus.DONE and record.bug_tests == outcome.UNKNOWN:
                record.bug_tests, record.regression_tests = outcome.test_status(d / "eval", record.task_id)
            record.outcome = outcome.categorize(record, patch_empty)
        if dry_run:
            ev = factory_run.read_evidence(d)
            status, _ = outcome.task_status(
                record, (ev or {}).get("repair_rounds") if ev is not None else None
            )
        else:
            write(settings, record, d)
            run_store.save(settings, record)
            status = record.task_status
        counts[status or "no_status"] = counts.get(status or "no_status", 0) + 1
    if not dry_run:
        written = sum(
            session_markdown.ensure(run_store.run_dir(settings, r.run_id))
            for r in run_store.list_runs(settings)
        )
        if written:
            counts["session_markdown_written"] = written
    return counts
