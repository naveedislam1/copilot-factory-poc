"""Copy finished runs into a tidy, shareable tree: exports/<stamp>/<task>/<run folder>/ plus index.csv.

Only safe files are copied: the record, the final patch, the factory's evidence, verdict, review and events.
Never the evaluator output (`eval/` holds hidden test names and logs), the agent's test edits, raw agent logs,
telemetry or transcripts, unless `include_transcripts` is set.
"""

import csv
import shutil
from datetime import UTC, datetime
from pathlib import Path

from factory_poc.config import Settings
from factory_poc.schemas.models import RunStatus
from factory_poc.services import run_store

SAFE_FILES = (
    "record.json",
    "patch.diff",
    "evidence.json",
    "snapshots.json",
    "verdict.json",
    "review.json",
    "driver_events.json",
    "usage.json",
)
TRANSCRIPT_FILES = ("prompt.txt", "transcript.txt")
INDEX_COLUMNS = (
    "task_id",
    "configuration",
    "stage",
    "kit_version",
    "repetition",
    "status",
    "outcome",
    "bug_tests",
    "regression_tests",
    "resolved",
    "ready",
    "minutes",
    "tokens",
    "started_at",
    "run_id",
    "folder",
)


def folder_name(record) -> str:
    """<configuration>__<stage>__<kit>__r<n>__<start time>: the run id facts without the task."""
    parts = record.run_id.split("-", 1)
    stamp = parts[0]
    kit = record.kit_version[:7] if record.kit_version else "nokit"
    return f"{record.configuration.value}__{record.stage.value}__{kit}__r{record.repetition}__{stamp}"


def export_runs(
    settings: Settings,
    out_root: Path | None = None,
    task_id: str | None = None,
    include_transcripts: bool = False,
    include_excluded: bool = False,
) -> Path:
    """Export finished runs; returns the export directory. Runs still going or queued are skipped."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    out = (out_root or settings.root / "exports") / stamp
    files = SAFE_FILES + (TRANSCRIPT_FILES if include_transcripts else ())
    rows = []
    for rec in sorted(run_store.list_runs(settings), key=lambda r: r.run_id):
        if task_id and rec.task_id != task_id:
            continue
        if rec.status in (RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.GRADING) or (
            rec.excluded and not include_excluded
        ):
            continue
        src = run_store.run_dir(settings, rec.run_id)
        dest = out / rec.task_id / folder_name(rec)
        dest.mkdir(parents=True, exist_ok=True)
        for name in files:
            if (src / name).is_file():
                shutil.copy2(src / name, dest / name)
        rows.append(
            {
                "task_id": rec.task_id,
                "configuration": rec.configuration.value,
                "stage": rec.stage.value,
                "kit_version": rec.kit_version[:7] if rec.kit_version else "",
                "repetition": rec.repetition,
                "status": rec.status.value,
                "outcome": rec.outcome or "",
                "bug_tests": rec.bug_tests,
                "regression_tests": rec.regression_tests,
                "resolved": "" if rec.resolved is None else rec.resolved,
                "ready": "" if rec.ready is None else rec.ready,
                "minutes": "" if rec.minutes is None else round(rec.minutes, 1),
                "tokens": rec.tokens or "",
                "started_at": rec.started_at.isoformat() if rec.started_at else "",
                "run_id": rec.run_id,
                "folder": f"{rec.task_id}/{dest.name}",
            }
        )
    out.mkdir(parents=True, exist_ok=True)
    _write_curve(settings, out / "curve.csv")
    with (out / "index.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=INDEX_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return out


def _write_curve(settings: Settings, path: Path) -> None:
    """The improvement curve behind the Results page: cumulative pass rate by task, per setup."""
    from factory_poc.services import metrics

    cols = (
        "n",
        "task_id",
        "baseline_cum_pct",
        "factory_cum_pct",
        "learning_cum_pct",
        "lessons_in_kit",
        "lesson_here",
    )
    try:
        curve = metrics.compute(settings)["curve"]
    except Exception:  # noqa: BLE001 - an export must not fail because metrics cannot be built (no tasks loaded)
        curve = []
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(curve)
