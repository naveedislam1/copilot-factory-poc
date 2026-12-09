# ruff: noqa: E501
"""Matching lessons to text: the improver sees the existing ones, the agent sees the ones that fit its issue."""

import pytest
from test_lessons import settings as settings  # noqa: F401  (shared fixture)

from factory_poc.schemas.models import Lesson, LessonKind, LessonStatus
from factory_poc.services import lessons, relevance


def _lesson(settings, lid, title, trigger, checks, status=LessonStatus.APPROVED):
    x = Lesson(
        lesson_id=lid, source_task_ids=["t"], source_run_ids=["r"], kind=LessonKind.COMPANION,
        files=["companion/engineering.md"], status=status, title=title, trigger=trigger,
        required_checks=checks, generality="general",
    )  # fmt: skip
    lessons.save(settings, x)
    return x


def test_the_lesson_that_fits_the_issue_is_found(settings):
    _lesson(settings, "L001", "Trace the whole session recovery loop", "a fix about an expired session or token",
            ["find every caller of the retry", "check the deadline"])  # fmt: skip
    _lesson(settings, "L002", "Keep logging at debug level", "an issue asking for more diagnostics in the log",
            ["use debug level", "log once"])  # fmt: skip
    found = relevance.rank(settings, "Session expired: the token is rejected and the retry loops forever")
    assert [x.lesson_id for x in found] == ["L001"]


def test_nothing_is_offered_when_nothing_fits(settings):
    _lesson(
        settings, "L001", "Keep logging at debug level", "more diagnostics in the log", ["use debug level"]
    )
    page, ids = relevance.relevant_page(settings, "The cluster fails to elect a leader after restart")
    assert ids == [] and "No earlier lesson matches" in page


def test_only_approved_lessons_are_offered(settings):
    _lesson(settings, "L001", "Trace the session recovery loop", "an expired session", ["x1", "x2"],
            status=LessonStatus.REJECTED)  # fmt: skip
    assert relevance.rank(settings, "expired session recovery loop") == []


def test_the_page_lists_trigger_and_checks(settings):
    _lesson(settings, "L001", "Trace the session recovery loop", "an expired session", ["find every caller"])
    page, ids = relevance.relevant_page(settings, "session recovery after the session expired")
    assert ids == ["L001"] and "find every caller" in page and "When: an expired session" in page


@pytest.mark.parametrize("text", ["", "the a an", "fix error issue"])
def test_stop_words_never_match(settings, text):
    _lesson(settings, "L001", "Trace the whole recovery", "the issue", ["check it"])
    assert relevance.rank(settings, text) == []
