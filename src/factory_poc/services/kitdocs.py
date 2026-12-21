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
    "as pass-or-fail checks.",
    "After a bug stays unfixed (the outer loop) a second AI, the improver, may add one short note to companion/, knowledge/ or "
    "checks/. If it passes the checks it is applied automatically, and the kit becomes the next version (v1, v2 ...). The skills/ folder and profile.env are "
    "never changed by it.",
]

# A short product summary for managers (the full document is docs/PRD.md). (heading, text)
PROJECT_SUMMARY = [
    (
        "What the project does",
        "It tests whether GitHub Copilot, wrapped in a factory, fixes real software bugs more often than Copilot alone. "
        "The factory gives the AI a notebook (this kit), checks its work with pass-or-fail checks and a second reviewing AI, "
        "and learns from the bugs it fails.",
    ),
    (
        "What the kit means",
        "The kit is the factory's notebook: guides, good habits, facts about the code and small checking tools. It is "
        "versioned (v0, v1 ...), every bug gets a read-only copy, and each run records which version it used.",
    ),
    (
        "How it grows",
        "When the AI fails a bug, a second AI (the improver) may write one short note. If it passes the checks it is applied automatically, and the kit "
        "becomes the next version. We then check whether later bugs are fixed more often.",
    ),
    (
        "How success is measured",
        "Only by hidden tests the AI never sees, on real bugs from the open-source project Patroni, comparing the factory "
        "with Copilot alone on the same bugs.",
    ),
    (
        "How to read this page",
        "The list on the left shows every file in the kit. Click one to read it, with a plain explanation of who uses it "
        "and when. The full product document is docs/PRD.md in the repository.",
    ),
]

# For a reader who is not a programmer: what this page is, in a few plain sentences.

# Purpose of the page, in plain words. (heading, text)
START_HERE = [
    (
        "What is the kit?",
        "Think of the folder a new engineer gets in their first week: a table of contents, how-to guides, good habits, "
        "facts about the code, and small tools that check your work. The AI agent gets this folder for every bug.",
    ),
    (
        "Why does it exist?",
        "The experiment asks one question: does giving an AI this folder help it fix more bugs than the same AI without "
        "it? The score is decided by hidden tests the AI never sees.",
    ),
    (
        "How does it grow?",
        "When the factory gets a bug wrong, a second AI (the improver) may write one short note. If it passes the checks it is applied automatically, and "
        "the folder becomes the next version. We then check whether later bugs are fixed more often.",
    ),
    (
        "What are the bugs in?",
        "A program called Patroni. It keeps a PostgreSQL database running when a server breaks. See the Patroni card below "
        "for the words that come up.",
    ),
    (
        "How to read this page",
        "The list on the left shows every file in the kit. Click one to read, on the right, what it says and a plain "
        "explanation of who uses it and when.",
    ),
]

