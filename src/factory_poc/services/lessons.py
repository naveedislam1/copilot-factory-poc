# ruff: noqa: E501
"""The outer loop's improver, guard and update gate (plan Step 8).

propose():  collect the handoff evidence and (after scoring) the reference -> the improver writes a candidate
            record and edits a copy of the kit on its own branch -> the harness checks the record, the size and
            the folders -> the guard checks for leaks and false claims -> the lesson waits as PROPOSED, or ends
            as "no change" / "needs investigation".
approve():  main moves to the branch and a new kit version is tagged. The learning run does this by itself
            (automatic provisional update); the kit before it is kept.
reject():   the branch is deleted, the reason is kept.
revert():   an applied lesson is taken out again with a new commit and a new version; nothing is deleted.

An update is refused while any run is active, because a running container has the kit mounted.
"""

import json
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import Lesson, LessonKind, LessonStatus, Stage
from factory_poc.services import (
    control,
    evidence,
    guard,
    handoff,
    kitstore,
    outcome,
    reference,
    relevance,
    run_store,
    validation,
)

MAX_FILES = 2  # INDEX.md does not count
MAX_ADDED_LINES = 40
IMPROVER_CREDITS = 60
IMPROVER_SECS = 900
SKILL = Path(__file__).resolve().parents[1] / "improver" / "skill.md"
# Put in front of the improver's prompt when it learns from a whole group of similar bugs at once.
GROUP_NOTE = (
    "This time you are learning from a whole group. Every run below comes from one group of similar bug "
    "reports, and every task in the group has been tested. Look for the weakness the runs have in common, "
    "and make one change that would help on other bugs of this kind. "
    "Do not fix the mistake of a single run.\n\n"
)
# A lesson must not claim to know hidden tests, the benchmark or the real fix. Checked on the whole record.
CLAIMS = re.compile(
    r"hidden test|benchmark|swe-?bench|upstream|real fix|actual fix|reference (?:patch|diff|fix|solution)"
    r"|(?:original|official|accepted|merged) (?:fix|patch|pr|pull request)|pull request|\bPR\b",
    re.IGNORECASE,
)
CANDIDATE_PARTS = ("observed", "hypothesis", "exact_change", "expected_behavior")
NOT_STATED = "(not stated by the improver)"
# Needed when the improver wrote a candidate record: when the lesson applies, what to check, and where it belongs.
STRUCTURE_PARTS = ("generality", "trigger", "required_checks")
GENERALITY = ("general", "repo")
KIND_OF_FOLDER = {
    "companion": LessonKind.COMPANION,
    "knowledge": LessonKind.KNOWLEDGE,
    "checks": LessonKind.CHECK,
}


def lessons_dir(settings: Settings) -> Path:
    d = settings.lessons_dir
    d.mkdir(parents=True, exist_ok=True)
    return d


def id_prefix(settings: Settings) -> str:
    """Lesson ids: L001... in the main run, C001... in the clustered run (so they never clash)."""
    return "L" if settings.track == "main" else "C"


def track_of(lesson_id: str) -> str:
    return "clusters" if lesson_id.startswith("C") else "main"


def save(settings: Settings, lesson: Lesson) -> None:
    (lessons_dir(settings) / f"{lesson.lesson_id}.json").write_text(lesson.model_dump_json(indent=2))


def load(settings: Settings, lesson_id: str) -> Lesson:
    p = lessons_dir(settings) / f"{lesson_id}.json"
    if not p.is_file():
        raise KeyError(lesson_id)
    return Lesson.model_validate_json(p.read_text())


def list_lessons(settings: Settings) -> list[Lesson]:
    pattern = f"{id_prefix(settings)}*.json"
    return [Lesson.model_validate_json(p.read_text()) for p in sorted(lessons_dir(settings).glob(pattern))]


def list_all_tracks(settings: Settings) -> list[Lesson]:
    """Lessons of both runs (for the spending total, which counts every credit used)."""
    return list_lessons(settings.for_track("main")) + list_lessons(settings.for_track("clusters"))


