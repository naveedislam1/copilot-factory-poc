# ruff: noqa: E501
"""Step 10: the experiment's results, computed from run records only.

Deterministic: the same files always give the same numbers (no clock, no randomness, sorted everywhere).
Only counted runs are used: stage main, finished, graded, not excluded. One addition: baseline runs made in the
validation stage with the pinned model are counted too. They are the same plain-agent condition, and the plan
tops the baseline up to 3 repetitions rather than redoing it. Practice (learning_dev), validation,
removal-check and cancelled runs never enter a pass rate. The only answer-key information used is the boolean
`resolved` each run already carries.

Structure gain: factory vs baseline, per task.   Learning gain: learning factory vs factory, per task.
A task counts as a gain if its pass fraction rose, a regression if it fell, otherwise unchanged.
"""

from collections import defaultdict
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, LessonStatus, RunRecord, RunStatus, Stage
from factory_poc.services import dataset, lessons, outcome, precision, reference, run_store

CONFIGS = (Configuration.BASELINE, Configuration.FACTORY, Configuration.LEARNING_FACTORY)


def _frac(runs: list[RunRecord]) -> float | None:
    return round(sum(1 for r in runs if r.resolved) / len(runs), 4) if runs else None


def _category(before: float | None, after: float | None) -> str:
    if before is None or after is None:
        return "not comparable"
    return "gain" if after > before else "regression" if after < before else "unchanged"


def _in_experiment(settings: Settings, r: RunRecord) -> bool:
    if r.stage is Stage.MAIN:
        return True
    return (
        r.stage is Stage.VALIDATION
        and r.configuration is Configuration.BASELINE
        and r.model == settings.pinned_model
    )


def _outcomes(settings: Settings, c: Configuration) -> dict[str, int]:
    """Runs of one configuration by reporting category. Infrastructure errors are listed apart, not in the rate."""
    out = dict.fromkeys(outcome.CATEGORIES, 0)
    for r in run_store.list_runs(settings):
        if (
            r.configuration is c
            and not r.excluded
            and r.outcome in out
            and _in_experiment(settings, r)
            and r.task_id not in settings.held_out_tasks
        ):
            out[r.outcome] += 1
    return out


def _held_block(rs: list[RunRecord]) -> dict[str, Any]:
    done = sorted({r.task_id for r in rs})
    return {
        "tasks_run": len(done),
        "runs": len(rs),
        "resolved": sum(1 for r in rs if r.resolved),
        "rate_pct": round(100 * sum(1 for r in rs if r.resolved) / len(rs)) if rs else None,
    }


def _counted(settings: Settings) -> list[RunRecord]:
    return [
        r
        for r in run_store.list_runs(settings)
        if _in_experiment(settings, r)
        and r.status is RunStatus.DONE
        and r.resolved is not None
        and not r.excluded
    ]


def _order(settings: Settings) -> list[str]:
    """Task ids in learning order: oldest task first."""
    return [t.instance_id for t in dataset.ordered_tasks(settings)]


def lessons_in_kit(settings: Settings, task_id: str) -> list[str]:
    """Approved real lessons from earlier tasks: the ones in the kit before this task was tested."""
    order = _order(settings)
    pos = order.index(task_id) if task_id in order else len(order)
    return [
        x.lesson_id for x in lessons.list_lessons(settings)
        if x.status is LessonStatus.APPROVED and not x.practice and x.trigger_task_id in order[:pos]
    ]  # fmt: skip


def _attribution(settings: Settings, task_id: str, runs: list[RunRecord]) -> str:
    """Why a learning gain may be credited to a lesson. Honest labels, never a causal claim without a check."""
    ids = lessons_in_kit(settings, task_id)
    if not ids:
        return "no lesson was in the kit yet: not attributable (chance or other kit changes)"
    checks = [
        r
        for r in runs
        if r.stage is Stage.REMOVAL_CHECK and r.task_id == task_id and r.removed_lesson_id in ids
    ]
    if not checks:
        return f"lessons {', '.join(ids)} were in the kit; removal check not run yet"
    if all(not r.resolved for r in checks if r.status is RunStatus.DONE and not r.excluded):
        return f"confirmed: without {', '.join(sorted({r.removed_lesson_id or '' for r in checks}))} the fix fails"
    return "not confirmed: the fix still passes with the lesson removed"


