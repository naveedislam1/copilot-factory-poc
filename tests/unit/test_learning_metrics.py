"""Learning metrics are counts from the runs and lessons on disk."""

from test_evaluation import _run
from test_evaluation import settings as settings  # noqa: F401  (shared fixture)

from factory_poc.schemas.models import Configuration, Lesson, LessonKind, LessonStatus
from factory_poc.services import learning_metrics, lessons


def test_halves_and_lessons_are_counted(settings):
    _run(
        settings,
        "20261201T000001-a",
        1,
        config=Configuration.LEARNING_FACTORY,
        resolved=False,
        outcome="wrong",
    )
    _run(settings, "20261202T000001-b", 2, config=Configuration.LEARNING_FACTORY, resolved=True)
    lessons.save(settings, Lesson(
        lesson_id="L001", source_task_ids=["p__p-1"], source_run_ids=["x"], kind=LessonKind.COMPANION,
        files=["companion/engineering.md"], status=LessonStatus.APPROVED, trigger_task_id="p__p-1",
        title="t", generality="general", validation="fixed",
    ))  # fmt: skip
    m = learning_metrics.compute(settings)
    assert m["tasks_run"] == 2 and m["all"]["passes"] == 1
    assert m["first_half"]["runs"] == 1 and m["second_half"]["passes"] == 1
    assert m["lessons"]["by_status"] == {"approved": 1} and m["lessons"]["validation"]["fixed"] == 1
    (row,) = m["per_lesson"]
    assert row["lesson_id"] == "L001" and row["later_runs"] == 1 and row["offered"] == 0


def test_no_runs_gives_empty_counts(settings):
    m = learning_metrics.compute(settings)
    assert m["tasks_run"] == 0 and m["all"]["runs"] == 0 and m["per_lesson"] == []
