# ruff: noqa: E501
"""Step 9: the learning-factory orchestrator.

Works through all the tasks, oldest first, one task at a time:

  test the task with the current kit -> if the fix was wrong, or passed only after a repair, the improver proposes one lesson ->
  stop and wait for a person to approve or reject it -> carry on with the next task and the (new) kit.

Strictly sequential and resumable. All state is read from the run and lesson files, so the command can be
stopped and started again at any time; it never repeats a finished step. It stops, and says why, when it needs
a person (an approval, or a task that failed twice) or when the spending cap is reached.

A task that was already tested by a factory run on the same kit version is reused, not run again.
Practice mode uses stage learning_dev and marks its lessons practice; nothing it does counts toward a result.

Two tracks use this same code. "main" goes through all tasks, oldest to latest. "clusters" (a separate run,
`poc learn-clusters`) goes through the frozen groups one by one, shows the improver only the failures of the
same group, and keeps its own kit copy, lessons and stage, so it never touches the main run.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import (
    Cluster,
    Configuration,
    Lesson,
    LessonStatus,
    RunRecord,
    RunRequest,
    RunStatus,
    Stage,
)
from factory_poc.services import (
    clustering,
    control,
    dataset,
    evidence,
    kitstore,
    lessons,
    pipeline,
    run_store,
)

MAX_FAILED_ATTEMPTS = 2  # a task whose runs fail (not "wrong", but broken) this often needs a person
MIN_GROUP_EVIDENCE = 2  # a group lesson needs at least this many failed or repaired runs to find a pattern


@dataclass
class Action:
    kind: str  # run | propose | propose_group | wait_run | wait_approval | blocked | finished
    task_id: str | None = None
    lesson_id: str | None = None
    note: str = ""
    cluster_id: str | None = None  # the clustered run only


def stage_for(practice: bool, track: str = "main") -> Stage:
    if track == "clusters":
        return Stage.CLUSTERED
    return Stage.LEARNING_DEV if practice else Stage.MAIN


def _stage(settings: Settings, practice: bool) -> Stage:
    return stage_for(practice, settings.track)


def _check_track(settings: Settings, practice: bool) -> None:
    if settings.track == "clusters" and practice:
        raise ValueError("the clustered run has no practice mode")


def task_order(settings: Settings) -> list[str]:
    """Every task this track runs. Main: oldest first. Clustered: group by group (each group oldest first)."""
    if settings.track == "clusters":
        order = [t for c in clustering.frozen_order(settings) for t in c.task_ids]
    else:
        order = [t.instance_id for t in dataset.ordered_tasks(settings)]
    if not order:
        raise ValueError("no tasks are loaded")
    return order


def cluster_of(settings: Settings, task_id: str) -> Cluster | None:
    """The frozen group a task is in (clustered run only)."""
    if settings.track != "clusters":
        return None
    return next((c for c in clustering.frozen_order(settings) if task_id in c.task_ids), None)


def kit_has_learned(settings: Settings) -> bool:
    return any(x.status is LessonStatus.APPROVED for x in lessons.list_lessons(settings))


def next_action(settings: Settings, practice: bool = False) -> Action:
    """What to do next, worked out only from what is on disk."""
    _check_track(settings, practice)
    order = task_order(settings)
    stage = _stage(settings, practice)
    runs = run_store.list_runs(settings)
    all_lessons = lessons.list_lessons(settings)
    if any(r.status in control.ACTIVE for r in runs):
        return Action("wait_run", note="a run is still active")
    pending = next((x for x in all_lessons if x.status is LessonStatus.PROPOSED), None)
    if pending:
        return Action("wait_approval", lesson_id=pending.lesson_id,
                      note=f"lesson {pending.lesson_id} needs approval or rejection on the Lessons page")  # fmt: skip
    # task lessons only: a group lesson is triggered by the group's last task but does not replace its own lesson
    learned_from = {x.trigger_task_id for x in all_lessons if x.practice == practice and x.level == "task"}
    group_done = {x.cluster_id for x in all_lessons if x.level == "group"}
    kits = expected_kits(settings, order, practice)
    for tid in order:
        # a task is done once it was tested and (if it failed) a lesson was tried for it
        done = _tested(runs, tid, stage, kits[tid])
        if done is None:
            broken = [r for r in runs if r.task_id == tid and r.stage is stage
                      and r.configuration is not Configuration.BASELINE and r.status is RunStatus.FAILED
                      and not r.excluded]  # fmt: skip
            if len(broken) >= MAX_FAILED_ATTEMPTS:
                return Action("blocked", tid,
                              note=f"{tid} failed to run {len(broken)} times: see the environment-repair list, repair the setup and exclude the broken runs")  # fmt: skip
            return Action("run", tid, cluster_id=_cluster_id(settings, tid))
        if tid not in learned_from and (done.resolved is False or _corrected(settings, done)):
            return Action("propose", tid, cluster_id=_cluster_id(settings, tid))
        group_step = _group_step(settings, tid, stage, group_done)
        if group_step:
            return group_step
    return Action("finished", note="every task has been tested")


def _group_step(settings: Settings, task_id: str, stage: Stage, group_done: set[str | None]) -> Action | None:
    """After the last task of a group (clustered run only): one lesson from the whole group, if it has a pattern.

    Asked once per group (a rejected lesson counts), and only when at least MIN_GROUP_EVIDENCE runs of the
    group failed or needed a repair: with fewer there is nothing the task lessons did not already see.
    """
    group = cluster_of(settings, task_id)
    if group is None or task_id != group.task_ids[-1] or group.cluster_id in group_done:
        return None
    seen = evidence.evidence_for(settings, task_id, (stage,), scope_ids=group.task_ids)
    if len(seen) < MIN_GROUP_EVIDENCE:
        return None
    return Action("propose_group", task_id, cluster_id=group.cluster_id,
                  note=f"group '{group.name}' is done: one lesson from all of it")  # fmt: skip


def _cluster_id(settings: Settings, task_id: str) -> str | None:
    c = cluster_of(settings, task_id)
    return c.cluster_id if c else None


def _corrected(settings: Settings, run: RunRecord) -> bool:
    """A pass that needed a repair round: the improver looks for a check that would have caught it sooner."""
    return evidence.was_corrected(run, evidence._read_evidence(settings, run.run_id))


def _v0_commit(settings: Settings) -> str:
    """The commit of kit v0. Read from the main kit: the clustered run's copy starts from the same commit."""
    kit = settings.for_track("main").kit_dir
    try:
        return kitstore.git(kit, "rev-parse", "v0^{commit}").strip()
    except kitstore.KitError:
        return kitstore.git(kit, "rev-list", "--max-parents=0", "HEAD").split()[0]