def next_id(settings: Settings) -> str:
    prefix = id_prefix(settings)
    return f"{prefix}{len(list(lessons_dir(settings).glob(f'{prefix}*.json'))) + 1:03d}"


def evidence_text(
    items: list[dict[str, Any]],
    handoffs: dict[str, dict[str, Any]] | None = None,
    reference_block: tuple[str, str] | None = None,
) -> str:
    """The evidence as the improver reads it. Runs are labelled Run 1, 2, ...: task ids are left out.

    `handoffs` (by run id) adds the task status, why the session ended and the evaluation flags.
    `reference_block` is (run_id, text): the reference of that one scored task, added at the end.
    """
    parts = []
    for i, item in enumerate(items, start=1):
        ev = item["evidence"]
        gates = "\n".join(
            f"  - {k}: {v['status']}" + (f" ({v['detail'].strip()[:200]})" if v.get("detail") else "")
            for k, v in ev.get("gates", {}).items()
        )
        review = ev.get("review") or {}
        rounds = ev.get("repair_rounds") or 0
        if item.get("resolved"):
            title = f"passed, but only after {rounds} repair round(s)"
            earlier = "\n".join(
                f"  - round {h['round']}: failed {', '.join(h['failed']) or 'nothing'}"
                for h in ev.get("history", [])
            )
            title += f"\nChecks that failed on the way:\n{earlier}"
        else:
            title = "the fix was wrong"
        parts.append(
            f"## Run {i}: {title}\n"
            f"Bug report the agent was given:\n{str(ev.get('problem_statement', ''))[:1500]}\n\n"
            f"Factory verdict: {ev['verdict']['reason']} (ready={ev['verdict']['ready']})\n"
            f"Checks:\n{gates}\n"
            f"Agent's root cause: {ev.get('root_cause', '')[:600]}\n"
            f"Reviewer: approved={review.get('approved')} {'; '.join(review.get('reasons', []))[:600]}\n"
            f"Files changed: {', '.join((ev.get('patch_summary') or {}).get('files', []))}\n"
            f"Kit files the agent opened: {', '.join(ev.get('kit_items_loaded', [])) or 'none'}\n"
            f"Test output tail:\n{str(ev.get('test_output_tail', ''))[-1200:]}\n"
            + _handoff_lines((handoffs or {}).get(item["run_id"]))
        )
    text = "# Runs to learn from\n\n" + "\n".join(parts)
    if reference_block:
        label = next((i for i, it in enumerate(items, start=1) if it["run_id"] == reference_block[0]), None)
        if label:
            text += f"\n# Reference for Run {label} (collected after it was scored)\n\n{reference_block[1]}\n"
    return text


def _handoff_lines(h: dict[str, Any] | None) -> str:
    """The handoff facts that are not already in the run text. No task id, no test names."""
    if not h:
        return ""
    fb, work = h.get("feedback", {}), h.get("work", {})
    status = outcome.TASK_STATUS_LABELS.get(fb.get("task_status") or "", fb.get("task_status") or "unknown")
    lines = [f"Task status: {status}", f"Why the session ended: {work.get('stop_reason') or 'unknown'}"]
    if fb.get("evaluation_flags"):
        lines.append("Evaluation flags: " + "; ".join(fb["evaluation_flags"]))
    return "\n".join(lines) + "\n"


