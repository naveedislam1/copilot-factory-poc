# ruff: noqa: E501
"""Plain-language notes on each kit file for the Kit page: what it is for, which loop uses it, and the functions
involved. Written by hand; a file that is not listed (for example one a lesson added) gets the note for its folder."""

from typing import Any

D = "driver/driver.py"
A = "services/agent_runner.py"
L = "services/lessons.py"
K = "services/kitstore.py"

# The two loops, in one place, so every note can say which one it belongs to.
INNER = "While fixing one bug (inner loop)"
OUTER = "Across bugs, learning (outer loop)"
BOTH = "Both: fixing a bug and learning"

OVERVIEW = [
    "The kit is the Factory's notebook: a folder of notes, how-to guides and small checking tools. Every bug the AI tries to "
    "fix gets a read-only copy of it, at one recorded version, so each run always says which version of the kit it used.",
    "While the AI fixes one bug (the inner loop) it reads the table of contents (INDEX.md) and the pages that match the bug, "
    "then runs the small checking tools on its own work. A separate program, the driver, also runs some of those tools itself "
    "as pass-or-fail checks called gates.",
    "After a bug stays unfixed (the outer loop) a second AI, the improver, may add one short note to companion/, knowledge/ or "
    "checks/. A person approves it, and the kit becomes the next version (v1, v2 ...). The skills/ folder and profile.env are "
    "never changed by it.",
]

# For a reader who is not a programmer: what this page is, in a few plain sentences.
START_HERE = [
    (
        "What is the kit?",
        "Think of the folder a new engineer gets in their first week: a table of contents, how-to guides, "
        "good habits, facts about the code, and small tools that check your work. The AI agent gets this folder for every bug.",
    ),
    (
        "Why does it exist?",
        "The experiment asks one question: does giving an AI this folder help it fix more bugs than the "
        "same AI without it? The score is decided by hidden tests the AI never sees.",
    ),
    (
        "How does it grow?",
        "When the AI fails a bug, a second AI (the improver) may write one short note. A person approves "
        "it, and the folder becomes the next version. We then check whether later bugs are fixed more often.",
    ),
    (
        "What are the bugs in?",
        "A program called Patroni. It keeps a PostgreSQL database running when a server breaks. "
        "See the Patroni card below for the words that come up.",
    ),
    (
        "How to read this page",
        "The list on the left shows every file in the kit. Click one to read, on the right, what it "
        "says and a plain explanation of who uses it and when.",
    ),
]

# Words used on this page, in easy language. (term, meaning)
GLOSSARY = [
    ("Agent", "The AI that tries to fix the bug. It reads the kit and edits the code."),
    (
        "Driver",
        "A fixed program that runs the steps in order, calls the AI, and runs the checks. The AI cannot change it.",
    ),
    ("Bug report (issue)", "The written description of a problem. It is all the AI is told."),
    ("Patch", "The set of code changes the AI makes. It is what gets graded."),
    (
        "Hidden tests",
        "Tests the AI never sees. They decide whether the patch really fixed the bug. This is the score.",
    ),
    (
        "Test",
        "A small program that checks the code does what it should. A good fix has one that fails before and passes after.",
    ),
    (
        "Gate",
        "A pass-or-fail check on the patch. The patch is only called ready if the blocking gates pass (see the gates card).",
    ),
    ("Reviewer", "A second AI that reads the patch with fresh eyes and answers a checklist."),
    ("Repair", "A second or third try after a gate fails. At most two repairs per bug."),
    ("Skill", "A short how-to guide, such as how to prove a bug with a failing test first."),
    (
        "Check script",
        "A small tool that checks the AI's work, for example which tests to run or whether other files use the same names.",
    ),
    (
        "Lesson",
        "One short note the improver writes after a failure, so later bugs go better. A person must approve it.",
    ),
    ("Improver", "The AI that writes lessons from failed runs."),
    ("Kit version (v0, v1 ...)", "v0 is the starting kit. Each approved lesson makes the next version."),
    ("Inner loop", "What happens inside one bug: plan, write tests, fix, check, review."),
    ("Outer loop", "What happens across bugs: learn from failures and update the kit."),
    (
        "Experiment rules",
        "The fixed rules of the experiment. A change to the rules is recorded as a new version, so results are never mixed.",
    ),
    ("Credit", "What a Copilot call costs. About 100 credits is one US dollar."),
]

