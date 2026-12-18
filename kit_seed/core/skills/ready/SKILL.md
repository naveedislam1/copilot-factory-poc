---
name: ready
description: The rule for calling a patch ready, and what to write in verdict.json.
---
<!-- Moved to skills/<name>/SKILL.md in protocol 1.6 (Warp factory skill layout: https://docs.warp.dev/factories/factory-skills). Text unchanged. -->
# skill.ready: when a patch is ready

Ready means all of these are true:
- A test that failed for the issue's reason now passes, and it tests the real behaviour (not only a mock of the new branch).
- Every test in the files you edited, and in their direct callers, passes.
- You ran `check.siblings` and decided, for each other place that uses the changed names, whether it needs the same change.
- You ran `check.existing-tests`; an existing test that asserts exactly the behaviour the issue calls wrong is updated and named on an `Existing tests changed:` line; every other existing test that uses what you changed passes unchanged (a failing one means fix the source).
- The diff touches only source, tests, and docs if behavior changed (`check.source-only` tells you).
- You read your own diff once from the top and removed debug output and unrelated edits.
- You can state the root cause in one or two sentences.

Not ready: anything above is false or unknown. Say which one, and why you stopped. Do not claim ready
without evidence. If a reviewer or a check names a gap you did not close, it is not ready.

Write `verdict.json` in the scratch folder: `{"ready": true|false, "reason": "<one or two sentences>"}`.
In the reason, name the sibling paths you checked and what you decided, and say what you did not verify.
