#!/usr/bin/env bash
# check.existing-tests: for the functions and classes you changed, list the EXISTING tests that already use them.
# A change of behaviour usually means those tests must be updated to the new behaviour (a new test next to them
# is not enough). It only lists; it never fails.
cd "${1:-/testbed}" 2>/dev/null || exit 0
. "$(dirname "$0")/_profile.sh"
srcs=""; for d in $SOURCE_DIRS; do [ -d "$d" ] && srcs="$srcs $d"; done
tests=""; for d in $TEST_DIRS; do [ -d "$d" ] && tests="$tests $d"; done
[ -n "$srcs" ] && [ -n "$tests" ] || { echo "no source or test directory found"; exit 0; }
spec=(); for d in $srcs; do spec+=("$d/*.$SOURCE_EXT" "$d/**/*.$SOURCE_EXT"); done
# the definitions you touched: the function or class named in each hunk header, and any def/class line changed
names=$(git diff -U0 -- "${spec[@]}" 2>/dev/null \
  | grep -E '^(@@|[+-][[:space:]]*(async[[:space:]]+)?(def|class|function|func|fn)[[:space:]])' \
  | sed -E 's/^@@[^@]*@@[[:space:]]*//; s/^[+-][[:space:]]*//' \
  | grep -oE '(def|class|function|func|fn)[[:space:]]+[A-Za-z_][A-Za-z_0-9]*' \
  | awk '{print $2}' | grep -vE '^(__init__|__new__|__repr__|__str__)$' | sort -u | head -20)
echo "Existing tests that use the functions or classes you changed:"
found=0
for n in $names; do
  hits=$(grep -rlw --include="*.$SOURCE_EXT" -- "$n" $tests 2>/dev/null | head -4 | tr '\n' ' ')
  [ -n "$hits" ] && { echo "- $n: $hits"; found=1; }
done
[ $found -eq 1 ] || echo "(none found by name: look in $TEST_DIRS for tests of the behaviour you changed)"
echo "For each test above: does it assert the OLD behaviour? Update it to the new behaviour, or extend it, and run it."
echo "Prefer changing the existing test that covers the behaviour over only adding a new one beside it."
exit 0
