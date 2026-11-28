# ruff: noqa: E501
"""Step 9: the learning-factory orchestrator.

Works through the frozen clusters in order, one task at a time:

  test the task with the current kit -> if the fix was wrong, the improver proposes one lesson ->
  stop and wait for a person to approve or reject it -> carry on with the next task and the (new) kit.

Strictly sequential and resumable. All state is read from the run and lesson files, so the command can be
stopped and started again at any time; it never repeats a finished step. It stops, and says why, when it needs
a person (an approval, or a task that failed twice) or when the spending cap is reached.

A task that was already tested by a factory run on the same kit version is reused, not run again.
Practice mode (clusters still a draft) uses stage learning_dev and marks its lessons practice.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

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
from factory_poc.services import clustering, control, kitstore, lessons, pipeline, run_store

MAX_FAILED_ATTEMPTS = 2  # a task whose runs fail (not "wrong", but broken) this often needs a person


@dataclass
class Action:
    kind: str  # run | propose | wait_run | wait_approval | blocked | finished
    task_id: str | None = None
    cluster_id: str | None = None
    lesson_id: str | None = None
    note: str = ""


def stage_for(practice: bool) -> Stage:
    return Stage.LEARNING_DEV if practice else Stage.MAIN


def _doc(settings: Settings, practice: bool) -> dict[str, Any]:
    doc = clustering.read_frozen(settings)
    if doc is None and practice:
        doc = clustering.read_draft(settings)
    if doc is None:
        raise ValueError("clusters are not frozen yet")
    if doc.get("intact") is False:
        raise ValueError("the frozen clusters file was changed after it was frozen")
    return doc


def kit_has_learned(settings: Settings) -> bool:
    return any(x.status is LessonStatus.APPROVED for x in lessons.list_lessons(settings))


def next_action(settings: Settings, practice: bool = False) -> Action:
    """What to do next, worked out only from what is on disk."""
    doc = _doc(settings, practice)
    stage = stage_for(practice)
    runs = run_store.list_runs(settings)
    all_lessons = lessons.list_lessons(settings)
    if any(r.status in control.ACTIVE for r in runs):
        return Action("wait_run", note="a run is still active")
    pending = next((x for x in all_lessons if x.status is LessonStatus.PROPOSED), None)
    if pending:
        return Action("wait_approval", lesson_id=pending.lesson_id, cluster_id=pending.cluster_id,
                      note=f"lesson {pending.lesson_id} needs approval or rejection on the Lessons page")  # fmt: skip
    learned_from = {x.trigger_task_id for x in all_lessons if x.practice == practice}
    kits = expected_kits(settings, doc, practice)
    for c in sorted(doc["clusters"], key=lambda c: c["order"]):
        for tid in c["task_ids"]:
            # a task is done once it was tested and (if it failed) a lesson was tried for it
            done = _tested(runs, tid, stage, kits[tid])
            if done is None:
                broken = [r for r in runs if r.task_id == tid and r.stage is stage
                          and r.configuration is not Configuration.BASELINE and r.status is RunStatus.FAILED
                          and not r.excluded]  # fmt: skip
                if len(broken) >= MAX_FAILED_ATTEMPTS:
                    return Action("blocked", tid, c["cluster_id"],
                                  note=f"{tid} failed to run {len(broken)} times: look at the runs, exclude them if the setup was at fault")  # fmt: skip
                return Action("run", tid, c["cluster_id"])
            if done.resolved is False and tid not in learned_from:
                return Action("propose", tid, c["cluster_id"])
    return Action("finished", note="every task in every cluster has been tested")


def _v0_commit(settings: Settings) -> str:
    try:
        return kitstore.git(kitstore.kit_dir(settings), "rev-parse", "v0^{commit}").strip()
    except kitstore.KitError:
        return kitstore.git(kitstore.kit_dir(settings), "rev-list", "--max-parents=0", "HEAD").split()[0]


def expected_kits(settings: Settings, doc: dict[str, Any], practice: bool) -> dict[str, str]:
    """The kit commit each task should be tested on: v0, or the kit after the last lesson approved from an
    earlier task. A finished run on any other kit is not that task's test (the kit changed since)."""
    order = [t for c in sorted(doc["clusters"], key=lambda c: c["order"]) for t in c["task_ids"]]
    approved = [
        x for x in lessons.list_lessons(settings)
        if x.status is LessonStatus.APPROVED and x.practice == practice and x.trigger_task_id in order
    ]  # fmt: skip
    approved.sort(key=lambda x: order.index(x.trigger_task_id or ""))
    base = _v0_commit(settings)
    out = {}
    for idx, tid in enumerate(order):
        before = [x for x in approved if order.index(x.trigger_task_id or "") < idx and x.commit_sha]
        out[tid] = before[-1].commit_sha if before else base  # type: ignore[assignment]
    return out


