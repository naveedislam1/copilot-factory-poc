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
    "code file files test tests because another something make makes add adds where first already issues "
    "value "
    "values fails failing failure failures change changed changes need needs run runs ran work works working "
    "happens happened wrong correct correctly way ways thing things same different"
)
STOP = frozenset(_STOP_WORDS.split())  # noqa: SIM905
MIN_SCORE = 3  # distinct shared words needed before a lesson is offered
BROAD_MIN_SCORE = 2  # the improver's duplicate check is looser: it reads whole failure evidence
MAX_OFFERED = 3
MAX_LISTED = 8  # lessons that did not match by words are still listed, one line each, so the agent can judge
# share of a lesson's own words the issue must contain (a long issue shares a few words by chance)
MIN_COVERAGE = 0.3
COMMON_SHARE = 0.3  # a word in more than this share of the lessons says nothing about which one fits
COMMON_FROM = 5  # ... judged only once there are this many lessons
ISSUE_COMMON_SHARE = 0.25  # a word in more than this share of the project's issues does not tell issues apart
ISSUE_COMMON_FROM = 8  # ... judged only once the project has this many issues


def words(text: str) -> Counter[str]:
    found = re.findall(r"[a-z][a-z0-9_]{2,}", text.lower())
    return Counter(w for w in found if w not in STOP)


def _lesson_text(x: Lesson, broad: bool = False) -> str:
    """What a lesson is matched on: when it applies (title, trigger, area). The checklist and summary are
    generic advice that fits almost any issue, so only the broad duplicate check reads them."""
    parts = [x.title, x.trigger, x.applicability]
    return " ".join(parts + [x.summary, *x.required_checks] if broad else parts)


def _common_words(all_lessons: list[Lesson]) -> set[str]:
    """Words so widespread across the lessons that sharing one proves nothing."""
    if len(all_lessons) < COMMON_FROM:
        return set()
    seen: Counter[str] = Counter()
    for x in all_lessons:
        seen.update(set(words(_lesson_text(x))))
    return {w for w, n in seen.items() if n / len(all_lessons) > COMMON_SHARE}


def issue_common_words(settings: Settings) -> set[str]:
    """Words that appear in many of the project's issues (leader, node, data ...). A lesson that shares only
    those with an issue is not about the same bug, and a lesson with a long trigger text would otherwise never
    reach the coverage bar through its few distinctive words."""
    from factory_poc.services import dataset  # here, not at the top: keeps this module light

    tasks = dataset.ordered_tasks(settings, include_held_out=True)  # only word counts are used, never a fix
    if len(tasks) < ISSUE_COMMON_FROM:
        return set()
    seen: Counter[str] = Counter()
    for t in tasks:
        seen.update(set(words(t.problem_statement)))
    return {w for w, n in seen.items() if n / len(tasks) > ISSUE_COMMON_SHARE}


def score(
    text_words: Counter[str], lesson: Lesson, ignore: set[str] | None = None, broad: bool = False
) -> tuple[int, float]:
    """(shared meaningful words, and the share of the lesson's own words that they are)."""
    mine = set(words(_lesson_text(lesson, broad))) - (ignore or set())
    shared = set(text_words) & mine
    return len(shared), len(shared) / max(1, len(mine))


def active_lessons(settings: Settings) -> list[Lesson]:
    from factory_poc.services import lessons  # here, not at the top: lessons imports this module

    return [x for x in lessons.list_lessons(settings) if x.status is LessonStatus.APPROVED]


def rank(
    settings: Settings,
    text: str,
    limit: int = MAX_OFFERED,
    min_score: int = MIN_SCORE,
    broad: bool = False,
    exclude: frozenset[str] = frozenset(),
) -> list[Lesson]:
    """The approved lessons that match `text`, best first. Nothing is returned when none clearly applies."""
    tw = words(text)
    pool = [x for x in active_lessons(settings) if x.lesson_id not in exclude]
    ignore = set() if broad else _common_words(pool) | issue_common_words(settings)
    scored = []
    for x in pool:
        n, share = score(tw, x, ignore, broad)
        if n >= min_score and (broad or share >= MIN_COVERAGE):
            scored.append((n, x))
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


def _one_line(x: Lesson) -> str:
    return f"- {x.lesson_id}: {x.title}. When: {x.trigger or x.applicability or '(not recorded)'}"


def relevant_page(
    settings: Settings, issue: str, exclude: frozenset[str] = frozenset()
) -> tuple[str, list[str]]:
    """The page handed to an agent for one issue, and the ids of the lessons on it.

    Lessons that match the issue by words come first, in full. Word overlap cannot see that an abstract lesson
    ("find the one place every response is decoded") fits an issue that uses other words, so the other
    approved lessons are listed in one line each and the agent decides. `exclude` holds a lesson a removal
    check took out of the kit: it must not come back through this page.
    """
    found = rank(settings, issue, exclude=exclude)
    taken = {x.lesson_id for x in found} | set(exclude)
    tw = words(issue)
    ignore = _common_words(active_lessons(settings))
    others = sorted(
        (x for x in active_lessons(settings) if x.lesson_id not in taken),
        key=lambda x: (-score(tw, x, ignore)[0], x.lesson_id),
    )[:MAX_LISTED]
    head = "# Earlier lessons\n\nRead these before you edit. Each says when it applies and what to check.\n\n"
    body = render(found, "No earlier lesson matches this issue by its words.")
    if others:
        body += (
            "\n\n## Other lessons: apply one only if its 'When' really fits this issue, else ignore it\n\n"
            + "\n".join(_one_line(x) for x in others)
        )
    return head + body + "\n", [x.lesson_id for x in found + others]


def existing_page(settings: Settings, evidence_text: str) -> str:
    """The page handed to the improver: the lessons already written that look like this failure."""
    found = rank(settings, evidence_text, limit=6, min_score=BROAD_MIN_SCORE, broad=True)
    head = (
        "# Lessons that already exist\n\n"
        "These approved lessons look like the failures in evidence.md. Do not add a near-duplicate.\n\n"
    )
    return head + render(found, "No existing lesson looks like these failures; a new lesson is fine.") + "\n"
