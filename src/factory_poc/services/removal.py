# ruff: noqa: E501
"""Removal checks (plan Step 12): did a lesson really cause a learning gain?

For a task where the learning factory did better than the plain factory, and a lesson from the same cluster was
in the kit, run the task again on a kit with that one lesson taken out. If the fix now fails, the lesson is
credited; if it still passes, the gain is not attributed to it.

The kit without the lesson is a throw-away clone under runs/_kits. The live kit is never touched. These runs use
stage removal_check, so they never enter a pass rate.
"""

import re
import subprocess
from pathlib import Path

from factory_poc.config import Settings
from factory_poc.schemas.models import (
    Configuration,
    Lesson,
    LessonStatus,
    RunRecord,
    RunRequest,
    RunStatus,
    Stage,
)
from factory_poc.services import kitstore, lessons, metrics, orchestrator, pipeline, run_store


class RemovalError(RuntimeError):
    pass


def candidates(settings: Settings) -> list[dict[str, str]]:
    """(task, lesson) pairs that still need a removal check: a learning gain with that lesson in the kit."""
    runs = run_store.list_runs(settings)
    done = {
        (r.task_id, r.removed_lesson_id)
        for r in runs
        if r.stage is Stage.REMOVAL_CHECK and r.status is RunStatus.DONE and not r.excluded
    }
    out = []
    for row in metrics.compute(settings)["tasks"]:
        if row["learning_category"] != "gain":
            continue
        for lid in metrics.lessons_in_kit(settings, row["task_id"], row["cluster_id"]):
            if (row["task_id"], lid) not in done:
                out.append({"task_id": row["task_id"], "lesson_id": lid})
    return out


def _previous_version(lesson: Lesson) -> str:
    m = re.fullmatch(r"v(\d+)", lesson.kit_version_after or "")
    if not m:
        raise RemovalError(f"{lesson.lesson_id} has no kit version, so its change cannot be located")
    return f"v{int(m.group(1)) - 1}"


def kit_without(settings: Settings, lesson_id: str) -> tuple[Path, str]:
    """Clone the live kit and reverse one approved lesson in it. Returns (path, commit of the clone)."""
    lesson = lessons.load(settings, lesson_id)
    if lesson.status is not LessonStatus.APPROVED or not lesson.kit_version_after:
        raise RemovalError(f"{lesson_id} is not an approved lesson in the kit")
    live = kitstore.kit_dir(settings)
    dest = settings.runs_dir / "_kits" / f"without-{lesson_id}"
    if dest.exists():
        subprocess.run(["rm", "-rf", str(dest)], check=True)  # noqa: S603, S607 - our own throw-away clone
    dest.parent.mkdir(parents=True, exist_ok=True)
    kitstore.git(dest.parent, "clone", "-q", "--no-hardlinks", str(live), str(dest))
    patch = kitstore.git(live, "diff", _previous_version(lesson), lesson.kit_version_after)
    if not patch.strip():
        raise RemovalError(f"{lesson_id} changed nothing in the kit")
    applied = subprocess.run(
        ["git", "-C", str(dest), "apply", "-R", "--whitespace=nowarn", "-"],
        input=patch, text=True, capture_output=True, check=False,
    )  # fmt: skip
    if applied.returncode != 0:
        raise RemovalError(
            f"cannot take {lesson_id} out cleanly (a later lesson edits the same lines): {applied.stderr.strip()[:200]}"
        )
    return dest, kitstore.commit(dest, f"Kit without {lesson_id} (removal check)")


def run_check(settings: Settings, task_id: str, lesson_id: str, poll: float = 5.0) -> RunRecord:
    """Run one task on the kit without one lesson and wait for the graded result."""
    path, commit = kit_without(settings, lesson_id)
    ks = settings.model_copy(update={"kit_override": path})
    req = RunRequest(
        task_id=task_id,
        configuration=Configuration.LEARNING_FACTORY,
        stage=Stage.REMOVAL_CHECK,
        repetition=pipeline.next_repetition(settings, task_id),
        kit_version=commit,
        removed_lesson_id=lesson_id,
    )
    rec = pipeline.create_run(ks, req, learning=True)
    return orchestrator._wait_for(settings, rec.run_id, poll)  # noqa: SLF001
