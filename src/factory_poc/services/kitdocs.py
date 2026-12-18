# ruff: noqa: E501
"""Plain-language notes on each kit file for the Kit page: what it is for, which loop uses it, and the functions
involved. Written by hand; a file that is not listed (for example one a lesson added) gets the note for its folder."""

from typing import Any

D = "driver/driver.py"
A = "services/agent_runner.py"
L = "services/lessons.py"
K = "services/kitstore.py"

# The two loops, in one place, so every note can say which one it belongs to.
INNER = "Inner loop (one bug, inside the container)"
OUTER = "Outer loop (across bugs, on the host)"
BOTH = "Both loops"

OVERVIEW = [
    "The kit is the Factory's notebook: a folder of notes and small scripts. Every run gets a read-only copy at /kit, at one "
    f"recorded version, so a run always says which version it used ({A}: _factory_mounts).",
    f"While fixing one bug (inner loop) the agent reads INDEX.md and the pages it points to, and runs the check scripts. "
    f"The driver also runs some scripts itself as gates ({D}: Driver.run).",
    f"After a bug stays unfixed (outer loop) the improver may add one note to companion/, knowledge/ or checks/. If approved, it "
    f"becomes the next kit version ({L}: approve). skills/ and profile.env are never changed by it.",
]

# Protocol 1.6: the kit follows Warp's factory layout for skills, and its reviewer severities. This block feeds the
# "Same as Warp" card on the Kit page and the "Same as Warp" row in a file's note. Sources:
# https://docs.warp.dev/factories/factory-skills and https://github.com/warpdotdev/warp-factory-examples
WARP_URL = "https://docs.warp.dev/factories/factory-skills"
WARP_EXAMPLES_URL = "https://github.com/warpdotdev/warp-factory-examples"
WARP_INTRO = (
    "Skills are laid out the way Warp's factories lay them out: one folder per skill, with a SKILL.md that has a name and a "
    "description at the top. The reviewer's severities (critical, important, suggestion, nit) and the standard it judges "
    "against come from Warp's default code-review and code-quality skills, adapted to an automated bug-fix run."
)
# Why the two differ, in easy words (shown on the Kit page under the table).
WARP_WHY = [
    "Warp's factory is a workplace for a team: several AI workers (triage, plan, code, review) and people who answer "
    "questions, approve a plan and do the final merge. Its aim is to get real work done.",
    "Our factory is a lab experiment: one script runs each bug alone, nobody is asked anything, and the answer is checked "
    "against hidden tests the agent never sees. Its aim is to measure whether this setup fixes more bugs than plain Copilot.",
    "So Warp trusts its workers and its people. We do not trust the agent: scripts check the work (a test that fails before "
    "the fix and passes after, the old tests, other places that use the change), because we must know the fix is really right.",
    "What we copied: one folder per skill, and the reviewer's labels (critical, important, suggestion, nit). What we left "
    "out: asking the user, approving a plan before coding, looking for duplicate tickets, and screenshot or video proof. "
    "Those need a person or a screen, and a benchmark run has neither.",
]
# (our item, the Warp equivalent, what is the same or different)
WARP_MAP = [
    ("skills/<name>/SKILL.md", "skills/<name>/SKILL.md", "Same layout and same name/description header."),
    (
        "INDEX.md lists each skill",
        "Warp finds any folder that holds a SKILL.md",
        "Different: the agent reads INDEX.md first, so a skill must be listed there.",
    ),
    (
        "skills/code-quality",
        "code-quality skill",
        "Adapted: same dimensions (correctness, standards, complexity, comments, tests, security), shorter.",
    ),
    (
        "Reviewer findings and severities (G5)",
        "code-review skill",
        "Adapted: critical and important block; suggestion and nit do not; 'unexamined' is never counted as clean.",
    ),
    (
        "checks/*.sh",
        "scripts beside a skill",
        "Different: our checks live in one folder and the driver also runs them as gates.",
    ),
    (
        "Improver edits companion/, knowledge/, checks/",
        "self-improvement agent opens PRs",
        "Different: ours may not change skills/; a human approves each lesson.",
    ),
    (
        "Not used",
        "scoping gates, spec approval, duplicate-work search, UI proof",
        "A benchmark run has no user to ask and no UI.",
    ),
]
WARP_FILE = "Same layout as Warp's factory skills: skills/<name>/SKILL.md with a name and description header (docs.warp.dev/factories/factory-skills)."