def _run_improver(settings: Settings, out: Path, work: Path, token: str, model: str) -> float:
    """One Copilot call in an empty container with the evidence (read-only) and a kit copy (writable)."""
    script = (
        f'cd /kit-work && timeout {IMPROVER_SECS} copilot -p "$(cat /out/prompt.txt)" --model {model} '
        "--allow-all-tools --no-ask-user --no-auto-update --disable-builtin-mcps "
        "--add-dir /evidence --add-dir /kit-work --add-dir /out "
        f"--usage-output-file /out/usage.json --max-ai-credits {IMPROVER_CREDITS} -s "
        "> /out/answer.txt 2> /out/stderr.txt; chmod -R a+rwX /kit-work /out"
    )
    cmd = [
        "docker", "run", "--rm", "--platform", settings.docker_platform, "-e", "COPILOT_GITHUB_TOKEN",
        "-v", f"{(out / 'evidence').resolve()}:/evidence:ro", "-v", f"{work.resolve()}:/kit-work",
        "-v", f"{out.resolve()}:/out", validation.PROBE_IMAGE, "bash", "-lc", script,
    ]  # fmt: skip
    subprocess.run(cmd, check=False, capture_output=True, env={**os.environ, "COPILOT_GITHUB_TOKEN": token})
    usage = out / "usage.json"
    try:
        return (
            round(json.loads(usage.read_text()).get("totalNanoAiu", 0) / 1e9, 2) if usage.is_file() else 0.0
        )
    except json.JSONDecodeError:
        return 0.0


def _reject_now(settings: Settings, lesson: Lesson, reason: str, work: Path) -> Lesson:
    kitstore.discard(settings, f"lesson/{lesson.lesson_id}", work)
    lesson.status, lesson.rejected_reason, lesson.branch, lesson.diff = (
        LessonStatus.REJECTED,
        reason,
        None,
        "",
    )
    save(settings, lesson)
    return lesson


# A rejection the improver can fix with one more try. Anything else (an empty change, a refusal) is final.
REVISABLE = (
    "incomplete candidate record",
    "generality must be",
    "lesson is in the wrong place",
    "too large",
    "the change touched files outside",
    "guard:",
    "claims check",
)
REVISION_NOTE = (
    "YOUR PREVIOUS ATTEMPT WAS REJECTED, for this reason: {reason}\n"
    "Make the change again so that it passes. Fix exactly that problem. Do not widen the change, and keep the same\n"
    "idea unless the reason says the idea itself was wrong.\n\n"
)


def propose(settings: Settings, up_to_task_id: str, token: str, **kw: Any) -> Lesson | None:
    """Make one lesson from the latest failures. A rejection that can be fixed gets one more attempt, with the
    reason given to the improver. The rejected lesson stays in the history; the second one says what it revises."""
    first = _propose_once(settings, up_to_task_id, token, **kw)
    if first is None or first.status is not LessonStatus.REJECTED:
        return first
    reason = first.rejected_reason or ""
    if not any(reason.startswith(k) or k in reason for k in REVISABLE):
        return first
    second = _propose_once(
        settings,
        up_to_task_id,
        token,
        note=REVISION_NOTE.format(reason=reason),
        revises=first.lesson_id,
        **kw,
    )
    return second or first