# What the G-numbers on this page mean, in plain words. (gate, name, meaning, blocks?)
GATES = [
    (
        "G1",
        "Proof test",
        "The AI added a test that fails on the old code and passes on the fixed code. This proves it really reproduced the bug.",
        "blocks",
    ),
    ("G2", "Nearby tests pass", "The existing tests for the files it changed still pass.", "blocks"),
    ("G3", "Only the right files", "It changed only source code, tests or docs, and nothing else.", "blocks"),
    ("G4", "Style check", "The code follows the project's formatting rules. A warning only.", "advice only"),
    (
        "G5",
        "Reviewer approves",
        "A second AI answers a six-question checklist and lists problems as critical, important, suggestion or nit. Critical or important problems block.",
        "blocks",
    ),
    ("G6", "Root cause written", "The AI explained, in a few sentences, why the bug happened.", "blocks"),
    (
        "G7",
        "Other places checked",
        "The AI named the other places that use the changed code and decided, with a reason, whether each needs the same fix.",
        "blocks",
    ),
    (
        "G8",
        "Old tests still agree",
        "Existing tests the AI edited still pass in their original form, unless the issue itself says the old behaviour was wrong.",
        "blocks",
    ),
    (
        "G9",
        "Independent tests pass",
        "Tests written by a separate AI from the bug report alone must pass on the fix (blocks).",
        "blocks",
    ),
]
GATES_NOTE = (
    "A patch is called ready only when every blocking gate passed on the first attempt and the AI kept its own plan. "
    "After repairs it is marked unverified and needs a person to look. The real score is still the hidden tests, "
    "never the gates."
)

# Patroni in plain words, because the kit's knowledge pages assume it. (term, meaning)
PATRONI_INTRO = (
    "Patroni is a program that keeps a PostgreSQL database available. It runs one copy of the database as the leader "
    "(it takes the writes) and others as replicas (live copies). If the leader fails, Patroni quickly promotes a replica "
    "so the service keeps working. Keeping a service available like this is called HA, high availability."
)
PATRONI_TERMS = [
    ("HA (high availability)", "Keeping the database running even when a server breaks. Patroni's main job."),
    ("Leader (primary)", "The one database copy that accepts changes. Only one may exist at a time."),
    ("Replica", "A live copy that follows the leader and can take over."),
    (
        "DCS",
        "A shared notice board (etcd, Consul, ZooKeeper, Kubernetes) where the servers agree who the leader is.",
    ),
    (
        "Leader key",
        "A note on the DCS that says who the leader is. The leader must keep renewing it, or it expires.",
    ),
    (
        "Failover / switchover",
        "Failover is an automatic leader change after a failure. Switchover is a planned, manual one.",
    ),
    (
        "Split brain",
        "Two servers both believing they are the leader. It can corrupt data, and Patroni's design prevents it.",
    ),
    (
        "The HA loop",
        "Every few seconds each server checks the cluster and decides one action: renew the key, follow, or run an election.",
    ),
    (
        "Synchronous replication",
        "A replica must confirm each write before it counts. Safer, but writes can wait if no replica answers.",
    ),
    ("Replication slot", "A bookmark that stops the leader throwing away data a replica still needs."),
    ("Pause mode", "Switches off Patroni's automatic actions for maintenance."),
    ("REST API", "A web address the program offers so tools and load balancers can ask a server its state."),
    ("patronictl", "The command-line tool people use to list the cluster, switch leader or edit settings."),
    (
        "Dynamic config",
        "Settings stored on the DCS and shared by the whole cluster, as opposed to a server's own file.",
    ),
    ("Python 3.6+", "Patroni still supports old Python, so the AI must not use newer language features."),
]


