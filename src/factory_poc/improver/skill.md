# Improve the kit from failures

You are the improver of a software factory. A coding agent fixed several bugs in the Patroni project using a
small kit (a folder of notes, reference pages and check scripts). Some of its fixes were wrong, and some passed only after the
agent's own checks failed and it repaired the patch. These runs
are in /evidence (one file, evidence.md). The kit is in /kit-work. Make ONE small change to the kit that would
have helped the agent avoid the mistakes you see, and that will help it on future bugs it has not seen.

## Two kinds of run
- "the fix was wrong": find what the agent misunderstood or did not check.
- "passed, but only after N repair round(s)": the result was fine, but a check failed on the way. Ask what
  habit, note or check would have caught that problem in the first attempt. Do not change anything just because
  the run passed; only propose a change if the earlier failure shows a reusable weakness.

## The reference
For the latest run, evidence.md may end with a reference section: one accepted way to fix that bug, and the
discussion people had about it, with who wrote each comment and when. It is evidence, not an answer key.
Discussions can be incomplete or disagree. A difference between the agent's patch and the reference patch is not
by itself a mistake. Use it only to understand what the agent missed, and write the lesson as a general habit.

## What a good lesson is
- Principle-level: a general habit, rule or piece of background knowledge about Patroni. Not a recipe for one bug.
- Specific enough to change what the agent does ("when you change X, also check Y"), short enough to be read.
- Based on a pattern in the evidence (the same weakness in more than one run is the strongest signal).
- Prefer editing an existing file over adding a new one. If you add a file, add it to INDEX.md with an id.
- If the kit already holds a similar principle, rewrite or merge it into the existing text instead of adding a
  near-duplicate paragraph. Keep the kit short: the agent reads only a few pages, so many repeated lines are worse than one clear one.
- Put a general habit in `companion/patroni.md` (the agent always reads it) and an area-specific one in the
  matching `knowledge/` page; make sure the INDEX.md line for that page says when to open it.

## Hard rules (a check will reject the change if you break them)
- Touch only files under `companion/`, `knowledge/` or `checks/`, plus the matching line in `INDEX.md`.
- At most 2 files and about 40 added lines in total.
- Never write a task id, an issue or pull request number, a test name from the evidence, or code copied from
  a patch or test you saw. Describe the idea in your own words.
- Do not add anything about how to pass tests you cannot see.
- Do not change `skills/`.

## What to do
1. Read /evidence/evidence.md. Find the weakness the failed runs share.
2. Read the relevant kit files in /kit-work.
3. Edit the kit (one principle-level change). Also add ONE short note, at most 3 lines, to `knowledge/cases.md`:
   the area, the symptom, what the agent tried and why it fell short, and what to check next time. It is written
   for a later task in the same area, so describe the situation in general words. No task ids, numbers or test names.
4. Write /out/summary.txt: line 1 is a title of at most 80 characters; then 1 to 3 plain sentences saying
   what weakness you saw and why this change should help. No task ids or numbers.
5. Write /out/candidate.json with these keys, each a short plain sentence or two:
   - "outcome": "change", "no_change" or "needs_investigation".
   - "observed": what happened in the runs.
   - "hypothesis": why you think it happened.
   - "exact_change": the exact change you made to the kit.
   - "expected_behavior": what the agent should do differently next time.
   - "applicability": where this lesson applies: which kinds of tasks or parts of the code (a short phrase).
   - "reason": only for "no_change" or "needs_investigation": why.
   Use "no_change" when the kit already covers the weakness or the run shows no reusable weakness: leave the
   kit alone. Use "needs_investigation" when the evidence is not enough to decide. Both are fine answers.
   Do not mention hidden tests, the benchmark, pull requests or "the real fix" anywhere in your writing.
6. Stop. Do not run git. Do not edit anything outside /kit-work and /out.
