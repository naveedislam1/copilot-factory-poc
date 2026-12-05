"""The total spending cap for the whole experiment, in AI credits.

Spent = credits used by every run ever made (all stages, failed runs included: they cost money too).
Reserved = a small estimate for each run that is queued or running and has no usage yet.
A run is refused at the queue when the cap would be passed, and a queued run is stopped before it starts
if the cap has been reached in the meantime. A cap of 0 turns the check off.
"""

from typing import Any

from factory_poc.config import Settings
from factory_poc.services import control, lessons, run_store


class BudgetExceeded(ValueError):
    """Raised instead of queueing or starting a run. A ValueError, so the API answers 422 with the reason."""


def snapshot(settings: Settings) -> dict[str, Any]:
    runs = run_store.list_runs(settings)
    spent = sum(r.usage.ai_credits for r in runs if r.usage) + sum(
        x.credits for x in lessons.list_all_tracks(settings)
    )
    waiting = sum(1 for r in runs if r.status in control.ACTIVE and not r.usage)
    reserved = waiting * settings.budget_estimate_per_run
    total = float(settings.budget_credits_total)
    rate = settings.usd_per_credit
    return {
        "enabled": total > 0,
        "total": total,
        "spent": round(spent, 2),
        "reserved": round(reserved, 2),
        "remaining": round(total - spent - reserved, 2) if total > 0 else None,
        "pct": min(100, round(100 * (spent + reserved) / total)) if total > 0 else 0,
        "usd_total": round(total * rate, 2),
        "usd_spent": round(spent * rate, 2),
        "runs_with_cost": sum(1 for r in runs if r.usage),
        "waiting": waiting,
        "estimate_per_run": settings.budget_estimate_per_run,
    }


def check_can_queue(settings: Settings, new_runs: int = 1) -> None:
    """Refuse a run when spent + reserved + the estimate for the new runs would pass the cap."""
    b = snapshot(settings)
    if not b["enabled"]:
        return
    need = new_runs * settings.budget_estimate_per_run
    if b["spent"] + b["reserved"] + need > b["total"]:
        raise BudgetExceeded(
            f"budget cap reached: {b['spent']} credits spent and {b['reserved']} reserved "
            f"of {b['total']:.0f}; this needs about {need:.0f} more. "
            "Raise POC_BUDGET_CREDITS_TOTAL to continue."
        )


def check_can_start(settings: Settings) -> None:
    """Called when a queued run is about to start: stop it if the credits already spent reached the cap."""
    b = snapshot(settings)
    if b["enabled"] and b["spent"] >= b["total"]:
        raise BudgetExceeded(
            f"budget cap reached: {b['spent']} of {b['total']:.0f} credits spent; run not started"
        )
