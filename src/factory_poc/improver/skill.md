# Improve the kit from failures

You are the improver of a software factory. A coding agent fixed several bugs in a software repository using a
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
by itself a mistake. Use it only to understand what the agent missed. Write what you learn as knowledge about how
this code base works, or as a general habit when it would hold in any repository (see below).

## Lessons that already exist
/evidence/existing_lessons.md lists approved lessons that look like these failures. Read it before you write.
- If one already covers the weakness and the runs show the agent still failed it, that lesson was too weak or
  too hidden: strengthen THAT lesson's text in place (make the trigger clearer, the checks more concrete). Do not
  add a second lesson about the same thing.
- If one already covers it and the runs do not show the weakness again, answer "no_change".
- If two existing lessons overlap, merge them into one instead of adding a third.
- Add a new lesson only for a weakness none of them covers.

## What a good lesson is
- Principle-level: a general habit, rule or piece of background knowledge. Not a recipe for one bug.
- Carried out, not only described: say WHEN it applies (a trigger in the words of an issue) and the concrete
  things to inspect, in order ("find every caller; compare the sibling implementations; check the deadline").
- Specific enough to change what the agent does ("when you change X, also check Y"), short enough to be read.
- Based on a pattern in the evidence (the same weakness in more than one run is the strongest signal).
- Prefer editing an existing file over adding a new one. If you add a file, add it to INDEX.md with an id.
- If the kit already holds a similar principle, rewrite or merge it into the existing text instead of adding a
  near-duplicate paragraph. Keep the kit short: the agent reads only a few pages, so many repeated lines are worse than one clear one.
- Decide first whether the lesson is GENERAL (true in any repository: a habit about investigating, testing,
  compatibility, logging, retries, interfaces) or REPO (true only here: how this code base is laid out or behaves).
  A general lesson goes in `companion/engineering.md` and must not name this repository's files, classes or
  tools. A repo lesson goes in the matching `knowledge/` page; make sure the INDEX.md line for that page says
  when to open it. A check rejects a general lesson written under `knowledge/` and a repo lesson written under
  `companion/`.
- First look for a FAILURE CLASS. Most misses in this kind of work are one of these, and a lesson about the class
  carries over to bugs you have not seen, because it says how to look, not what the answer was:
  1. the fix sits at one caller, backend or symptom instead of the lowest shared place that produces or decodes
     the wrong value (and the parallel implementations, such as two backends or two protocol versions, were not
     all handled);
  2. an existing test was rewritten to agree with the change instead of the source being fixed, or the new test
     only exercises the author's own new branch with everything around it mocked;
  3. the agent changed more than the issue needed (new parameters, new output handling, a redesign) instead of
     reusing the code path, log level and format the neighbouring code already uses;
  4. the cause was a guess: the agent never reproduced the failure condition itself, only a mocked call.
  If the evidence shows one of these, write the lesson as a GENERAL habit with a concrete procedure ("list the
  definitions of the same name in other modules; list the callers; decide each in writing"; "run the original
  version of an edited test; if it fails, change the source"). Say in the trigger when it applies.
- Otherwise prefer a REPO lesson when the miss came from not knowing how THIS code base works: which module owns a
  behaviour, which helper everything goes through, which invariant other code relies on. A repo lesson may name
  the repository's modules, functions, classes and conventions (never a task id, issue or pull request number,
  test name from the evidence, or copied code). Write its trigger with the words an issue about that area
  would use, because that is how it is matched to a later issue.
- Never write a lesson about log text, exception class names, return-value shapes or other details that neither the
  issue nor the code states: the agent cannot learn those from a lesson.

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
   - "generality": "general" or "repo" (see above); it decides which folder the change must be in.
   - "trigger": when the lesson applies, written like the start of an issue ("a fix about expired sessions").
   - "required_checks": a list of 2 to 6 short, concrete things to inspect or do, in order.
   - "regression_tests": which tests to add or run for it (one sentence; may be empty only for "no_change").
   - "reason": only for "no_change" or "needs_investigation": why.
   Use "no_change" when the kit already covers the weakness or the run shows no reusable weakness: leave the
   kit alone. Use "needs_investigation" when the evidence is not enough to decide. Both are fine answers.
   Do not mention hidden tests, the benchmark, pull requests or "the real fix" anywhere in your writing.
6. Stop. Do not run git. Do not edit anything outside /kit-work and /out.