# The kit follows Warp's factory layout for skills, and its reviewer severities. This block feeds the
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
        "Prompt layout (implement and review prompts)",
        "stage prompts: Outcome, Procedure, Outputs, Skills",
        "Adapted: Outcome, Skills, Procedure, Outputs, Honesty, Boundaries. Skills are loaded by a general rule, not by a written path.",
    ),
    (
        "Reviewer treats the change as claims to verify",
        "adversarial review (untrusted author)",
        "Same idea. Our reviewer also feeds the gates, and the hidden tests decide the score.",
    ),
    (
        "Prompt, INDEX.md and skill repeat some method",
        "procedures in the stage prompt, general rules in worker.md, playbooks in skills",
        "Different, and open: Warp keeps each in one place. Removing our repeats changes agent behaviour, so it needs its own measured version.",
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
    # Skills are folders with a SKILL.md (Warp factory layout, https://docs.warp.dev/factories/factory-skills);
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


# The same pages in easy words, for the "In simple words" row. The technical line stays in PACK.
SIMPLE_PACK = {
    "knowledge/repo.md": "What Patroni is, the old Python versions it must keep working on, and the rules to follow when editing it.",
    "knowledge/layout.md": "A map of the Patroni code: which file runs the leader election, which talks to PostgreSQL, which to the shared notice board.",
    "knowledge/testing.md": "How to run Patroni's tests, and the ready-made fake databases and servers the tests use.",
    "knowledge/config.md": "How Patroni reads its settings, from a file or from the shared notice board, and how it checks them.",
    "knowledge/ha-loop.md": "How Patroni decides, every few seconds, who is leader, and what it does when the leader fails. The heart of the project.",
    "knowledge/rest-api-ctl.md": "The web address and the command-line tool people use to ask about, or change, the cluster.",
    "knowledge/slots.md": "Replication slots: bookmarks that keep a replica's data from being thrown away, and how they move on failover.",
}

# The steps of one run, in order, and what the kit does in each. Shown at the top of the Kit page.
STEPS = [
    (
        "1. Plan",
        "While fixing one bug",
        "The AI reads the table of contents and the pages for the area, then decides where the fix belongs. It also gets any past lessons that match the bug.",
    ),
    (
        "2. Independent tests",
        "While fixing one bug",
        "A separate AI writes tests from the bug report alone, so they are not shaped by the fix.",
    ),
    (
        "3. Implement",
        "While fixing one bug",
        "The AI reads the guides and habits, writes a failing test, fixes the cause, and runs the checking tools.",
    ),
    (
        "4. Gates",
        "While fixing one bug",
        "The driver runs the pass-or-fail checks itself. A failed gate sends the AI back for a repair, up to twice.",
    ),
    (
        "5. Review",
        "While fixing one bug",
        "A second AI reads the patch and approves it or lists problems. The kit is not used here.",
    ),
    (
        "6. Learn",
        "After a bug stays unfixed",
        "The improver may write one note into companion/, knowledge/ or checks/. A person approves it, and it becomes the next kit version.",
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
        hit = (SIMPLE_PACK.get(rel, PACK[rel]), SIMPLE_FOLDER["knowledge"][1])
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
    "top": "The front of the kit: the table of contents (INDEX.md), a note for people (README.md) and a small settings file (profile.env).",
    "skills": "Short how-to guides: how to start, which tests to run, when a patch is ready, and the quality standard. One folder per skill, the same layout as Warp factories. Fixed: lessons cannot change them.",
    "companion": "Good habits for editing any code, whatever the project. The improver may add to it.",
    "knowledge": "Facts about Patroni: where code lives, how tests run, settings, the HA loop, replication slots, the REST API, and notes on earlier cases. The improver may add notes.",
    "checks": "Small tools that check the AI's work: nearby tests, source only, style, other places, old tests. A lesson may add or edit one.",
}


def oneline(rel: str, limit: int = 120) -> str:
    """The first sentence of a file's note, cut to one line for the file list."""
    a = about(rel)
    text = str(a.get("simple") or a.get("what", "")).strip()
    first = text.split(". ")[0].rstrip(".")
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"
