#!/usr/bin/env bash
# check.nearby-tests: run the test file for each changed source module (and changed tests themselves).
# It ends with a short reminder block (kept to the last lines, because the output is often cut with tail).
set -u
cd "${1:-/testbed}" || exit 2
here="$(cd "$(dirname "$0")" && pwd)"
. "$here/_profile.sh"
reminder() {  # $1 = one-line result
  sib=$(bash "$here/siblings.sh" 2>/dev/null | grep '^- ' | head -4 | tr '\n' ';' | cut -c1-220)
  echo "nearby tests: $1"
  echo "other places that use what you changed: ${sib:-none found, but check callers yourself} (full list: bash /kit/checks/siblings.sh)"
  ex=$(bash "$here/existing_tests.sh" "$PWD" 2>/dev/null | grep '^- ' | head -4 | tr '\n' ';' | cut -c1-220)
  echo "existing tests that use what you changed: ${ex:-none found by name} (they must still pass unchanged: fix your source, do not rewrite them; full list: bash /kit/checks/existing_tests.sh)"
  echo "open /kit/knowledge/cases.md for earlier cases in your area, and say in your verdict which sibling paths you checked"
  echo "read /out/relevant/RELEVANT.md (earlier lessons that match your issue) and carry out their checks"
  echo "a quick fix is a warning sign: re-read the issue and your diff, and test the real behaviour, before calling it ready"
}
test_for() {  # name of a module -> a test file that looks like it
  for t in $TEST_DIRS; do
    for p in "$t/test_$1.$SOURCE_EXT" "$t/$1_test.$SOURCE_EXT" "$t/$1.test.$SOURCE_EXT"; do [ -f "$p" ] && echo "$p"; done
  done
}
files=$(git diff --name-only HEAD; git ls-files --others --exclude-standard)
targets=()
for f in $files; do
  case "$f" in *.$SOURCE_EXT) ;; *) continue;; esac
  in_tests=0; for t in $TEST_DIRS; do case "$f" in $t/*) in_tests=1;; esac; done
  if [ $in_tests -eq 1 ]; then targets+=("$f"); continue; fi
  b=$(basename "$f" ".$SOURCE_EXT")
  for t in $(test_for "$b"); do targets+=("$t"); done
  for pair in $EXTRA_TESTS; do
    prefix="${pair%%:*}"; tf="${pair#*:}"
    case "$f" in $prefix*) [ -f "$tf" ] && targets+=("$tf");; esac
  done
done
if [ ${#targets[@]} -eq 0 ]; then
  echo "no matching tests found for the changed files"
  reminder "no matching tests"
  exit 0
fi
uniq_targets=$(printf '%s\n' "${targets[@]}" | sort -u)
echo "running: $uniq_targets"
out=$($TEST_CMD $uniq_targets 2>&1); rc=$?
echo "$out"
reminder "$(echo "$out" | tail -1)"
exit $rc
