"""Precision and coverage of the factory's "ready" verdict, from graded factory runs.

Precision: of the patches the factory called ready, how many were correct (hidden tests passed).
Coverage: of the correct patches, how many did the factory call ready.
Only the boolean `resolved` from grading is used. Excluded, unfinished and ungraded runs are left out.
"""

import re
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, RunRecord, RunStatus, Stage
from factory_poc.services import factory_run, run_store

TIERS = ("first_pass", "after_repair", "off_plan", "held_back")
_LEFT_PLAN = re.compile(r"^\s*plan changed\s*:", re.IGNORECASE | re.MULTILINE)


def tier_of(ev: dict[str, Any] | None) -> str:
    """How far a verdict can be trusted (see driver.verdict_tier). Older runs have no tier: it is worked out
    the same way from their evidence, so every run can be read under the current definition."""
    verdict = (ev or {}).get("verdict") or {}
    if verdict.get("tier") in TIERS:
        return str(verdict["tier"])
    if not verdict.get("ready"):
        return "held_back"
    if _LEFT_PLAN.search((ev or {}).get("root_cause") or ""):
        return "off_plan"
    return "after_repair" if ((ev or {}).get("repair_rounds") or 0) > 0 else "first_pass"


def _ratio(n: int, d: int) -> dict[str, Any]:
    return {"n": n, "of": d, "pct": round(100 * n / d) if d else None}


def _block(runs: list[RunRecord], settings: Settings) -> dict[str, Any]:
    both = ready_wrong = held_right = held_wrong = 0
    proven = [0, 0]  # [correct, ready] for runs whose G1 was proven by a test
    reasoned = [0, 0]
    tiers = {t: [0, 0] for t in TIERS}  # [fixed, runs] under the current definition of each tier
    for r in runs:
        ev = factory_run.read_evidence(run_store.run_dir(settings, r.run_id))
        tiers[tier_of(ev)][1] += 1
        tiers[tier_of(ev)][0] += 1 if r.resolved else 0
        if r.ready:
            basis = (ev or {}).get("verdict", {})
            bucket = reasoned if basis.get("ready_basis") == "reasoned" else proven
            bucket[1] += 1
            bucket[0] += 1 if r.resolved else 0
            both += 1 if r.resolved else 0
            ready_wrong += 0 if r.resolved else 1
        elif r.resolved:
            held_right += 1
        else:
            held_wrong += 1
    ready = both + ready_wrong
    correct = both + held_right
    return {
        "runs": len(runs),
        "ready_correct": both,
        "ready_wrong": ready_wrong,
        "held_correct": held_right,
        "held_wrong": held_wrong,
        "precision": _ratio(both, ready),
        "coverage": _ratio(both, correct),
        "resolve_rate": _ratio(correct, len(runs)),
        "precision_proven": _ratio(*proven),
        "precision_reasoned": _ratio(*reasoned),
        "tiers": {t: _ratio(*v) for t, v in tiers.items()},
    }


def compute(settings: Settings) -> dict[str, Any]:
    runs = [
        r
        for r in run_store.list_runs(settings)
        if r.configuration is Configuration.FACTORY
        and r.status is RunStatus.DONE
        and r.resolved is not None
        and r.ready is not None
        and not r.excluded
    ]
    return {
        "counted": _block([r for r in runs if r.stage is Stage.MAIN], settings),
        "practice": _block([r for r in runs if r.stage is Stage.LEARNING_DEV], settings),
    }