# The two loops, step by step, in easy words. (step, what happens)
LOOPS_INTRO = (
    "The factory works in two loops. The inner loop is how it fixes one bug. The outer loop is how it learns from many "
    "bugs and improves the kit."
)
INNER_STEPS = [
    (
        "1. Plan",
        "A planner AI reads the bug report and the kit, then writes a short plan: where the fix belongs, what else "
        "must change, and which test to write. It changes no code.",
    ),
    (
        "2. Independent tests",
        "A different AI writes a few tests from the bug report alone, without seeing any fix. Only tests "
        "that fail on the old code are kept.",
    ),
    (
        "3. Implement",
        "The AI follows the plan: it writes a test that fails on the old code, fixes the cause, runs the nearby "
        "tests, and writes down the root cause.",
    ),
    (
        "4. Checks",
        "The driver program runs the checks itself: the new test fails before the fix and passes after, nearby tests "
        "pass, only code, tests and docs changed, the root cause is written, other places that use the change were named with a "
        "reason, old tests still agree, and the independent tests pass.",
    ),
    (
        "5. Review",
        "A second AI, which has not seen the work, reads the bug report, the plan, the notes and the change. It treats "
        "them as claims to verify, answers a six-point checklist and lists problems as critical, important, suggestion or nit. "
        "A critical or important problem means not approved.",
    ),
    (
        "6. Repair",
        "Only if a check fails or the reviewer objects: the AI fixes the listed problems. At most two repairs, each "
        "followed by the checks and the review again. If the same checks fail twice, it must choose a different place for the fix.",
    ),
    (
        "7. Verdict and patch",
        "The run ends with the patch and a verdict. It is called ready only if everything passed on the "
        "first attempt and the AI kept its plan. The verdict never changes the score: the hidden tests decide.",
    ),
]
CHECKS_PURPOSE = (
    "Why there are checks and a review: a patch that looks right can still be wrong, so the factory asks for proof before it "
    "calls a patch ready."
)
OUTER_STEPS = [
    (
        "1. Run the bug",
        "The bug runs through the inner loop on the current kit version (v0 at the start). The hidden tests grade it.",
    ),
    ("2. Pick what to learn from", "Bugs the factory got wrong, or fixed only after repairs."),
    (
        "3. The improver reads the evidence",
        "A second AI reads only what the agent could see: the bug report, the check results, "
        "the root cause, the reviewer's notes and the files changed. Task ids are hidden. It never sees the hidden tests or the real fix.",
    ),
    (
        "4. It writes one small lesson",
        "One short note added to companion/, knowledge/ or checks/. It cannot change the skills.",
    ),
    (
        "5. A guard checks for leaks",
        "The lesson is rejected if it contains task ids, hidden test names or text copied from the real fix.",
    ),
    (
        "6. Applied automatically",
        "A lesson that passes the checks is applied by the learning run itself and marked automatic. It can be reversed.",
    ),
    (
        "7. The next version",
        "Once applied, the kit becomes the next version (v1, v2 ...) and the next bug runs with it. Each bug is "
        "tested on a kit built from earlier bugs only, before its own lesson is written.",
    ),
]

# Words used on this page, in easy language. (term, meaning)
GLOSSARY = [
    ("Agent", "The AI that tries to fix the bug. It reads the kit and edits the code."),
    (
        "Driver",
        "A fixed program that runs the steps in order, calls the AI, and runs the checks. The AI cannot change it.",
    ),
    ("Patch", "The set of code changes the AI makes. It is what gets graded."),
    (
        "Hidden tests",
        "Tests the AI never sees. They decide whether the patch really fixed the bug. This is the score.",
    ),
    ("Reviewer", "A second AI that reads the patch with fresh eyes and answers a checklist."),
    ("Repair", "A second or third try after a check fails. At most two repairs per bug."),
    ("Skill", "A short how-to guide, such as how to prove a bug with a failing test first."),
    (
        "Lesson",
        "One short note the improver writes after a failure, so later bugs go better. It is checked by the program and applied automatically.",
    ),
    ("Improver", "The AI that writes lessons from failed runs."),
    ("Kit version (v0, v1 ...)", "v0 is the starting kit. Each applied lesson makes the next version."),
    ("Inner loop", "What happens inside one bug: plan, write tests, fix, check, review."),
    ("Outer loop", "What happens across bugs: learn from failures and update the kit."),
]


