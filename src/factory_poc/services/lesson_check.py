"""The check report: practice runs of the Factory on the kit, grouped by kit version.

Reads run records and lessons only. A practice run (stage learning_dev) never counts toward a result and
writes no lesson. This report shows what such runs did on each kit version and which lessons that version
added, so a person can see whether the updated lessons changed anything. It uses no answer key beyond
`resolved`.
"""

import re
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, Lesson, LessonStatus, RunRecord, Stage
from factory_poc.services import dataset, kitstore, lessons, run_store


def _version_order(label: str) -> tuple[int, str]:
    m = re.fullmatch(r"v(\d+)", label)
    return (int(m.group(1)) if m else 10**9, label)


def _result(r: RunRecord) -> str:
    if r.resolved is True:
        return "passed"
    if r.resolved is False:
        return "not passed"
    return "pending" if r.status.value in ("queued", "running") else "not graded"


def _row(r: RunRecord, order: dict[str, int]) -> dict[str, Any]:
    return {
        "order": order.get(r.task_id),
        "task_id": r.task_id,
        "run_id": r.run_id,
        "repetition": r.repetition,
        "status": r.status.value,
        "result": _result(r),
        "verdict": r.ready_reason or "",
        "ready": r.ready,
        "credits": r.usage.ai_credits if r.usage else None,
        "usd": r.usage.usd_estimate if r.usage else None,
        "minutes": r.minutes,
        "offered": list(r.lessons_offered),
    }


def _lessons_added(items: list[Lesson], label: str) -> list[dict[str, str]]:
    out = []
    for x in items:
        if x.status in (LessonStatus.APPROVED, LessonStatus.REVERTED) and (
            x.kit_version_after or ""
        ).startswith(label):
            out.append({"id": x.lesson_id, "title": x.title, "status": x.status.value, "kind": x.kind.value})
    return sorted(out, key=lambda d: d["id"])


def compute(settings: Settings) -> dict[str, Any]:
    order = {t.instance_id: i + 1 for i, t in enumerate(dataset.ordered_tasks(settings))}
    practice = [
        r
        for r in run_store.list_runs(settings)
        if r.configuration in (Configuration.FACTORY, Configuration.LEARNING_FACTORY)
        and r.stage == Stage.LEARNING_DEV
        and r.kit_version
    ]
    all_lessons = lessons.list_lessons(settings)
    labelled: dict[str, list[RunRecord]] = {}
    for r in practice:
        labelled.setdefault(kitstore.version_label(settings, r.kit_version), []).append(r)
    kits = []
    for label in sorted(labelled, key=_version_order):
        runs = sorted(labelled[label], key=lambda r: (order.get(r.task_id, 10**6), r.run_id))
        rows = [_row(r, order) for r in runs]
        graded = [x for x in rows if x["result"] in ("passed", "not passed")]
        kits.append(
            {
                "label": label,
                "lessons": _lessons_added(all_lessons, label),
                "runs": rows,
                "total": len(rows),
                "graded": len(graded),
                "passed": sum(1 for x in graded if x["result"] == "passed"),
                "credits": round(sum(x["credits"] or 0 for x in rows), 1),
                "usd": round(sum(x["usd"] or 0 for x in rows), 2),
            }
        )
    tasks = sorted({x["task_id"] for k in kits for x in k["runs"]}, key=lambda t: order.get(t, 10**6))
    matrix: dict[str, dict[str, str]] = {}
    for t in tasks:
        cell = {}
        for k in kits:
            graded = [x for x in k["runs"] if x["task_id"] == t and x["result"] in ("passed", "not passed")]
            cell[k["label"]] = (
                f"{sum(x['result'] == 'passed' for x in graded)}/{len(graded)}" if graded else ""
            )
        matrix[t] = cell
    try:
        current = kitstore.version_label(settings)
    except Exception:  # noqa: BLE001 - the page must open even when the kit is missing
        current = ""
    return {
        "current_kit": current,
        "kits": kits,
        "tasks": [{"id": t, "order": order.get(t)} for t in tasks],
        "matrix": matrix,
    }
