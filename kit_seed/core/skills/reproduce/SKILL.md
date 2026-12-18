---
name: reproduce
description: Reproduce the bug with a failing test and investigate every place that uses the broken value before you change source.
---
<!-- Moved to skills/<name>/SKILL.md in protocol 1.6 (Warp factory skill layout: https://docs.warp.dev/factories/factory-skills). Text unchanged. -->
# skill.reproduce: reproduce before you fix, and investigate before you decide

1. Restate the issue in one sentence: what input, what happens, what should happen.
2. Find the code path: search for the names in the issue (function, option, log message, REST path).
3. Investigate before you edit. A fix that only removes the symptom often leaves the cause or sibling cases open.
   - List every place that produces or uses the broken value: grep for the names; look at other backends, modes,
     settings sources, and Python-version or packaging variants. Run `check.siblings` after your first edit.
   - Read the function's other callers and the tests next to it. Note what each does.
   - Look for how similar code elsewhere in the repository handles the same situation, and follow that shape.
   - Check `knowledge.cases` for an earlier case in this area.
   - Prefer one shared, deterministic code path over a new fallback branch. Keep log text, ordering and defaults unchanged.
4. Write the smallest failing test in the matching `the test file for the module`, using the fixtures already
   there. Run it and confirm it fails **for the reason in the issue**, not for a typo or import error.
   Test the real behaviour, not only that your new branch is reached: also try a second pass, a repeat, or a different input.
5. Only then change source. After the change the same test must pass.
6. If you cannot reproduce in a unit test (needs a real database or cluster), say so in the verdict and
   reason from the code instead. Do not invent behavior you could not observe.
7. Take your time. Finishing within a few minutes usually means you stopped at the first plausible spot.
   Before you call it done, re-read the issue and your diff and ask: what else uses this, and what did I not check?
Never edit or delete an existing test to make it pass. Add tests; do not weaken them.