# How the kit is specific to Patroni, for people who do not write code. Shown on the Kit page.
SPECIFIC_INTRO = (
    "The kit has two layers. The first layer works for any software project. The second layer, the Patroni pack, holds "
    "only what is true for Patroni. Think of a company handbook with a general part ('how we work here') and one "
    "chapter for each team ('how the Patroni team works')."
)
# One row per part of the kit: (part, generic layer, Patroni layer, simple explanation with an example).
# Every technical word is followed by its meaning in brackets.
SPECIFIC_TABLE = [
    (
        "Names Patroni?",
        "Never. A test fails if a generic file names the repository.",
        "Always.",
        "The generic files are like a driving manual that works for any car. The Patroni files are the manual for one "
        "particular car.",
    ),
    (
        "Reused for another project?",
        "Yes, unchanged.",
        "No. Another project gets its own layer.",
        "For another project we copy core/ (the generic layer) as it is and write only a new project layer.",
    ),
    (
        "What Patroni is (knowledge/repo.md)",
        "-",
        "A Python program (a program written in the Python language) that keeps a PostgreSQL database (a popular "
        "database) running. If one database computer fails, another takes over.",
        "Example: a company has 3 database computers. Patroni decides which one is the boss and moves the job when the "
        "boss breaks.",
    ),
    (
        "HA (patroni/ha.py, knowledge/ha-loop.md)",
        "-",
        "HA (high availability: the service stays up even when a machine fails). ha.py holds the loop that decides who "
        "is the leader.",
        "Every loop_wait (a setting: the number of seconds between checks) Patroni asks: is there a leader? is it "
        "healthy? Then it picks one action.",
    ),
    (
        "Leader and replica",
        "-",
        "The leader (primary: the one copy of the database that takes writes) and replicas (live copies that follow "
        "the leader).",
        "A replica following the leader is normal. When there is no leader, an election starts.",
    ),
    (
        "Election, failover, switchover",
        "-",
        "Election (members race to become the leader when none exists). Failover (an automatic leader change after a "
        "failure). Switchover (a planned, manual leader change).",
        "Example: the leader's computer dies, the others run an election, and one becomes the new leader.",
    ),
    (
        "DCS (patroni/dcs/, skills/patroni-dcs-backends)",
        "-",
        "DCS (distributed config store: a shared notebook where all Patroni nodes write who the leader is). Backends "
        "(the different notebooks it can use): etcd, etcd3, consul, zookeeper, kubernetes, raft, exhibitor.",
        "Rule in the skill: if a bug is in the etcd code, check the other six backends for the same bug. Every "
        "tests/test_<backend>.py (the test file of one backend) must still pass.",
    ),
    (
        "Pause, failsafe, synchronous mode (skills/patroni-ha-change)",
        "-",
        "Pause (Patroni stops its automatic actions). Failsafe (the leader keeps running if the DCS is unreachable but "
        "every member still answers). Synchronous mode (a write waits for a replica to confirm it).",
        "When you change the HA code the skill says to check each of these modes, because the same code can run in all "
        "of them.",
    ),
    (
        "Replication slots (knowledge/slots.md)",
        "-",
        "A replication slot (a bookmark that makes the leader keep the data a replica still needs).",
        "Opened only for slot bugs. The page names the code, patroni/postgresql/slots.py, and its tests.",
    ),
    (
        "REST API and patronictl (knowledge/rest-api-ctl.md)",
        "-",
        "The REST API (a web address a server offers so tools and load balancers can ask its state) and patronictl "
        "(the command people type, such as list or switchover).",
        "Both have output people see, so the page says not to change it unless the issue asks.",
    ),
    (
        "Settings (knowledge/config.md, skills/patroni-new-setting)",
        "Habit: a new setting needs the code, its validation (a check that rejects a wrong value) and its "
        "documentation.",
        "Two kinds: static (set in a YAML file, a plain settings file, or in environment variables; the environment "
        "wins) and dynamic (kept in the DCS and changed with patronictl edit-config).",
        "A new setting is finished only with: the code and a default, validation (patroni/validator.py), docs in "
        "docs/, a test, and a pending_restart (a flag that says a restart is needed) check.",
    ),
    (
        "Old Python (skills/patroni-old-python)",
        "-",
        "Patroni supports Python 3.6 and later (old versions still in use).",
        "Example: do not write if (n := len(x)) > 3, because := (the walrus operator, a short way to assign inside an "
        "expression) needs Python 3.8.",
    ),
    (
        "Skills",
        "reproduce, choose-tests, ready, code-quality",
        "patroni-ha-change, patroni-dcs-backends, patroni-new-setting, patroni-old-python",
        "A skill (a short how-to-do-this-job sheet). Generic skills say how to work. Patroni skills say what to watch "
        "for in Patroni.",
    ),
    (
        "Knowledge pages",
        "cases.md (notes on earlier failed attempts; empty for now)",
        "repo, layout, testing, config, ha-loop, slots, rest-api-ctl",
        "Pages of facts. Example: layout.md says patroni/ha.py is the HA state machine (the code that decides the "
        "next action) and patroni/ctl.py holds the patronictl commands.",
    ),
    (
        "Testing facts (knowledge/testing.md)",
        "-",
        "The exact commands: pytest tests/test_ha.py -p no:cacheprovider -q (pytest: the Python test runner) and "
        "flake8 patroni tests setup.py (flake8: the style checker). Tests use mocks (fake stand-ins) such as "
        "MockPostgresql.",
        "Example: a timing-looking failure is often a missing patch of time.sleep. Add the patch, not a real delay.",
    ),
    (
        "General habits (companion/engineering.md)",
        "Match the style, do not change log text, fix the cause where it lives.",
        "-",
        "Applies to any code in any project.",
    ),
    (
        "Checks (checks/*.sh)",
        "Five small scripts: siblings (other places that use the changed names), existing_tests (old tests that cover "
        "the change), nearby_tests (tests of the changed files), source_only (nothing but code, tests and docs "
        "changed), lint (style check).",
        "profile.env (the settings file the scripts read): code folder patroni, tests folder tests, docs folder docs, "
        "test command pytest, linter flake8.",
        "The same scripts work on any project, because the project's values come from this one file.",
    ),
    (
        "Index",
        "INDEX.md, the table of contents the AI reads first. Its first lines hold the rules that matter most, and it has "
        "markers where the Patroni lines go.",
        "INDEX.knowledge.md (ten lines about the Patroni pages and skills) and INDEX.essentials.md (the short Patroni "
        "rules: old Python, the HA loop, the DCS backends, new settings).",
        "When the kit is built these lines are placed in the markers. The AI always opens the index, so the most "
        "important Patroni rules are in its first lines and do not depend on it opening more files.",
    ),
]
SPECIFIC_STEPS = [
    "Build: the program copies the generic files, then the Patroni files on top, into one folder (the kit).",
    "Merge: the Patroni rules and the ten page and skill lines go into the markers in INDEX.md (the table of contents).",
    "Save and mount: the folder is saved as version v0 and mounted read-only (the AI can read it but not change it) at "
    "/kit in the AI's workspace.",
    "The AI reads: it opens INDEX.md, whose first lines already hold the most important general and Patroni rules. It "
    "may then read the full pages (the general habits, the Patroni overview, the earlier cases and the four Patroni "
    "skills) and the page for its bug's area, such as config.md for a settings bug.",
    "The checks use the profile: each script reads profile.env, so one lint.sh (the style check) runs flake8 for "
    "Patroni and could run another linter for another project.",
    "Learning: after a bug stays unfixed the improver (a second AI that writes lessons) may add one short lesson to "
    "companion/, knowledge/ or checks/. If it passes the checks it is applied automatically and becomes the next "
    "version (v1, v2). It can be reversed. The improver cannot change skills/ or profile.env.",
]
SPECIFIC_OTHER = (
    "To use the factory on another project, add a folder for it next to the Patroni pack with its own facts, checklists "
    "and settings file. The general layer is reused as it is, so no new factory is needed."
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
        "The HA loop",
        "Every few seconds each server checks the cluster and decides one action: renew the key, follow, or run an election.",
    ),
    (
        "Synchronous replication",
        "A replica must confirm each write before it counts. Safer, but writes can wait if no replica answers.",
    ),
    ("Replication slot", "A bookmark that stops the leader throwing away data a replica still needs."),
    ("REST API", "A web address the program offers so tools and load balancers can ask a server its state."),
    ("patronictl", "The command-line tool people use to list the cluster, switch leader or edit settings."),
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
# (our item, the Warp equivalent, same or different, why)
WARP_MAP = [
    (
        "skills/<name>/SKILL.md, with a name and description at the top",
        "skills/<name>/SKILL.md, with a name and description at the top",
        "Same",
        "A layout is only a convention, so we copied it: one folder per skill is easy to add, read and review.",
    ),
    (
        "INDEX.md lists each skill",
        "Warp looks for skills/<name>/SKILL.md",
        "Different",
        "The agent reads INDEX.md first, so a skill that is not listed there is never offered to it. Warp finds skills by their "
        "folder. We could build the list from each skill's header the same way; it is not done yet.",
    ),
    (
        "skills/code-quality",
        "code-quality skill",
        "Adapted",
        "Shorter on purpose. We kept the dimensions that apply to an automated bug fix (correctness, standards, complexity, "
        "comments, tests, security). A benchmark run has no pull request description and no screen to check.",
    ),
    (
        "The reviewer's findings and severities",
        "code-review skill",
        "Adapted",
        "Warp's review is advice for a person. Here no person decides, so the reviewer's answer counts: a critical or important "
        "problem means the patch is not approved. An area it did not examine is listed, never counted as fine.",
    ),
    (
        "checks/*.sh in one folder",
        "scripts beside a skill",
        "Different",
        "Several skills share the same scripts, the driver calls them by name, and the improver may edit that folder. Moving "
        "them would mean changing the driver, which is frozen.",
    ),
    (
        "The driver and the skills are fixed; the improver may edit only companion/, knowledge/ and checks/",
        "A self-improvement agent can propose changes to prompts, skills and application code, as pull requests",
        "Different",
        "We want to show that gains come from learned knowledge. If the learner could rewrite the method itself, a better "
        "result could not be credited to learning. The improver can only add lessons.",
    ),
    (
        "The driver is frozen: its fingerprint is recorded, and a change gets a new rules version",
        "The factory definition is a set of files that can be edited",
        "Different",
        "Results from different versions of the method must never be mixed, so every change is recorded.",
    ),
    (
        "Hidden tests decide the score",
        "Scorers: AI judges that rate each run",
        "Different",
        "Hidden tests are a fact, an AI judge is an opinion. An experiment needs the fact.",
    ),
    (
        "Not used",
        "scoping questions, spec approval, duplicate-work search, UI proof",
        "Left out",
        "A benchmark run has no user to ask and no UI to show.",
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
        "INDEX.knowledge.md at the {{REPO_INDEX}} marker and its INDEX.essentials.md (the short rules at the top). Not changed "
        "by lessons.",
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
        f"The driver's check ({D}: gate_reproduce) then verifies that the new test fails before the fix and passes after.",
        "changed": "Fixed process. Lessons cannot change it (lessons.py only accepts companion/, knowledge/ and checks/).",
        "functions": ["driver.implement_prompt", "driver.gate_reproduce"],
    },
    "skills/choose-tests/SKILL.md": {
        "loop": INNER,
        "what": "Which tests to run and when to stop: your new test, the whole test file of each edited module, then direct callers.",
        "used": f"Opened by the agent when it picks tests. The driver runs the nearby tests itself ({D}: measure).",
        "changed": "Fixed process. Not changed by lessons.",
        "functions": ["driver.measure"],
    },
    "skills/ready/SKILL.md": {
        "loop": INNER,
        "what": "The rule for calling a patch ready, and what to write in the verdict.",
        "used": f"The agent reads it before it says ready. The driver does not trust it: the verdict comes from the checks and the "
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
    "skills/patroni-ha-change/SKILL.md": {
        "loop": INNER,
        "what": "Patroni only. What to check when a change touches the HA loop: which branch of the cycle, the other modes (pause, "
        "failsafe, synchronous, manual failover), the returned strings the tests assert on, and both roles.",
        "used": "Listed in INDEX.md from the Patroni pack. The agent reads it before changing ha.py, election or failover code.",
        "changed": "Fixed process, written by hand. Lessons cannot change skills/.",
        "functions": ["kitseed.build"],
    },
    "skills/patroni-dcs-backends/SKILL.md": {
        "loop": INNER,
        "what": "Patroni only. A change to the DCS interface or one backend needs the same look at every backend and its test file.",
        "used": "Listed in INDEX.md from the Patroni pack. The agent reads it before changing a DCS backend.",
        "changed": "Fixed process, written by hand. Lessons cannot change skills/.",
        "functions": ["kitseed.build"],
    },
    "skills/patroni-new-setting/SKILL.md": {
        "loop": INNER,
        "what": "Patroni only. A setting needs the code, its default, validation, documentation and a test of its path.",
        "used": "Listed in INDEX.md from the Patroni pack. The agent reads it before adding or changing a setting.",
        "changed": "Fixed process, written by hand. Lessons cannot change skills/.",
        "functions": ["kitseed.build"],
    },
    "skills/patroni-old-python/SKILL.md": {
        "loop": INNER,
        "what": "Patroni only. Patroni supports old Python versions, so newer syntax and library calls must not be used.",
        "used": "Listed in INDEX.md from the Patroni pack. The agent reads it before using new Python features in patroni/.",
        "changed": "Fixed process, written by hand. Lessons cannot change skills/.",
        "functions": ["kitseed.build"],
    },
    "companion/engineering.md": {
        "loop": BOTH,
        "what": "General habits for editing any repository: match the style, add tests next to similar ones, fix the cause "
        "where it lives, no new dependencies.",
        "used": "Inner loop: the agent reads it every time (marked ALWAYS in INDEX.md).",
        "changed": f"Outer loop: the improver adds general habits here ({L}: propose, _misplaced keeps general lessons in companion/). "
        f"Applied by {L}: approve.",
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
        "used": f"The agent runs it. The driver also runs it as a check ({D}: kit_check, measure).",
        "changed": "Outer loop: a lesson may edit or add scripts in checks/.",
        "functions": ["driver.kit_check", "driver.measure"],
    },
    "checks/source_only.sh": {
        "loop": INNER,
        "what": "Fails if the diff touches anything except source, tests and docs.",
        "used": f"The agent runs it. The driver runs it as a check ({D}: kit_check, measure).",
        "changed": "Outer loop: a lesson may edit it.",
        "functions": ["driver.kit_check", "driver.measure"],
    },
    "checks/lint.sh": {
        "loop": INNER,
        "what": "Runs the repository's linter on the changed files.",
        "used": f"The agent runs it. The driver runs it as a check that is advisory and never blocks ({D}: measure).",
        "changed": "Outer loop: a lesson may edit it.",
        "functions": ["driver.kit_check", "driver.measure"],
    },
    "checks/siblings.sh": {
        "loop": INNER,
        "what": "Lists other files that use the names you changed and the files that usually changed in the same past commits "
        "(from the repository's own history), then prints a skeleton for the 'Other places checked:' line: file, one quoted "
        "line of code, one sentence. It only lists; it never fails.",
        "used": f"Run by the agent only. The driver's check ({D}: gate_siblings) does not run it: it checks that root_cause.md has an "
        "'Other places checked:' line that names the other places.",
        "changed": "Outer loop: a lesson may edit it.",
        "functions": ["driver.gate_siblings"],
    },
    "checks/existing_tests.sh": {
        "loop": INNER,
        "what": "Lists the existing tests that already use the functions you changed. They must still pass unchanged.",
        "used": f"Run by the agent only. The driver's check ({D}: gate_existing_tests) separately runs the original versions of "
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
        "used": "Run by the agent; the driver runs some scripts itself as checks (driver.kit_check).",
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
        "4. Checks",
        "While fixing one bug",
        "The driver runs the pass-or-fail checks itself. A failed check sends the AI back for a repair, up to twice.",
    ),
    (
        "5. Review",
        "While fixing one bug",
        "A second AI reads the patch and approves it or lists problems. The kit is not used here.",
    ),
    (
        "6. Learn",
        "After a bug stays unfixed",
        "The improver may write one note into companion/, knowledge/ or checks/. If it passes the checks it is applied automatically, and it becomes the next kit version.",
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
        "Step 3 Implement (checked in step 4)",
    ),
    "skills/choose-tests/SKILL.md": (
        "Which tests to run so you do not run too few or too many.",
        "Step 3 Implement (the driver runs them in step 4)",
    ),
    "skills/ready/SKILL.md": (
        "When you may say the patch is ready.",
        "Step 3 Implement, just before finishing",
    ),
    "skills/code-quality/SKILL.md": (
        "The standard your change is judged against, and the severities a reviewer uses.",
        "Step 3 Implement and step 5 Review",
    ),
    "skills/patroni-ha-change/SKILL.md": (
        "Patroni only: a checklist for changing the code that decides who is the leader.",
        "Step 3 Implement, when the bug is in the HA loop",
    ),
    "skills/patroni-dcs-backends/SKILL.md": (
        "Patroni only: if you change one shared-store backend, check all the others.",
        "Step 3 Implement, when the bug is in a shared-store backend",
    ),
    "skills/patroni-new-setting/SKILL.md": (
        "Patroni only: a new setting needs its code, its check, its documentation and a test.",
        "Step 3 Implement, when the bug is about a setting",
    ),
    "skills/patroni-old-python/SKILL.md": (
        "Patroni only: use only Python features that old versions have.",
        "Step 3 Implement, whenever code under patroni/ changes",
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
        "Step 3 (agent runs it) and step 4 (the driver runs it too)",
    ),
    "checks/source_only.sh": (
        "Fails if you touched something other than source, tests or docs.",
        "Step 3 (agent) and step 4 (the driver too)",
    ),
    "checks/lint.sh": (
        "Runs the code style checker on your changes. It only warns.",
        "Step 3 (agent) and step 4 (the driver too, advice only)",
    ),
    "checks/siblings.sh": (
        "Lists other files that use the same names, and files that usually change together with yours (from git history), "
        "with a ready skeleton for the notes, so you do not fix only one of several places.",
        "Step 3 Implement (the driver reads the notes the agent wrote)",
    ),
    "checks/existing_tests.sh": (
        "Lists the old tests that cover the code you changed. They must keep passing.",
        "Step 3 Implement (the driver runs the old tests in step 4)",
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
        "Step 3 Implement and step 4 Checks. Step 6 Learn may add or edit one",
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