def expected_kits(settings: Settings, order: list[str], practice: bool) -> dict[str, str]:
    """The kit commit each task should be tested on: v0, or the kit after the last lesson approved from an
    earlier task. A finished run on any other kit is not that task's test (the kit changed since)."""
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
        stage=_stage(settings, practice),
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
    elif act.kind in ("propose", "propose_group") and act.task_id:
        extra: dict[str, Any] = {}
        if settings.track == "clusters":
            # the improver sees only the failures of this task's own group
            group = cluster_of(settings, act.task_id)
            extra = {"scope_ids": group.task_ids if group else None, "cluster_id": act.cluster_id}
            if act.kind == "propose_group":
                extra["level"] = "group"
        lesson = propose(
            settings, act.task_id, token, stages=(_stage(settings, practice),), practice=practice, **extra
        )
        if lesson is None:
            # nothing to learn from (for example the failure is not usable evidence): record the attempt
            act.note = "no lesson: no usable failed runs"
        else:
            if lesson.status is LessonStatus.PROPOSED and settings.learn_auto_approve:
                lesson = _auto_approve(settings, lesson)
            act.lesson_id = lesson.lesson_id
            act.note = f"{lesson.lesson_id} {lesson.status.value}: {lesson.title or lesson.rejected_reason}"
    return act


def _auto_approve(settings: Settings, lesson: Lesson) -> Lesson:
    """Approve a lesson that already passed the answer check, and mark it. If it cannot be approved it stays proposed."""
    try:
        approved = lessons.approve(settings, lesson.lesson_id)
    except ValueError:
        return lesson
    if approved.status is LessonStatus.APPROVED:
        approved.auto_approved = True
        lessons.save(settings, approved)
    return approved


def drive(settings: Settings, token: str, practice: bool = False, poll: float = 5.0,
          log: Callable[[str], None] = print, **kw: Any) -> Action:  # fmt: skip
    """Keep advancing until a person is needed, something is blocked, or everything is done."""
    while True:
        act = advance(settings, token, practice, poll, **kw)
        log(f"{act.kind} {act.task_id or ''} {act.note}".strip())
        if act.kind in ("wait_run", "wait_approval", "blocked", "finished"):
            return act
        if act.kind in ("propose", "propose_group") and act.lesson_id is None:
            # avoid asking again for the same task: a marker lesson is not saved, so stop and tell the person
            return Action("blocked", act.task_id, note=act.note)


def status(settings: Settings, practice: bool = False) -> dict[str, Any]:
    """For the UI: the next action and a per-task table of what has happened."""
    _check_track(settings, practice)
    order = task_order(settings)
    stage = _stage(settings, practice)
    runs = run_store.list_runs(settings)
    kits = expected_kits(settings, order, practice)
    all_lessons = lessons.list_lessons(settings)
    rows = []
    for n, tid in enumerate(order, start=1):
        r = _tested(runs, tid, stage, kits[tid])
        les = [x.lesson_id + (" (group)" if x.level == "group" else "") for x in all_lessons
               if x.trigger_task_id == tid and x.practice == practice]  # fmt: skip
        group = cluster_of(settings, tid)
        rows.append({"n": n, "task_id": tid, "cluster": group.name if group else None,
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
        if next_action(settings, lesson.practice).kind not in ("run", "propose", "propose_group"):
            return None
        kind = (
            "learn-clusters"
            if settings.track == "clusters"
            else "learn-practice"
            if lesson.practice
            else "learn"
        )
        if any(j.kind.startswith("learn") and jobs.is_running(j) for j in jobs.list_jobs(settings)):
            return None
        return jobs.start(settings, kind).job_id
    except ValueError:
        return None
