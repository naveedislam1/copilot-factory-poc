# ruff: noqa: E501
"""Build the plain-language report of one run, for people who are not engineers.

Everything here is read from files the run already left behind (record, evidence.json, driver_events.json).
Nothing is computed from the answer key except the one boolean already on the record (`resolved`).
"""

import json
from pathlib import Path
from typing import Any

from factory_poc.schemas.models import Configuration, RunRecord
from factory_poc.services import factory_run, precision

TIER_TEXT = {
    "first_pass": (
        "first pass",
        "All checks passed on the first attempt and the agent kept its plan. This is the only tier called ready. "
        "It is still the AI's own work: in the 21-task run, patches in this tier were fixed only about a third of the time.",
    ),
    "after_repair": (
        "after repair",
        "The checks passed only after repair rounds, so they may have been met on paper. Treated as unverified: a human should look.",
    ),
    "off_plan": (
        "left its plan",
        "The checks passed, but the agent left the plan it wrote before coding. Treated as unverified: a human should look.",
    ),
    "held_back": ("held back", "A blocking check failed, so the patch is not called ready."),
}

CHECKS = [
    (
        "G1",
        "The bug was reproduced by a new test",
        "A test written by the agent fails on the original code and passes after the fix.",
    ),
    (
        "G2",
        "Related tests still pass",
        "The existing tests that cover the changed code all pass. Nothing else was broken.",
    ),
    (
        "G3",
        "Only the right files were touched",
        "The change touches only program code, tests and docs: no secrets, no setup files.",
    ),
    (
        "G4",
        "Code style (advisory)",
        "A style checker found no new warnings. This is recorded but never blocks a patch.",
    ),
    (
        "G5",
        "A second AI reviewed it and approved",
        "A fresh AI that did not write the fix read the change and decided if it is sound.",
    ),
    ("G6", "The root cause is written down", "The agent explained in plain words why the bug happened."),
    (
        "G7",
        "Other places that use the change were checked",
        "The harness listed every other file that defines or calls what changed, and the agent named each with a decision.",
    ),
    (
        "G8",
        "Existing tests were not rewritten to fit the fix",
        "The original versions of any existing tests the agent edited still pass on its fix, or each is explained.",
    ),
    (
        "G9",
        "Tests written from the issue alone pass",
        "A separate AI wrote tests from the issue text before the fix; they must pass, or each is rejected with a reason.",
    ),
]

PHASE_TEXT = {
    "implement": (
        "AI fixes the issue",
        "The AI agent reads the problem, writes a test that shows the bug, changes the code to fix it, "
        "and explains why the bug happened.",
        "AI",
    ),
    "review": (
        "A second AI reviews the work",
        "A fresh AI, which has not seen the first one's thinking, reads the problem and the change and says approve or reject.",
        "AI",
    ),
    "repair": (
        "AI repairs what was found",
        "If a check failed or the reviewer objected, the agent gets the list of problems and fixes them. At most two rounds.",
        "AI",
    ),
}


def _seconds(s: float | None) -> str:
    if s is None:
        return "-"
    s = int(round(s))
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def _events(run_dir: Path) -> list[dict[str, Any]]:
    p = run_dir / "driver_events.json"
    if not p.is_file():
        return []
    try:
        return json.loads(p.read_text())  # type: ignore[no-any-return]
    except json.JSONDecodeError:
        return []


def _verdict_sentence(r: RunRecord, ev: dict[str, Any] | None) -> tuple[str, str, str]:
    """(headline, tone, plain sentence)."""
    if r.status.value == "failed":
        return "The run did not finish", "bad", f"Something went wrong: {r.error or 'unknown error'}"
    if r.status.value == "cancelled":
        return "The run was stopped", "muted", "Someone stopped this run before it finished."
    if ev is None:  # baseline
        if r.resolved is None:
            return (
                "Not graded yet",
                "muted",
                "The AI produced a patch but it has not been checked against the hidden tests.",
            )
        if r.resolved:
            return (
                "The fix is correct",
                "ok",
                "The hidden tests, which the AI never sees, all pass on this patch.",
            )
        return (
            "The fix is not correct",
            "bad",
            "The hidden tests, which the AI never sees, still fail on this patch.",
        )
    ready = bool(ev["verdict"]["ready"])
    if r.resolved is None:
        word = "ready" if ready else "not ready"
        return (
            f"The factory says: {word}",
            "ok" if ready else "warn",
            "The hidden tests have not graded this patch yet.",
        )
    if ready and r.resolved:
        return "Ready, and correct", "ok", "The factory said the patch was ready, and the hidden tests agree."
    if ready and not r.resolved:
        return (
            "Said ready, but wrong",
            "bad",
            "The factory approved the patch, but the hidden tests fail. This is the dangerous case.",
        )
    if not ready and r.resolved:
        return (
            "Not ready, but it was correct",
            "warn",
            "The factory held the patch back, but it would have passed. A missed success.",
        )
    return (
        "Not ready, and not correct",
        "warn",
        "The factory did not approve the patch, and the hidden tests agree it is not right.",
    )


