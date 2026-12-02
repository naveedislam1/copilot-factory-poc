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

## What a good lesson is
- Principle-level: a general habit, rule or piece of background knowledge about Patroni. Not a recipe for one bug.
- Specific enough to change what the agent does ("when you change X, also check Y"), short enough to be read.
- Based on a pattern in the evidence (the same weakness in more than one run is the strongest signal).
- Prefer editing an existing file over adding a new one. If you add a file, add it to INDEX.md with an id.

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
3. Edit the kit (one principle-level change).
4. Write /out/summary.txt: line 1 is a title of at most 80 characters; then 1 to 3 plain sentences saying
   what weakness you saw and why this change should help. No task ids or numbers.
5. Stop. Do not run git. Do not edit anything outside /kit-work and /out.