FILES: dict[str, dict[str, Any]] = {
    "INDEX.md": {
        "loop": INNER,
        "what": "The only file the agent is told to read first. It says which pages to load, what to do before editing and what "
        "to do before saying ready. It also lists the pages and scripts below.",
        "used": f"The implement prompt tells the agent to read it ({D}: implement_prompt). The independent-tests step reads it too, "
        f"for how tests are written ({D}: Driver.independent_tests).",
        "changed": "Built when the kit is created: services/kitseed.py: build joins the generic core with the repository pack's "
        "INDEX.knowledge.md at the {{REPO_INDEX}} marker. Not changed by lessons.",
        "functions": ["driver.implement_prompt", "kitseed.build", "kitseed.init_kit"],
    },
    "README.md": {
        "loop": "Neither (documentation for people)",
        "what": "Explains the kit's folders and who may change each one. The agent is not told to read it.",
        "used": "Not read by any code.",
        "changed": "Fixed text. Not changed by lessons.",
        "functions": [],
    },
    "profile.env": {
        "loop": INNER,
        "what": "Says where this repository's source, tests and docs are (SOURCE_DIRS, TEST_DIRS, DOC_DIRS). The check scripts read it.",
        "used": "Sourced by checks/_profile.sh, so every check script uses it.",
        "changed": "Copied from the repository pack (kitseed.build). Lessons cannot change it.",
        "functions": ["kitseed.build"],
    },
    "skills/reproduce/SKILL.md": {
        "loop": INNER,
        "what": "How to start: restate the issue, find the code path, list every place that uses the broken value, write the "
        "smallest failing test. Step 1 of the work.",
        "used": "Named in INDEX.md ('Follow skill.reproduce'). The agent opens it during the implement step. "
        f"The driver's G1 gate ({D}: gate_reproduce) then checks that the new test fails before the fix and passes after.",
        "changed": "Fixed process. Lessons cannot change it (lessons.py only accepts companion/, knowledge/ and checks/).",
        "functions": ["driver.implement_prompt", "driver.gate_reproduce"],
    },
    "skills/choose-tests/SKILL.md": {
        "loop": INNER,
        "what": "Which tests to run and when to stop: your new test, the whole test file of each edited module, then direct callers.",
        "used": f"Opened by the agent when it picks tests. The driver's G2 gate runs the nearby tests itself ({D}: measure).",
        "changed": "Fixed process. Not changed by lessons.",
        "functions": ["driver.measure"],
    },
    "skills/ready/SKILL.md": {
        "loop": INNER,
        "what": "The rule for calling a patch ready, and what to write in the verdict.",
        "used": f"The agent reads it before it says ready. The driver does not trust it: the verdict comes from the gates and the "
        f"review ({D}: Driver.run, verdict_tier).",
        "changed": "Fixed process. Not changed by lessons.",
        "functions": ["driver.Driver.run", "driver.verdict_tier"],
    },
    # Protocol 1.6: skills are folders with a SKILL.md (Warp factory layout, https://docs.warp.dev/factories/factory-skills);
    # code-quality and its severities are adapted from Warp's default-blueprint code-quality and code-review skills.
    "skills/code-quality/SKILL.md": {
        "loop": INNER,
        "what": "The standard a change is judged against: correctness, standards, complexity, comments, tests, security, "
        "and the four severities the reviewer uses.",
        "used": "Named in INDEX.md. The agent reads it before it says ready, and the review step judges the diff against it "
        f"({D}: review_prompt, gate_review).",
        "changed": "Fixed process. Not changed by lessons.",
        "functions": ["driver.review_prompt", "driver.gate_review"],
    },
    "companion/engineering.md": {
        "loop": BOTH,
        "what": "General habits for editing any repository: match the style, add tests next to similar ones, fix the cause "
        "where it lives, no new dependencies.",
        "used": "Inner loop: the agent reads it every time (marked ALWAYS in INDEX.md).",
        "changed": f"Outer loop: the improver adds general habits here ({L}: propose, _misplaced keeps general lessons in companion/). "
        f"Approved by {L}: approve.",
        "functions": ["lessons.propose", "lessons._misplaced", "lessons.approve"],
    },
    "knowledge/cases.md": {
        "loop": BOTH,
        "what": "Short notes on earlier cases: area, symptom, what was tried, why it fell short, what to check next time.",
        "used": "Inner loop: read every time (ALWAYS). The agent looks for an earlier case in the same area.",
        "changed": f"Outer loop: the main place a lesson writes ({L}: propose; the check _misplaced allows it for either kind of lesson).",
        "functions": ["lessons.propose", "lessons._misplaced"],
    },
    "checks/nearby_tests.sh": {
        "loop": INNER,
        "what": "Runs the tests for the files you changed.",
        "used": f"The agent runs it. The driver also runs it as gate G2 ({D}: kit_check, measure).",
        "changed": "Outer loop: a lesson may edit or add scripts in checks/.",
        "functions": ["driver.kit_check", "driver.measure"],
    },
    "checks/source_only.sh": {
        "loop": INNER,
        "what": "Fails if the diff touches anything except source, tests and docs.",
        "used": f"The agent runs it. The driver runs it as gate G3 ({D}: kit_check, measure).",
        "changed": "Outer loop: a lesson may edit it.",
        "functions": ["driver.kit_check", "driver.measure"],
    },
    "checks/lint.sh": {
        "loop": INNER,
        "what": "Runs the repository's linter on the changed files.",
        "used": f"The agent runs it. The driver runs it as gate G4, which is advisory and never blocks ({D}: measure).",
        "changed": "Outer loop: a lesson may edit it.",
        "functions": ["driver.kit_check", "driver.measure"],
    },
    "checks/siblings.sh": {
        "loop": INNER,
        "what": "Lists other files that use the names you changed, so you can decide for each whether it needs the same change. "
        "It only lists; it never fails.",
        "used": f"Run by the agent only. The driver's G7 gate ({D}: gate_siblings) does not run it: it checks that root_cause.md has an "
        "'Other places checked:' line that names the other places.",
        "changed": "Outer loop: a lesson may edit it.",
        "functions": ["driver.gate_siblings"],
    },
    "checks/existing_tests.sh": {
        "loop": INNER,
        "what": "Lists the existing tests that already use the functions you changed. They must still pass unchanged.",
        "used": f"Run by the agent only. The driver's G8 gate ({D}: gate_existing_tests) separately runs the original versions of "
        "the existing tests the patch edited.",
        "changed": "Outer loop: a lesson may edit it.",
        "functions": ["driver.gate_existing_tests"],
    },
    "checks/_profile.sh": {
        "loop": INNER,
        "what": "Helper that every check script loads. It reads profile.env and sets defaults for source and test folders.",
        "used": "Sourced by each check script.",
        "changed": "Fixed helper. A lesson could edit it, but that would be unusual.",
        "functions": [],
    },
}

