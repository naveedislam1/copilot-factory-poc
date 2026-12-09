"""Find the lessons that match a piece of text (an issue, or the evidence of failed runs).

Plain word overlap, no model and no credits. Used twice: to show the improver which lessons already exist (so
it improves one instead of adding a near-duplicate), and to hand an agent the few lessons that fit its issue.
"""

import re
from collections import Counter

from factory_poc.config import Settings
from factory_poc.schemas.models import Lesson, LessonStatus

_STOP_WORDS = (
    "the a an and or of to in on for with is are was were be been it its this that these those as at by from "
    "not no but if then than when what which who how why can could should would will do does did done "
    "has have "
    "had we you they he she i our your their there here into out up down over under also only just more most "
    "some any all each other such use used using get gets got set sets error errors fix fixes issue bug "
    "code file files test tests"
)
STOP = frozenset(_STOP_WORDS.split())  # noqa: SIM905
MIN_SCORE = 2  # shared meaningful words needed before a lesson is offered
MAX_OFFERED = 3


def words(text: str) -> Counter[str]:
    found = re.findall(r"[a-z][a-z0-9_]{2,}", text.lower())
    return Counter(w for w in found if w not in STOP)


def _lesson_text(x: Lesson) -> str:
    return " ".join([x.title, x.trigger, x.applicability, x.summary, *x.required_checks])


def score(text_words: Counter[str], lesson: Lesson) -> int:
    """How many distinct meaningful words the text and the lesson share."""
    return len(set(text_words) & set(words(_lesson_text(lesson))))


def active_lessons(settings: Settings) -> list[Lesson]:
    from factory_poc.services import lessons  # here, not at the top: lessons imports this module

    return [x for x in lessons.list_lessons(settings) if x.status is LessonStatus.APPROVED]


def rank(settings: Settings, text: str, limit: int = MAX_OFFERED, min_score: int = MIN_SCORE) -> list[Lesson]:
    """The approved lessons that match `text`, best first."""
    tw = words(text)
    scored = [(score(tw, x), x) for x in active_lessons(settings)]
    scored = [(n, x) for n, x in scored if n >= min_score]
    scored.sort(key=lambda p: (-p[0], p[1].lesson_id))
    return [x for _, x in scored[:limit]]


def render(found: list[Lesson], empty: str) -> str:
    if not found:
        return empty
    out = []
    for x in found:
        checks = "".join(f"\n   - {c}" for c in x.required_checks) or "\n   - (no checklist recorded)"
        out.append(
            f"- {x.lesson_id} ({x.generality or 'unspecified'}): {x.title}\n"
            f"  When: {x.trigger or x.applicability or '(not recorded)'}\n"
            f"  Where it lives in the kit: {', '.join(x.files) or '(none)'}\n"
            f"  Check:{checks}"
        )
    return "\n".join(out)


def relevant_page(settings: Settings, issue: str) -> tuple[str, list[str]]:
    """The page handed to an agent for one issue, and the ids of the lessons on it."""
    found = rank(settings, issue)
    head = (
        "# Earlier lessons that match this issue\n\n"
        "Read these before you edit. Each says when it applies and what to check.\n\n"
    )
    body = render(found, "No earlier lesson matches this issue. Follow the kit index.")
    return head + body + "\n", [x.lesson_id for x in found]


def existing_page(settings: Settings, evidence_text: str) -> str:
    """The page handed to the improver: the lessons already written that look like this failure."""
    found = rank(settings, evidence_text, limit=6, min_score=2)
    head = (
        "# Lessons that already exist\n\n"
        "These approved lessons look like the failures in evidence.md. Do not add a near-duplicate.\n\n"
    )
    return head + render(found, "No existing lesson looks like these failures; a new lesson is fine.") + "\n"
