#!/usr/bin/env bash
# check.source-only: the diff may only touch the source, test and docs directories named in profile.env.
set -u
cd "${1:-/testbed}" || exit 2
. "$(dirname "$0")/_profile.sh"
allowed=$(alt $SOURCE_DIRS $TEST_DIRS $DOC_DIRS $EXTRA_DIRS)
bad=$( (git diff --name-only HEAD; git ls-files --others --exclude-standard) | sort -u \
  | grep -v -E "^($(echo "$allowed" | sed 's/|/\/|/g')/)" )
if [ -n "$bad" ]; then echo "unexpected files changed:"; echo "$bad"; exit 1; fi
echo "ok: only $(echo $SOURCE_DIRS $TEST_DIRS $DOC_DIRS $EXTRA_DIRS) touched"