def compute(settings: Settings) -> dict[str, Any]:
    held = set(settings.held_out_tasks)
    everything = _counted(settings)
    counted = [
        r for r in everything if r.task_id not in held
    ]  # the headline: the sequence, not the held-out set
    held_out = {
        c.value: _held_block([r for r in everything if r.task_id in held and r.configuration is c])
        for c in CONFIGS
    }
    by: dict[tuple[str, Configuration], list[RunRecord]] = defaultdict(list)
    for r in counted:
        by[(r.task_id, r.configuration)].append(r)
    all_runs = run_store.list_runs(settings)
    order = _order(settings)

    rows, curve, lessons_so_far = [], [], 0
    approved = {
        x.trigger_task_id: x
        for x in lessons.list_lessons(settings)
        if x.status is LessonStatus.APPROVED and not x.practice
    }
    cum = {c: [0, 0] for c in CONFIGS}
    for i, tid in enumerate(order, start=1):
        f = {c: _frac(by[(tid, c)]) for c in CONFIGS}
        n = {c: len(by[(tid, c)]) for c in CONFIGS}
        structure = _category(f[Configuration.BASELINE], f[Configuration.FACTORY])
        learning = _category(f[Configuration.FACTORY], f[Configuration.LEARNING_FACTORY])
        rows.append({
            "task_id": tid,
            "baseline": f[Configuration.BASELINE], "factory": f[Configuration.FACTORY], "learning": f[Configuration.LEARNING_FACTORY],
            "runs": {c.value: n[c] for c in CONFIGS},
            "structure": structure, "learning_category": learning,
            "attribution": _attribution(settings, tid, all_runs) if learning == "gain" else None,
            "lesson_after": approved[tid].lesson_id if tid in approved else None,
        })  # fmt: skip
        for c in cum:
            rs = by[(tid, c)]
            cum[c][0] += sum(1 for r in rs if r.resolved)
            cum[c][1] += len(rs)
        if tid in approved:
            lessons_so_far += 1
        curve.append({
            "baseline_cum_pct": round(100 * cum[Configuration.BASELINE][0] / cum[Configuration.BASELINE][1]) if cum[Configuration.BASELINE][1] else None,
            "n": i, "task_id": tid, "lessons_in_kit": lessons_so_far, "lesson_here": tid in approved,
            "factory_cum_pct": round(100 * cum[Configuration.FACTORY][0] / cum[Configuration.FACTORY][1]) if cum[Configuration.FACTORY][1] else None,
            "learning_cum_pct": round(100 * cum[Configuration.LEARNING_FACTORY][0] / cum[Configuration.LEARNING_FACTORY][1]) if cum[Configuration.LEARNING_FACTORY][1] else None,
        })  # fmt: skip

    summary: dict[str, Any] = {}
    for c in CONFIGS:
        rs = [r for r in counted if r.configuration is c]
        credits = round(sum(r.usage.ai_credits for r in rs if r.usage), 2)
        per_task = [
            x
            for x in (
                r[{"baseline": "baseline", "factory": "factory", "learning_factory": "learning"}[c.value]]
                for r in rows
            )
            if x is not None
        ]
        summary[c.value] = {
            "runs": len(rs), "resolve_rate_pct": round(100 * sum(1 for r in rs if r.resolved) / len(rs)) if rs else None,
            "mean_task_pass_fraction": round(sum(per_task) / len(per_task), 4) if per_task else None,
            "credits": credits, "credits_per_run": round(credits / len(rs), 2) if rs else None,
            "outcomes": _outcomes(settings, c),
        }  # fmt: skip
    gains = {
        key: {
            k: sum(1 for r in rows if r[col] == k)
            for k in ("gain", "unchanged", "regression", "not comparable")
        }
        for key, col in (("structure", "structure"), ("learning", "learning_category"))
    }
    all_lessons = lessons.list_lessons(settings)
    real = [x for x in all_lessons if not x.practice]
    development = reference.development_tasks(settings)
    for row in rows:
        row["development"] = row["task_id"] in development
    task_statuses = {
        c.value: {
            st: sum(1 for r in everything if r.configuration is c and r.task_status == st)
            for st in outcome.TASK_STATUSES
        }
        for c in CONFIGS
    }
    return {
        "task_statuses": task_statuses,
        "development_tasks": sorted(development),
        "evaluation_flags": [
            {"run_id": r.run_id, "task_id": r.task_id, "flags": r.evaluation_flags}
            for r in sorted(everything, key=lambda r: r.run_id)
            if r.evaluation_flags
        ],
        "summary": summary,
        "held_out": {"tasks": sorted(held), "by_setup": held_out},
        "gains": gains,
        "precision": {
            "factory": precision._block(
                [r for r in counted if r.configuration is Configuration.FACTORY and r.ready is not None],
                settings,
            ),  # noqa: SLF001
            "learning_factory": precision._block(
                [
                    r
                    for r in counted
                    if r.configuration is Configuration.LEARNING_FACTORY and r.ready is not None
                ],
                settings,
            ),  # noqa: SLF001
        },
        "tasks": rows,
        "curve": curve,
        "lessons": [
            {
                "lesson_id": x.lesson_id,
                "trigger_task_id": x.trigger_task_id,
                "status": x.status.value,
                "title": x.title,
                "kit_version_after": x.kit_version_after,
                "credits": x.credits,
            }
            for x in real
        ],  # fmt: skip
        "lesson_credits": round(sum(x.credits for x in all_lessons), 2),
        "excluded_runs": sorted(
            (
                {"run_id": r.run_id, "task_id": r.task_id, "reason": r.exclusion_reason}
                for r in all_runs
                if r.excluded
            ),
            key=lambda e: e["run_id"],
        ),
    }
