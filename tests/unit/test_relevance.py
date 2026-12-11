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
    assert relevance.rank(settings, "The cluster fails to elect a leader after restart") == []
    page, ids = relevance.relevant_page(settings, "The cluster fails to elect a leader after restart")
    # not matched by words, so not in full: only a one-line entry the agent may ignore
    assert "No earlier lesson matches" in page and "Other lessons" in page and "use debug level" not in page
    assert ids == ["L001"]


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


def test_generic_checklist_words_do_not_make_a_lesson_match(settings):
    # the checklist of every lesson says "callers" and "retry"; an issue about something else must get nothing
    _lesson(
        settings,
        "L001",
        "Trace the session recovery loop",
        "an expired session",
        ["check all callers", "retry bound"],
    )
    assert relevance.rank(settings, "callers of the retry path in the slot handler fail on cleanup") == []


def test_words_found_in_many_lessons_are_ignored(settings):
    for i in range(1, 6):
        _lesson(settings, f"L00{i}", f"Check the cluster member lists {i}x", "a fix about cluster member state",
                [f"c{i}a", f"c{i}b"])  # fmt: skip
    # "cluster member state" is in every lesson, so it cannot pick one of them
    assert relevance.rank(settings, "cluster member state is wrong after restart") == []


def test_two_shared_words_are_not_enough(settings):
    _lesson(settings, "L001", "Trace the session recovery loop", "an expired session", ["x1", "x2"])
    assert relevance.rank(settings, "session recovery") == []


def test_a_lesson_taken_out_of_the_kit_does_not_come_back_through_the_page(settings):
    """A removal check runs on a kit without one lesson: that lesson must not be offered through RELEVANT.md."""
    _lesson(settings, "L001", "Trace the session recovery loop", "an expired session", ["find every caller"])
    text = "session recovery after the session expired"
    assert relevance.relevant_page(settings, text)[1] == ["L001"]
    page, ids = relevance.relevant_page(settings, text, frozenset({"L001"}))
    assert ids == [] and "No earlier lesson matches" in page and "L001" not in page


def test_a_run_can_use_its_own_lesson_list_instead_of_the_live_store(settings, tmp_path):
    """A clean run on a fresh kit passes an empty lesson folder: nothing written from earlier tasks is offered."""
    _lesson(settings, "L001", "Trace the session recovery loop", "an expired session", ["find every caller"])
    text = "session recovery after the session expired"
    clean = settings.model_copy(update={"lessons_override": tmp_path / "no-lessons"})
    assert relevance.relevant_page(settings, text)[1] == ["L001"]
    assert relevance.relevant_page(clean, text)[1] == []  # nothing at all: the live store is not read
    assert settings.lessons_dir != clean.lessons_dir


def test_an_abstract_lesson_is_listed_even_when_the_words_do_not_match(settings):
    """The case that mattered: a lesson written as a general habit shares few words with the next issue."""
    _lesson(settings, "L001", "Find the single place every response is decoded",
            "old data or an old leader is kept after a network partition heals", ["check every backend"])  # fmt: skip
    _lesson(settings, "L002", "Map unavailable errors to the retried failure type", "a client loops on one bad node",
            ["reuse the failure type the loop handles"])  # fmt: skip
    issue = "Patroni still does not sync new data from DCS after the reconnection of the whole AZ"
    assert relevance.rank(settings, issue) == []
    page, ids = relevance.relevant_page(settings, issue)
    assert ids == ["L001", "L002"] or ids == ["L002", "L001"]
    assert "L001: Find the single place every response is decoded. When: old data or an old leader" in page
    assert "check every backend" not in page  # the checklist is shown only for a word match
