---
name: code-quality
description: The standard a change is held to. The author writes to it and the reviewer judges against it.
---
# skill.code-quality: the standard a change is held to

<!-- Layout (one folder per skill, SKILL.md with name and description) and the dimensions and severities below
follow Warp's factory skills (https://docs.warp.dev/factories/factory-skills) and its default-blueprint
code-quality and code-review skills (https://github.com/warpdotdev/warp-factory-examples). Adapted for an
automated bug-fix run: there is no user to ask and no UI proof. Read by the agent and by the reviewer
(driver.review_prompt). Not changed by lessons. -->

The repository's own conventions come first: its lint settings, its neighbouring code and any contributing guide.
Where this page and the repository disagree, the repository wins.

Judge a change on these dimensions. If you did not look at one, say so; never call it clean.

1. **Correctness**: edge cases, error paths, every caller and parallel implementation of what changed.
2. **Standards**: repository style, naming, log text, defaults and ordering left as they were. Lint stays clean.
3. **Complexity**: the smallest change that fixes the cause. No dead code, no debug output, no setup that only
   exists to try the change by hand, no new public names the issue does not ask for.
4. **Comments**: add only what the code does not say. A stale or restating comment is a defect.
5. **Tests**: a bug fix has a test that fails for the issue's reason before the fix and passes after. It checks
   real behaviour at the outermost function, not only that your new branch is reached. No test-only hooks in
   production code. An existing test is changed only when it asserts exactly the behaviour the issue calls wrong.
6. **Security**: no secrets, no unchecked input, no widened permissions.

Severity, used by the reviewer: `critical` (wrong behaviour, data loss, security, failing tests), `important`
(a gap in correctness or tests that a maintainer would send back), `suggestion` (worth doing, not blocking),
`nit` (only with a concrete correction).
