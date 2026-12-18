---
name: choose-tests
description: Pick which tests to run for a change, and when to stop looking for more.
---
<!-- Moved to skills/<name>/SKILL.md in protocol 1.6 (Warp factory skill layout: https://docs.warp.dev/factories/factory-skills). Text unchanged. -->
# skill.choose-tests: which tests to run

- Always: the test you wrote, then the whole test file of every module you edited (`check.nearby-tests` does this).
- Then the tests of direct callers: `grep -rn "<function or class you changed>" <source dir> <test dir>`.
- Run the full unit suite once at the end if time allows (the command is in `knowledge.testing`). Treat a new
  failure anywhere as yours until proven otherwise (check with `git stash`).
- Tests that need real services (a database, a cluster, a network) usually cannot run here; say so instead of trying.
- Stop looking for more tests when the changed files and their callers are green.
