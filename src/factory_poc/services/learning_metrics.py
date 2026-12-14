"""Is the learning working? Counts from the runs and lessons on disk; no percentage without its counts.

With about twenty tasks and one run per task, differences are small. Every block says how many runs it has.
"""

import json
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, LessonStatus, RunRecord, RunStatus, Stage
from factory_poc.services import dataset, evidence, lessons, run_store

FACTORY = (Configuration.FACTORY, Configuration.LEARNING_FACTORY)
VALIDATIONS = ("fixed", "no_effect", "regression", "skipped")


def unstated_details(settings: Settings) -> dict[str, str]:
    """task id -> kind, for tasks whose hidden test needs something the issue never states.

    A reporting label made after the run (experiment/unstated_details.json); the agent never sees it. It is
    shown next to the plain pass count, never in place of it.
    """
    path = settings.root / "experiment" / "unstated_details.json"
    if not path.is_file():
        return {}
    tasks = json.loads(path.read_text()).get("tasks", {})
    return {t: v.get("kind", "") for t, v in tasks.items()}


def _first_runs(settings: Settings) -> list[tuple[int, RunRecord]]:
    """The first counted main-stage factory run of each learning task, in task order."""
    order = [
        t.instance_id for t in dataset.ordered_tasks(settings) if t.instance_id not in settings.held_out_tasks
    ]
    first: dict[str, RunRecord] = {}
    for r in sorted(run_store.list_runs(settings), key=lambda r: r.run_id):
        if (
            r.stage is Stage.MAIN
            and r.configuration in FACTORY
            and r.status is RunStatus.DONE
            and r.resolved is not None
            and not r.excluded
            and r.task_id in order
        ):
            first.setdefault(r.task_id, r)
    return [(order.index(t), r) for t, r in sorted(first.items(), key=lambda p: order.index(p[0]))]


def _row(settings: Settings, pos: int, r: RunRecord) -> dict[str, Any]:
    ev = evidence._read_evidence(settings, r.run_id) or {}  # noqa: SLF001
    unstated = unstated_details(settings).get(r.task_id) if not r.resolved else None
    repairs = ev.get("repair_rounds") or 0
    return {
        "task_id": r.task_id, "pos": pos, "resolved": bool(r.resolved), "repairs": repairs,
        "first_pass": bool(r.resolved) and repairs == 0,
        "credits": (r.usage.ai_credits if r.usage else None), "minutes": r.minutes,
        "offered": list(r.lessons_offered), "opened": list(r.kit_items_loaded), "unstated": unstated,
    }  # fmt: skip


def _avg(xs: list[float | None]) -> float | None:
    v = [x for x in xs if x is not None]
    return round(sum(v) / len(v), 1) if v else None


def _block(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    failed = [r for r in rows if not r["resolved"]]
    return {
        "runs": n,
        "passes": sum(r["resolved"] for r in rows),
        "not_fixed": len(failed),
        "not_fixed_invented_name": sum(r["unstated"] == "invented_name" for r in failed),
        "not_fixed_hints_only": sum(r["unstated"] == "hints_only" for r in failed),
        "not_fixed_other": sum(r["unstated"] not in ("invented_name", "hints_only") for r in failed),
        "first_pass": sum(r["first_pass"] for r in rows),
        "avg_credits": _avg([r["credits"] for r in rows]),
        "avg_minutes": _avg([r["minutes"] for r in rows]),
    }


def compute(settings: Settings) -> dict[str, Any]:
    rows = [_row(settings, pos, r) for pos, r in _first_runs(settings)]
    half = len(rows) // 2
    every = lessons.list_lessons(settings)
    by_status: dict[str, int] = {}
    for x in every:
        by_status[x.status.value] = by_status.get(x.status.value, 0) + 1
    per_lesson = []
    for x in every:
        if x.status is not LessonStatus.APPROVED or x.trigger_task_id is None:
            continue
        after = [r for r in rows if r["task_id"] != x.trigger_task_id and _is_after(settings, r, x)]
        offered = [r for r in after if x.lesson_id in r["offered"]]
        opened = [r for r in after if any(f in r["opened"] for f in x.files)]
        rest = [r for r in after if r not in offered]
        per_lesson.append({
            "lesson_id": x.lesson_id, "title": x.title, "generality": x.generality or "-",
            "validation": x.validation or "-", "later_runs": len(after),
            "offered": len(offered), "pass_offered": sum(r["resolved"] for r in offered),
            "pass_not_offered": sum(r["resolved"] for r in rest), "not_offered": len(rest),
            "files_opened": len(opened),
        })  # fmt: skip
    revised = [x for x in every if x.revises]
    return {
        "tasks_run": len(rows),
        "first_half": _block(rows[:half]), "second_half": _block(rows[half:]), "all": _block(rows),
        "lessons": {
            "by_status": by_status,
            "revisions": len(revised),
            "revisions_approved": sum(x.status is LessonStatus.APPROVED for x in revised),
            "validation": {k: sum(1 for x in every if x.validation == k) for k in VALIDATIONS},
        },
        "per_lesson": per_lesson,
        "rows": rows,
        "note": "Counts only. With about twenty tasks, a difference of one or two passes is within chance.",
    }  # fmt: skip


def _is_after(settings: Settings, row: dict[str, Any], lesson: Any) -> bool:
    order = [t.instance_id for t in dataset.ordered_tasks(settings)]
    return lesson.trigger_task_id in order and order.index(row["task_id"]) > order.index(
        lesson.trigger_task_id
    )
