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
    "The kit is a folder of notes and small scripts. It is mounted read-only into the container at /kit for every Factory run "
    f"({A}: _factory_mounts), at one recorded commit, so a run always says which kit version it used.",
    f"Inner loop: Copilot reads INDEX.md and the pages it points to, then runs the check scripts. The driver ({D}: Driver.run) "
    "also runs some of the scripts itself as gates.",
    f"Outer loop: after a bug fails, the improver ({L}: propose) may add to companion/, knowledge/ or checks/. "
    f"An approved lesson becomes a new kit version ({L}: approve, {K}: merge_and_tag). skills/ and profile.env are never changed by it.",
]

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
    "skills/reproduce.md": {
        "loop": INNER,
        "what": "How to start: restate the issue, find the code path, list every place that uses the broken value, write the "
        "smallest failing test. Step 1 of the work.",
        "used": "Named in INDEX.md ('Follow skill.reproduce'). The agent opens it during the implement step. "
        f"The driver's G1 gate ({D}: gate_reproduce) then checks that the new test fails before the fix and passes after.",
        "changed": "Fixed process. Lessons cannot change it (lessons.py only accepts companion/, knowledge/ and checks/).",
        "functions": ["driver.implement_prompt", "driver.gate_reproduce"],
    },
    "skills/choose-tests.md": {
        "loop": INNER,
        "what": "Which tests to run and when to stop: your new test, the whole test file of each edited module, then direct callers.",
        "used": f"Opened by the agent when it picks tests. The driver's G2 gate runs the nearby tests itself ({D}: measure).",
        "changed": "Fixed process. Not changed by lessons.",
        "functions": ["driver.measure"],
    },
    "skills/ready.md": {
        "loop": INNER,
        "what": "The rule for calling a patch ready, and what to write in the verdict.",
        "used": f"The agent reads it before it says ready. The driver does not trust it: the verdict comes from the gates and the "
        f"review ({D}: Driver.run, verdict_tier).",
        "changed": "Fixed process. Not changed by lessons.",
        "functions": ["driver.Driver.run", "driver.verdict_tier"],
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


def about(rel: str) -> dict[str, Any]:
    """The note for one kit file: loop, what it is, who reads it, who changes it, and the functions involved."""
    if rel in FILES:
        return FILES[rel]
    top = rel.split("/", 1)[0]
    base = dict(
        FOLDER_DEFAULT.get(
            top, {"loop": INNER, "what": "A kit file.", "used": "", "changed": "", "functions": []}
        )
    )
    if rel in PACK:
        base["what"] = PACK[rel]
    return base


# One line for each folder of the kit, shown under its heading on the Kit page.
FOLDER_LINES = {
    "top": "Entry files: INDEX.md (what to read first), README.md and profile.env (where this repository keeps source and tests).",
    "skills": "How to work: investigate, choose tests, decide a patch is ready. Fixed process; lessons cannot change it.",
    "companion": "General habits for any repository. The improver may add to it.",
    "knowledge": "Facts about this repository: layout, tests, config, the HA loop, slots, earlier cases. The improver may add notes.",
    "checks": "Small scripts the agent and the driver run on the patch (nearby tests, source only, lint, siblings). A lesson may add or edit one.",
}


def oneline(rel: str, limit: int = 120) -> str:
    """The first sentence of a file's note, cut to one line for the file list."""
    text = str(about(rel).get("what", "")).strip()
    first = text.split(". ")[0].rstrip(".")
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"
