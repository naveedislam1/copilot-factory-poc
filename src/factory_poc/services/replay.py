"""Replay validation: before a lesson is applied, run its source task again on the candidate kit.

The replay is a real run in stage learning_dev, so it is never counted anywhere. It answers one question:
does the kit with this lesson do worse on the task the lesson came from? If the task passed before and fails
now, the lesson hurt and is rejected. Otherwise it is applied, and the result is kept with the lesson:
  fixed       the task failed before and passes with the lesson
  no_effect   the task did not pass, with or without the lesson (a lesson can still help other tasks)
  regression  the task passed before and fails now (the lesson is rejected)
  skipped     not run: validation is off, the lesson came from a group, or the replay could not finish
A single replay is one sample of a noisy process, so "no_effect" is not proof that the lesson is useless.
"""

import time
from collections.abc import Callable

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, Lesson, LessonStatus, RunRecord, RunRequest, Stage
from factory_poc.services import control, kitstore, lessons, pipeline, run_store


def _source_run(settings: Settings, lesson: Lesson) -> RunRecord | None:
    """The run of the lesson's own task that the lesson came from."""
    for rid in reversed(lesson.source_run_ids):
        try:
            r = run_store.load(settings, rid)
        except (OSError, ValueError):
            continue
        if r.task_id == lesson.trigger_task_id and r.resolved is not None:
            return r
    return None


def _start(settings: Settings, task_id: str, commit: str) -> RunRecord:
    req = RunRequest(
        task_id=task_id,
        configuration=Configuration.LEARNING_FACTORY,
        stage=Stage.LEARNING_DEV,
        repetition=pipeline.next_repetition(settings, task_id),
        kit_version=commit,
    )
    return pipeline.create_run(settings, req, learning=True)


def _wait(settings: Settings, run_id: str, poll: float) -> RunRecord:
    while True:
        r = run_store.load(settings, run_id)
        if r.status not in control.ACTIVE:
            return r
        time.sleep(poll)


def validate(
    settings: Settings,
    lesson: Lesson,
    poll: float = 5.0,
    start: Callable[[Settings, str, str], RunRecord] = _start,
) -> Lesson:
    """Replay the lesson's source task on its candidate kit. Returns the lesson, rejected on a regression."""
    if lesson.status is not LessonStatus.PROPOSED or not lesson.branch:
        return lesson
    if (
        not settings.validate_lessons
        or lesson.level != "task"
        or lesson.practice
        or not lesson.trigger_task_id
    ):
        return _record(settings, lesson, "skipped", "validation is off or does not apply to this lesson")
    before = _source_run(settings, lesson)
    work = lessons._work(settings, lesson)  # noqa: SLF001 - the worktree where the candidate kit is checked out
    try:
        commit = kitstore.git(work, "rev-parse", "HEAD").strip()
        replay_settings = settings.model_copy(update={"kit_override": work})
        rec = start(replay_settings, lesson.trigger_task_id, commit)
        final = _wait(replay_settings, rec.run_id, poll)
    except (RuntimeError, ValueError, kitstore.KitError) as exc:
        return _record(settings, lesson, "skipped", f"the replay could not run: {str(exc)[:160]}")
    lesson.validation_run_id = final.run_id
    if final.resolved is None:
        return _record(settings, lesson, "skipped", f"the replay did not finish ({final.status.value})")
    if final.resolved:
        outcome = "fixed" if before is None or not before.resolved else "no_effect"
        note = "the task passes with the lesson" + ("" if outcome == "fixed" else " (it passed before too)")
        return _record(settings, lesson, outcome, note)
    if before is not None and before.resolved:
        lesson.validation, lesson.validation_note = (
            "regression",
            "the task passed before and fails with the lesson",
        )
        lessons.save(settings, lesson)
        return lessons.reject(
            settings, lesson.lesson_id, "replay check: the task passed before and fails with this lesson"
        )
    return _record(settings, lesson, "no_effect", "the task still does not pass with the lesson")


def _record(settings: Settings, lesson: Lesson, outcome: str, note: str) -> Lesson:
    lesson.validation, lesson.validation_note = outcome, note
    lessons.save(settings, lesson)
    return lesson