def _propose_once(
    settings: Settings,
    up_to_task_id: str,
    token: str,
    stages: tuple[Stage, ...] = (Stage.MAIN,),
    practice: bool = False,
    model: str | None = None,
    scope_ids: list[str] | None = None,
    cluster_id: str | None = None,
    level: str = "task",
    note: str = "",
    revises: str | None = None,
) -> Lesson | None:
    """One attempt at a lesson. None when there is nothing to learn from.

    `scope_ids` limits the evidence to those tasks in their order (the clustered run passes one group).
    """
    items = evidence.evidence_for(settings, up_to_task_id, stages, scope_ids=scope_ids)
    if not items:
        return None
    lesson_id = next_id(settings)
    base = settings.runs_dir / "_lessons" / lesson_id
    out, work = base / "out", base / "kit-work"
    (out / "evidence").mkdir(parents=True, exist_ok=True)
    handoffs = {
        i["run_id"]: h
        for i in items
        if (h := handoff.read(run_store.run_dir(settings, i["run_id"]))) is not None
    }
    ref_data = _reference_for(settings, up_to_task_id, items, level)
    ref_block = (
        next(i["run_id"] for i in items if i["task_id"] == up_to_task_id),
        reference.reference_text(ref_data),
    ) if ref_data else None  # fmt: skip
    text = evidence_text(items, handoffs, ref_block)
    (out / "evidence" / "evidence.md").write_text(text)
    (out / "evidence" / "existing_lessons.md").write_text(relevance.existing_page(settings, text))
    prompt = note + SKILL.read_text()
    if level == "group":
        prompt = GROUP_NOTE + prompt
    (out / "prompt.txt").write_text(prompt)
    branch = f"lesson/{lesson_id}"
    kitstore.start_branch(settings, branch, work)
    lesson = Lesson(
        lesson_id=lesson_id,
        source_task_ids=sorted({i["task_id"] for i in items}),
        source_run_ids=[i["run_id"] for i in items],
        kind=LessonKind.KNOWLEDGE,
        files=[],
        branch=branch,
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        trigger_task_id=up_to_task_id,
        revises=revises,
        cluster_id=cluster_id,
        level="group" if level == "group" else "task",
        practice=practice or Stage.LEARNING_DEV in stages,
    )
    if ref_data:
        lesson.reference_used = True
        lesson.pr_url = ref_data.get("pr_url")
        lesson.source_note = (
            f"Reference used: reference diff, {len(ref_data.get('comments', []))} discussion item(s), "
            f"{len(ref_data.get('withheld', []))} withheld by the leak filter. Provenance only: not in the kit."
        )
        reference.mark_used(settings, up_to_task_id)
    lesson.credits = _run_improver(settings, out, work, token, model or settings.pinned_model)
    spoken = "".join(
        (out / n).read_text(errors="replace") for n in ("answer.txt", "stderr.txt") if (out / n).is_file()
    )
    from factory_poc.services.agent_runner import account_limit_reached  # here: agent_runner imports services

    if account_limit_reached(spoken):
        raise RuntimeError("Copilot quota or budget reached while the improver ran: no lesson was written")
    summary = (
        (out / "summary.txt").read_text(errors="replace").strip() if (out / "summary.txt").is_file() else ""
    )
    lesson.title, _, lesson.summary = (
        summary.partition("\n")[0][:80],
        "\n",
        summary.partition("\n")[2].strip(),
    )
    cand = _read_candidate(out)
    for part in CANDIDATE_PARTS:
        setattr(lesson, part, str(cand.get(part, "")).strip())
    lesson.outcome_reason = str(cand.get("reason", "")).strip()
    lesson.applicability = str(cand.get("applicability", "")).strip()
    lesson.generality = str(cand.get("generality", "")).strip().lower()
    lesson.trigger = str(cand.get("trigger", "")).strip()
    lesson.regression_tests = str(cand.get("regression_tests", "")).strip()
    checks = cand.get("required_checks", [])
    lesson.required_checks = [
        str(c).strip() for c in (checks if isinstance(checks, list) else [checks]) if str(c).strip()
    ]

    files = kitstore.changed_files(work)
    lesson_files = [f for f in files if f != "INDEX.md"]
    declared = str(cand.get("outcome", "")).strip()
    if not files:
        if declared in ("no_change", "needs_investigation"):
            return _close_without_change(settings, lesson, declared, work)
        return _reject_now(settings, lesson, "the improver made no change", work)
    if cand and any(not getattr(lesson, part) for part in CANDIDATE_PARTS + STRUCTURE_PARTS):
        return _reject_now(settings, lesson, "incomplete candidate record: " + ", ".join(
            p for p in CANDIDATE_PARTS + STRUCTURE_PARTS if not getattr(lesson, p)) + " missing", work)  # fmt: skip
    if cand and lesson.generality not in GENERALITY:
        return _reject_now(settings, lesson, 'generality must be "general" or "repo"', work)
    for part in CANDIDATE_PARTS:  # no candidate.json: fall back to the summary so the record is never empty
        if not getattr(lesson, part):
            setattr(lesson, part, (lesson.summary or lesson.title) if part == "observed" else NOT_STATED)
    if any(f.split("/", 1)[0] not in kitstore.LESSON_FOLDERS for f in lesson_files):
        return _reject_now(
            settings, lesson, "the change touched files outside companion/, knowledge/ and checks/", work
        )
    misplaced = _misplaced(lesson.generality, lesson_files) if cand else []
    if misplaced:
        return _reject_now(
            settings,
            lesson,
            f"a {lesson.generality} lesson is in the wrong place: {', '.join(misplaced)} "
            "(general habits go in companion/, facts about this repository in knowledge/)",
            work,
        )
    added = kitstore.added_text(work)
    if len(lesson_files) > MAX_FILES or len(added.splitlines()) > MAX_ADDED_LINES:
        return _reject_now(
            settings, lesson, f"too large: over {MAX_FILES} files or {MAX_ADDED_LINES} added lines", work
        )
    record_text = "\n".join(
        [
            added,
            lesson.title,
            lesson.summary,
            lesson.applicability,
            lesson.trigger,
            lesson.regression_tests,
            *lesson.required_checks,
            *(getattr(lesson, p) for p in CANDIDATE_PARTS),
        ]
    )
    verdict = guard.check(settings, record_text)
    if not verdict.ok:
        return _reject_now(settings, lesson, "guard: " + "; ".join(verdict.reasons), work)
    if CLAIMS.search(record_text):
        return _reject_now(
            settings,
            lesson,
            "claims check: the record refers to hidden tests, the benchmark or the real fix",
            work,
        )

    lesson.files = lesson_files
    lesson.kind = KIND_OF_FOLDER[lesson_files[0].split("/", 1)[0]] if lesson_files else lesson.kind
    kitstore.commit(work, f"Lesson {lesson_id}: {lesson.title}")
    lesson.diff = kitstore.branch_diff(settings, branch)
    save(settings, lesson)
    return lesson


