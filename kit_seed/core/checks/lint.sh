#!/usr/bin/env bash
# check.lint: the repository's linter (LINT_CMD in profile.env) on changed source files. Advisory only.
set -u
cd "${1:-/testbed}" || exit 2
. "$(dirname "$0")/_profile.sh"
[ -n "$LINT_CMD" ] || { echo "no linter configured; skipping"; exit 0; }
files=$( (git diff --name-only HEAD; git ls-files --others --exclude-standard) | grep -E "\.($SOURCE_EXT)$" | sort -u)
[ -n "$files" ] || { echo "no source files changed"; exit 0; }
command -v "${LINT_CMD%% *}" >/dev/null || { echo "${LINT_CMD%% *} not installed; skipping"; exit 0; }
$LINT_CMD $files