FOLDER_DEFAULT: dict[str, dict[str, Any]] = {
    "knowledge": {
        "loop": BOTH,
        "what": "Facts about this repository, for example where things live or how tests run. This file may come from the "
        "repository pack or from a lesson.",
        "used": "Inner loop: INDEX.md says when to open it (some are marked ALWAYS, the others when the issue is in that area).",
        "changed": f"Starting content copied by kitseed.build from the repository pack. Outer loop: the improver may add to it ({L}: propose).",
        "functions": ["kitseed.build", "lessons.propose"],
    },
    "companion": {
        "loop": BOTH,
        "what": "General habits that apply to any repository.",
        "used": "Inner loop: read by the agent as INDEX.md directs.",
        "changed": f"Outer loop: the improver may add to it ({L}: propose).",
        "functions": ["lessons.propose"],
    },
    "checks": {
        "loop": INNER,
        "what": "A small script the agent runs on its own work. It reads profile.env.",
        "used": "Run by the agent; the driver runs some scripts itself as gates (driver.kit_check).",
        "changed": "Outer loop: a lesson may add or edit it.",
        "functions": ["driver.kit_check"],
    },
    "skills": {
        "loop": INNER,
        "what": "How to work. Fixed process.",
        "used": "Read by the agent as INDEX.md directs.",
        "changed": "Not changed by lessons.",
        "functions": [],
    },
}