def _misplaced(generality: str, files: list[str]) -> list[str]:
    """Files in the wrong folder for the kind of lesson. knowledge/cases.md holds notes of either kind."""
    wrong = []
    for f in files:
        top = f.split("/", 1)[0]
        if f == "knowledge/cases.md" or top == "checks":
            continue
        if generality == "general" and top != "companion":
            wrong.append(f)
        if generality == "repo" and top != "knowledge":
            wrong.append(f)
    return wrong


def _reference_for(
    settings: Settings, task_id: str, items: list[dict[str, Any]], level: str
) -> dict[str, Any] | None:
    """The reference of the task that triggered this lesson: only for a scored task, never for a group."""
    if level == "group" or not settings.learn_use_reference:
        return None
    if not any(i["task_id"] == task_id for i in items):
        return None
    return reference.collect_safely(settings, task_id)


def _read_candidate(out: Path) -> dict[str, Any]:
    """The improver's candidate.json, or {} when it wrote none or it cannot be read."""
    p = out / "candidate.json"
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(errors="replace"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _close_without_change(settings: Settings, lesson: Lesson, declared: str, work: Path) -> Lesson:
    """The improver looked and decided not to change the kit. This is an outcome, not a failure."""
    kitstore.discard(settings, f"lesson/{lesson.lesson_id}", work)
    lesson.status = LessonStatus.NO_CHANGE if declared == "no_change" else LessonStatus.NEEDS_INVESTIGATION
    lesson.branch, lesson.diff = None, ""
    lesson.title = lesson.title or (
        "No kit change needed" if declared == "no_change" else "Needs further investigation"
    )
    save(settings, lesson)
    return lesson


def record_no_change(
    settings: Settings, task_id: str, reason: str, practice: bool = False, cluster_id: str | None = None
) -> Lesson:
    """Note that the loop looked at a task and had nothing usable to learn from, so the run carries on."""
    lesson = Lesson(
        lesson_id=next_id(settings), source_task_ids=[task_id], source_run_ids=[], kind=LessonKind.KNOWLEDGE,
        files=[], status=LessonStatus.NEEDS_INVESTIGATION, title="Needs further investigation",
        outcome_reason=reason, created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        trigger_task_id=task_id, cluster_id=cluster_id, practice=practice,
    )  # fmt: skip
    save(settings, lesson)
    return lesson


def approve(settings: Settings, lesson_id: str) -> Lesson:
    lesson = load(settings, lesson_id)
    if lesson.status is not LessonStatus.PROPOSED or not lesson.branch:
        raise ValueError(f"{lesson_id} is {lesson.status.value}, only a proposed lesson can be approved")
    if any(r.status in control.ACTIVE for r in run_store.list_runs(settings)):
        raise ValueError("a run is active: approve after it finishes, because running containers use the kit")
    verdict = guard.check(settings, kitstore.branch_added_text(settings, lesson.branch))
    if not verdict.ok:  # checked again at approval, in case the branch was edited by hand
        return _reject_now(
            settings, lesson, "guard at approval: " + "; ".join(verdict.reasons), _work(settings, lesson)
        )
    lesson.previous_commit_sha = kitstore.head_commit(settings)
    lesson.previous_kit_version = kitstore.version_label(settings)
    commit, version = kitstore.merge_and_tag(settings, lesson.branch)
    kitstore.discard(settings, lesson.branch, _work(settings, lesson))
    lesson.status, lesson.commit_sha, lesson.kit_version_after = LessonStatus.APPROVED, commit, version
    lesson.branch = None
    save(settings, lesson)
    return lesson


def reject(settings: Settings, lesson_id: str, reason: str) -> Lesson:
    lesson = load(settings, lesson_id)
    if lesson.status is not LessonStatus.PROPOSED:
        raise ValueError(f"{lesson_id} is {lesson.status.value}, only a proposed lesson can be rejected")
    return _reject_now(settings, lesson, reason.strip() or "rejected by a reviewer", _work(settings, lesson))


def revert(settings: Settings, lesson_id: str, reason: str = "") -> Lesson:
    """Take an applied lesson out of the kit again. A new commit and version are made; the lesson's own commit,
    the version before it and the lesson file all stay. Tasks tested later use the reverted kit."""
    lesson = load(settings, lesson_id)
    if lesson.status is not LessonStatus.APPROVED or not lesson.commit_sha:
        raise ValueError(f"{lesson_id} is {lesson.status.value}, only an applied lesson can be reversed")
    if any(r.status in control.ACTIVE for r in run_store.list_runs(settings)):
        raise ValueError("a run is active: reverse after it finishes, because running containers use the kit")
    try:
        commit, version = kitstore.revert_and_tag(settings, lesson.commit_sha)
    except kitstore.KitError as exc:
        raise ValueError(f"cannot reverse {lesson_id}: {exc}") from exc
    lesson.status = LessonStatus.REVERTED
    lesson.reverted_reason = reason.strip() or "reversed by a reviewer"
    lesson.revert_commit_sha = commit
    lesson.revert_after_task_id = _last_tested_task(settings) or lesson.trigger_task_id
    lesson.kit_version_after = f"{lesson.kit_version_after} (reversed in {version})"
    save(settings, lesson)
    return lesson


def _last_tested_task(settings: Settings) -> str | None:
    """The last task, in this track's order, that has a finished counted run: the kit change applies after it."""
    from factory_poc.services import clustering, dataset

    if settings.track == "clusters":
        order = [t for c in clustering.frozen_order(settings) for t in c.task_ids]
    else:
        order = [t.instance_id for t in dataset.ordered_tasks(settings)]
    done = {
        r.task_id for r in run_store.list_runs(settings)
        if r.status.value == "done" and not r.excluded and r.resolved is not None
    }  # fmt: skip
    tested = [t for t in order if t in done]
    return tested[-1] if tested else None


def _work(settings: Settings, lesson: Lesson) -> Path:
    return settings.runs_dir / "_lessons" / lesson.lesson_id / "kit-work"
