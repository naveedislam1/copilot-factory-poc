"""The outer loop's improver, guard and approval gate (plan Step 8).

propose():  collect evidence -> improver edits a copy of the kit on its own branch -> harness checks the size
            and the folders -> guard checks for leaks -> the lesson waits as PROPOSED.
approve():  a person approves -> main moves to the branch, a new kit version is tagged.
reject():   a person rejects -> the branch is deleted, the reason is kept.

The lesson never reaches the live kit without a person's approval, and approval is refused while any run is
active, because a running container has the kit mounted.
"""

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import Lesson, LessonKind, LessonStatus, Stage
from factory_poc.services import control, evidence, guard, kitstore, run_store, validation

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


def evidence_text(items: list[dict[str, Any]]) -> str:
    """The evidence as the improver reads it. Runs are labelled Run 1, 2, ...: task ids are left out."""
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
        )
    return "# Runs to learn from\n\n" + "\n".join(parts)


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


def propose(
    settings: Settings,
    up_to_task_id: str,
    token: str,
    stages: tuple[Stage, ...] = (Stage.MAIN,),
    practice: bool = False,
    model: str | None = None,
    scope_ids: list[str] | None = None,
    cluster_id: str | None = None,
    level: str = "task",
) -> Lesson | None:
    """Make one lesson from the latest failures up to this task. None when there is nothing to learn from.

    `scope_ids` limits the evidence to those tasks in their order (the clustered run passes one group).
    """
    items = evidence.evidence_for(settings, up_to_task_id, stages, scope_ids=scope_ids)
    if not items:
        return None
    lesson_id = next_id(settings)
    base = settings.runs_dir / "_lessons" / lesson_id
    out, work = base / "out", base / "kit-work"
    (out / "evidence").mkdir(parents=True, exist_ok=True)
    (out / "evidence" / "evidence.md").write_text(evidence_text(items))
    prompt = SKILL.read_text()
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
        cluster_id=cluster_id,
        level="group" if level == "group" else "task",
        practice=practice or Stage.LEARNING_DEV in stages,
    )
    lesson.credits = _run_improver(settings, out, work, token, model or settings.pinned_model)
    summary = (
        (out / "summary.txt").read_text(errors="replace").strip() if (out / "summary.txt").is_file() else ""
    )
    lesson.title, _, lesson.summary = (
        summary.partition("\n")[0][:80],
        "\n",
        summary.partition("\n")[2].strip(),
    )

    files = kitstore.changed_files(work)
    lesson_files = [f for f in files if f != "INDEX.md"]
    if not files:
        return _reject_now(settings, lesson, "the improver made no change", work)
    if any(f.split("/", 1)[0] not in kitstore.LESSON_FOLDERS for f in lesson_files):
        return _reject_now(
            settings, lesson, "the change touched files outside companion/, knowledge/ and checks/", work
        )
    added = kitstore.added_text(work)
    if len(lesson_files) > MAX_FILES or len(added.splitlines()) > MAX_ADDED_LINES:
        return _reject_now(
            settings, lesson, f"too large: over {MAX_FILES} files or {MAX_ADDED_LINES} added lines", work
        )
    verdict = guard.check(settings, added + "\n" + lesson.title + "\n" + lesson.summary)
    if not verdict.ok:
        return _reject_now(settings, lesson, "guard: " + "; ".join(verdict.reasons), work)

    lesson.files = lesson_files
    lesson.kind = KIND_OF_FOLDER[lesson_files[0].split("/", 1)[0]] if lesson_files else lesson.kind
    kitstore.commit(work, f"Lesson {lesson_id}: {lesson.title}")
    lesson.diff = kitstore.branch_diff(settings, branch)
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


def _work(settings: Settings, lesson: Lesson) -> Path:
    return settings.runs_dir / "_lessons" / lesson.lesson_id / "kit-work"