# Starting knowledge pages that come from the Patroni pack (kit_seed/repos/patroni/knowledge).
PACK = {
    "knowledge/repo.md": "What Patroni is and its local rules (for example the old Python versions it supports). Read every time.",
    "knowledge/layout.md": "Where things live: which file holds the HA state machine, the REST API, the slots code and so on.",
    "knowledge/testing.md": "How Patroni's tests are written and run (the pytest commands).",
    "knowledge/config.md": "How Patroni loads and validates its configuration. Open when the issue is about settings.",
    "knowledge/ha-loop.md": "The HA cycle: leader election, failover, synchronous replication. Open for those issues.",
    "knowledge/rest-api-ctl.md": "The REST API handlers and the patronictl command. Open for API or ctl issues.",
    "knowledge/slots.md": "Replication slots: the SlotsHandler class and the thread that advances logical slots.",
}


# The steps of one run, in order, and what the kit does in each. Shown at the top of the Kit page.
STEPS = [
    (
        "1. Plan",
        "Inner",
        "The agent reads INDEX.md and the knowledge pages for the area, then decides where the fix goes. It also gets the lessons that match the issue.",
    ),
    (
        "2. Independent tests",
        "Inner",
        "A separate agent writes tests from the issue alone. It reads INDEX.md only to learn how this repository writes tests.",
    ),
    (
        "3. Implement",
        "Inner",
        "The agent reads INDEX.md, the skills, companion/engineering.md and cases.md, edits the code and runs the check scripts.",
    ),
    (
        "4. Gates",
        "Inner",
        "The driver runs the check scripts itself (nearby tests, source only, lint) and checks the other gates. A failed gate sends the agent back to repair.",
    ),
    ("5. Review", "Inner", "A reviewer reads the patch. The kit is not used here."),
    (
        "6. Learn",
        "Outer",
        "If the bug stayed unfixed, the improver reads the evidence and may add one note to companion/, knowledge/ or checks/. Approved, it becomes the next kit version (v1, v2 ...).",
    ),
]