def _call_steps(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for e in events:
        phase = e["phase"]
        if phase == "gates":
            failed = e.get("failed", [])
            steps.append(
                {
                    "kind": "measure",
                    "title": "Checks are measured" + (f" (round {e['round']})" if e.get("round") else ""),
                    "who": "Script",
                    "what": "The script, not the AI, runs the six checks below on what the agent left behind.",
                    "secs": None,
                    "credits": None,
                    "result": "All checks passed" if not failed else "Failed: " + ", ".join(failed),
                    "tone": "ok" if not failed else "bad",
                }
            )
            continue
        base = phase.split("-")[0]
        title, what, who = PHASE_TEXT.get(base, (phase, "", "AI"))
        n = phase.split("-")[1] if "-" in phase else ""
        if base == "repair" and n:
            title = f"{title} (round {n})"
        if "skipped" in e:
            steps.append(
                {
                    "kind": base,
                    "title": title,
                    "who": who,
                    "what": what,
                    "secs": None,
                    "credits": None,
                    "result": f"Skipped: out of {e['skipped']}",
                    "tone": "warn",
                }
            )
            continue
        if "restored" in e:
            continue
        steps.append({"kind": base, "title": title, "who": who, "what": what, "secs": e.get("secs"),
                      "credits": e.get("credits"), "result": "Done" if e.get("rc") == 0 else f"Ended with code {e.get('rc')}",
                      "tone": "ok" if e.get("rc") == 0 else "warn"})  # fmt: skip
    return steps


def build(record: RunRecord, run_dir: Path) -> dict[str, Any]:
    ev = factory_run.read_evidence(run_dir)
    factory = record.configuration != Configuration.BASELINE and ev is not None
    headline, tone, sentence = _verdict_sentence(record, ev if factory else None)

    steps: list[dict[str, Any]] = [
        {"kind": "prepare", "title": "The issue is handed over", "who": "Script",
         "what": "A clean copy of the project at the moment the bug was reported is started in an isolated container.",
         "secs": None, "credits": None, "result": "Started", "tone": "ok"}
    ]  # fmt: skip
    if factory:
        steps += _call_steps(_events(run_dir))
        steps.append(
            {"kind": "verdict", "title": "The factory gives its verdict", "who": "Script",
             "what": "If the key checks all hold, the patch is called ready. Otherwise it is held back with the reason.",
             "secs": None, "credits": None,
             "result": ("Ready" if ev["verdict"]["ready"] else "Not ready") + ": " + ev["verdict"]["reason"][:160],
             "tone": "ok" if ev["verdict"]["ready"] else "warn"}
        )  # fmt: skip
    else:
        u = record.usage
        steps.append({"kind": "implement", "title": "AI fixes the issue", "who": "AI", "what": PHASE_TEXT["implement"][1],
                      "secs": (record.minutes or 0) * 60 if record.minutes is not None else None,
                      "credits": u.ai_credits if u else None, "result": "Done", "tone": "ok"})  # fmt: skip
    grading = "Not graded"
    gtone = "muted"
    if record.resolved is True:
        grading, gtone = "Hidden tests pass", "ok"
    elif record.resolved is False:
        grading, gtone = "Hidden tests fail", "bad"
    steps.append(
        {"kind": "grade", "title": "The grader checks the patch", "who": "Hidden tests",
         "what": "A separate grader, which the AI never talks to, runs tests the AI has never seen. This is the only real score.",
         "secs": None, "credits": None, "result": grading, "tone": gtone}
    )  # fmt: skip

    maxsecs = max([s["secs"] or 0 for s in steps] + [1])
    for s in steps:
        s["secs_text"] = _seconds(s["secs"]) if s["secs"] is not None else ""
        s["pct"] = int(100 * (s["secs"] or 0) / maxsecs)

    checks = []
    if factory:
        for key, title, plain in CHECKS:
            g = ev["gates"].get(key)
            if not g:
                continue
            st = g["status"]
            checks.append({"key": key, "title": title, "plain": plain, "status": st,
                           "tone": "ok" if st in ("pass", "na") else "bad", "detail": "" if key in ("G5", "G6") else (g.get("detail") or "")[:300]})  # fmt: skip

    return {
        "headline": headline, "tone": tone, "sentence": sentence, "factory": factory, "steps": steps, "checks": checks,
        "root_cause": (ev or {}).get("root_cause", ""), "review": (ev or {}).get("review") or {},
        "patch": (ev or {}).get("patch_summary") or {},
        "repair_rounds": (ev or {}).get("repair_rounds"),
        "cost": (ev or {}).get("cost") or ({"credits": record.usage.ai_credits, "minutes": record.minutes, "calls": 1}
                                            if record.usage else {}),
        "problem": ((ev or {}).get("problem_statement") or "")[:900],
        "ready_basis": ((ev or {}).get("verdict") or {}).get("ready_basis"),
        "tier_label": TIER_TEXT[precision.tier_of(ev)][0],
        "tier_note": TIER_TEXT[precision.tier_of(ev)][1],
    }  # fmt: skip