def _tested(runs: list[RunRecord], task_id: str, stage: Stage, kit: str) -> RunRecord | None:
    """A finished, counted factory run of this task on the kit it should be tested on."""
    for r in sorted(runs, key=lambda r: r.run_id):
        if (
            r.task_id == task_id
            and r.stage is stage
            and r.configuration is not Configuration.BASELINE
            and r.status is RunStatus.DONE
            and not r.excluded
            and r.resolved is not None
            and r.kit_version == kit
        ):
            return r
    return None


def _start_run(settings: Settings, task_id: str, practice: bool) -> RunRecord:
    learning = kit_has_learned(settings)
    req = RunRequest(
        task_id=task_id,
        configuration=Configuration.LEARNING_FACTORY if learning else Configuration.FACTORY,
        stage=stage_for(practice),
        repetition=pipeline.next_repetition(settings, task_id),
        kit_version=kitstore.head_commit(settings),
    )
    return pipeline.create_run(settings, req, learning=True)


def _wait_for(settings: Settings, run_id: str, poll: float) -> RunRecord:
    while True:
        r = run_store.load(settings, run_id)
        if r.status not in control.ACTIVE:
            return r
        time.sleep(poll)


def advance(
    settings: Settings,
    token: str,
    practice: bool = False,
    poll: float = 5.0,
    start_run: Callable[[Settings, str, bool], RunRecord] = _start_run,
    propose: Callable[..., Lesson | None] = lessons.propose,
) -> Action:
    """Do exactly one step and return the action taken (or the reason for stopping)."""
    act = next_action(settings, practice)
    if act.kind == "run" and act.task_id:
        rec = start_run(settings, act.task_id, practice)
        final = _wait_for(settings, rec.run_id, poll)
        act.note = f"{final.run_id}: {final.status.value}, resolved={final.resolved}"
    elif act.kind == "propose" and act.task_id and act.cluster_id:
        lesson = propose(settings, act.cluster_id, act.task_id, token,
                         stages=(stage_for(practice),), allow_draft=practice)  # fmt: skip
        if lesson is None:
            # nothing to learn from (for example the failure is not usable evidence): record the attempt
            act.note = "no lesson: no usable failed runs"
        else:
            act.lesson_id = lesson.lesson_id
            act.note = f"{lesson.lesson_id} {lesson.status.value}: {lesson.title or lesson.rejected_reason}"
    return act


def drive(settings: Settings, token: str, practice: bool = False, poll: float = 5.0,
          log: Callable[[str], None] = print, **kw: Any) -> Action:  # fmt: skip
    """Keep advancing until a person is needed, something is blocked, or everything is done."""
    while True:
        act = advance(settings, token, practice, poll, **kw)
        log(f"{act.kind} {act.task_id or ''} {act.note}".strip())
        if act.kind in ("wait_run", "wait_approval", "blocked", "finished"):
            return act
        if act.kind == "propose" and act.lesson_id is None:
            # avoid asking again for the same task: a marker lesson is not saved, so stop and tell the person
            return Action("blocked", act.task_id, act.cluster_id, note=act.note)


def status(settings: Settings, practice: bool = False) -> dict[str, Any]:
    """For the UI: the next action and a per-task table of what has happened."""
    doc = _doc(settings, practice)
    stage = stage_for(practice)
    runs = run_store.list_runs(settings)
    kits = expected_kits(settings, doc, practice)
    all_lessons = lessons.list_lessons(settings)
    rows = []
    for c in sorted(doc["clusters"], key=lambda c: c["order"]):
        for tid in c["task_ids"]:
            r = _tested(runs, tid, stage, kits[tid])
            les = [x.lesson_id for x in all_lessons if x.trigger_task_id == tid and x.practice == practice]
            rows.append({"cluster": c["name"], "task_id": tid,
                         "result": None if r is None else ("correct" if r.resolved else "wrong"),
                         "kit": r.kit_version[:8] if r and r.kit_version else None, "lessons": les})  # fmt: skip
    a = next_action(settings, practice)
    return {"next": a.__dict__, "tasks": rows, "practice": practice}


def continue_after_decision(settings: Settings, lesson: Lesson) -> str | None:
    """After a person approves or rejects a lesson, start the learning job again so it carries on by itself.

    Only for lessons the orchestrator asked for, only while there is more to do, and never twice at once.
    Returns the job id, or None when nothing was started.
    """
    from factory_poc.services import jobs

    if not settings.learn_auto_continue or lesson.trigger_task_id is None:
        return None
    try:
        if next_action(settings, lesson.practice).kind not in ("run", "propose"):
            return None
        kind = "learn-practice" if lesson.practice else "learn"
        if any(j.kind.startswith("learn") and jobs.is_running(j) for j in jobs.list_jobs(settings)):
            return None
        return jobs.start(settings, kind).job_id
    except ValueError:
        return None