# Very easy words, and the step of the run where each file is used. Merged into about().
SIMPLE = {
    "INDEX.md": (
        "The table of contents. It tells the agent what to read and what to do before saying done.",
        "Step 1 Plan, step 2 Independent tests, step 3 Implement",
    ),
    "README.md": ("A note for people about the kit. The agent never opens it.", "Not used in a run"),
    "profile.env": (
        "A small settings file: where this repository keeps its source, tests and docs.",
        "Step 3 and step 4: every check script reads it",
    ),
    "skills/reproduce/SKILL.md": (
        "How to start: prove the bug with a failing test first.",
        "Step 3 Implement (checked in step 4, gate G1)",
    ),
    "skills/choose-tests/SKILL.md": (
        "Which tests to run so you do not run too few or too many.",
        "Step 3 Implement (the driver runs them in step 4, gate G2)",
    ),
    "skills/ready/SKILL.md": (
        "When you may say the patch is ready.",
        "Step 3 Implement, just before finishing",
    ),
    "skills/code-quality/SKILL.md": (
        "The standard your change is judged against, and the severities a reviewer uses.",
        "Step 3 Implement and step 5 Review",
    ),
    "companion/engineering.md": (
        "Good habits for editing any code: copy the style, add tests, fix the cause not the symptom.",
        "Step 1 Plan and step 3 Implement. Step 6 Learn may add to it",
    ),
    "knowledge/cases.md": (
        "A diary of earlier bugs: what went wrong and what to check next time.",
        "Step 1 Plan and step 3 Implement. Step 6 Learn writes here most",
    ),
    "checks/nearby_tests.sh": (
        "Runs the tests that sit next to the files you changed.",
        "Step 3 (agent runs it) and step 4 (driver runs it, gate G2)",
    ),
    "checks/source_only.sh": (
        "Fails if you touched something other than source, tests or docs.",
        "Step 3 (agent) and step 4 (driver, gate G3)",
    ),
    "checks/lint.sh": (
        "Runs the code style checker on your changes. It only warns.",
        "Step 3 (agent) and step 4 (driver, gate G4, never blocks)",
    ),
    "checks/siblings.sh": (
        "Lists other files that use the same names, so you do not fix only one of several places.",
        "Step 3 Implement (the driver's G7 reads the notes the agent wrote)",
    ),
    "checks/existing_tests.sh": (
        "Lists the old tests that cover the code you changed. They must keep passing.",
        "Step 3 Implement (the driver runs the old tests in step 4, gate G8)",
    ),
    "checks/_profile.sh": (
        "A helper the other scripts load to find the source and test folders.",
        "Step 3 and step 4, inside every script",
    ),
}
SIMPLE_FOLDER = {
    "knowledge": (
        "A fact sheet about this repository.",
        "Step 1 Plan and step 3 Implement, when INDEX.md says the issue is in that area. Step 6 Learn may add to it",
    ),
    "companion": ("General good habits.", "Step 1 Plan and step 3 Implement. Step 6 Learn may add to it"),
    "checks": (
        "A small script that checks the work.",
        "Step 3 Implement and step 4 Gates. Step 6 Learn may add or edit one",
    ),
    "skills": ("A how-to for one part of the job.", "Step 3 Implement"),
}


def _simple(rel: str) -> dict[str, str]:
    """The easy-words line and the run step for a file, falling back to its folder."""
    hit = SIMPLE.get(rel) or SIMPLE_FOLDER.get(rel.split("/", 1)[0])
    if rel in PACK:
        hit = (PACK[rel], SIMPLE_FOLDER["knowledge"][1])
    return {"simple": hit[0], "step": hit[1]} if hit else {}


def about(rel: str) -> dict[str, Any]:
    """The note for one kit file: loop, what it is, who reads it, who changes it, and the functions involved."""
    warp = {"warp": WARP_FILE} if rel.startswith("skills/") else {}
    if rel in FILES:
        return {**FILES[rel], **_simple(rel), **warp}
    top = rel.split("/", 1)[0]
    base = dict(
        FOLDER_DEFAULT.get(
            top, {"loop": INNER, "what": "A kit file.", "used": "", "changed": "", "functions": []}
        )
    )
    if rel in PACK:
        base["what"] = PACK[rel]
    return {**base, **_simple(rel), **warp}


# One line for each folder of the kit, shown under its heading on the Kit page.
FOLDER_LINES = {
    "top": "Entry files: INDEX.md (what to read first), README.md and profile.env (where this repository keeps source and tests).",
    "skills": "How to work: investigate, choose tests, decide a patch is ready, the code-quality standard. One folder per skill (SKILL.md), as in Warp factories. Fixed process; lessons cannot change it.",
    "companion": "General habits for any repository. The improver may add to it.",
    "knowledge": "Facts about this repository: layout, tests, config, the HA loop, slots, earlier cases. The improver may add notes.",
    "checks": "Small scripts the agent and the driver run on the patch (nearby tests, source only, lint, siblings). A lesson may add or edit one.",
}


def oneline(rel: str, limit: int = 120) -> str:
    """The first sentence of a file's note, cut to one line for the file list."""
    a = about(rel)
    text = str(a.get("simple") or a.get("what", "")).strip()
    first = text.split(". ")[0].rstrip(".")
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"
