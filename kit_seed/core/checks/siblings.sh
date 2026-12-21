#!/usr/bin/env bash
# check.siblings: for the names you changed, list the other files that use them, so you can decide for each
# whether it needs the same change. It only lists; it never fails.
cd "${1:-/testbed}" 2>/dev/null || exit 0
. "$(dirname "$0")/_profile.sh"
srcs=$(echo $SOURCE_DIRS); pats=(); for d in $srcs; do [ -d "$d" ] && pats+=("$d"); done
[ ${#pats[@]} -gt 0 ] || { echo "no source directory found"; exit 0; }
spec=(); for d in "${pats[@]}"; do spec+=("$d/*.$SOURCE_EXT" "$d/**/*.$SOURCE_EXT"); done
git diff -U0 -- "${spec[@]}" 2>/dev/null | grep -E '^(@@|[+-][^+-])' | sed -E 's/^@@[^@]*@@//' | grep -oE '[A-Za-z_][A-Za-z_0-9]{4,}' \
  | grep -vxE 'return|import|class|self|None|True|False|else|elif|raise|except|while|lambda|assert|yield|global|pass|from|with|continue|break|finally|function|const|this|null|undefined|public|private|static|void' \
  | sort | uniq -c | sort -rn | awk '{print $2}' | head -25 > /tmp/siblings.names
changed=$(git diff --name-only -- "${spec[@]}")
places=$(mktemp)
echo "Names you changed, and the other source files that use them:"
while read -r n; do
  files=$(grep -rlw --include="*.$SOURCE_EXT" -- "$n" "${pats[@]}" 2>/dev/null | grep -vxF "$changed" | head -6 | tr '\n' ' ')
  if [ -n "$files" ]; then
    echo "- $n: $files"
    for g in $files; do echo "$g|uses $n" >> "$places"; done
  fi
done < /tmp/siblings.names

# Files that changed in the same past commits as the files you changed: the repository's own history, which an
# engineer sees with git log. They are often the second place a fix is needed.
is_test() {
  case "$1" in test_*|*/test_*|*_test."$SOURCE_EXT") return 0;; esac
  for t in $TEST_DIRS; do case "$1" in "$t"/*) return 0;; esac; done
  return 1
}
skip_dir() { case "/$1" in */docs/*|*/features/*|*/build/*|*/typings/*) return 0;; esac; return 1; }
echo
echo "Files that usually change together with the files you changed (from this repository's own history):"
found=0
for f in $changed; do
  git log --full-diff --format='tformat:@@' --name-only -- "$f" 2>/dev/null | grep -E "\.$SOURCE_EXT\$" \
    | grep -vxF "$changed" | sort | uniq -c | awk '$1>=2 {print $1" "$2}' | sort -k1,1nr -k2,2 \
    | while read -r n g; do
        is_test "$g" && continue; skip_dir "$g" && continue; [ -f "$g" ] || continue
        echo "$g|often changed together with $f ($n past commits)"
      done | head -3 >> "$places"
done
awk -F'|' '!seen[$1]++ && /often changed together/ {print "- " $1 ": " $2}' "$places" | { grep . && found=1; } || echo "(none found)"

echo
echo "Decide for each file above: same change needed, or not and why. Open each file and look before you decide."
if [ -s "$places" ]; then
echo "Copy this into the 'Other places checked:' line of root_cause.md and fill in each decision. A file is not"
echo "'checked' until its line has (1) its name, (2) one line of code copied from it, in backticks, that uses what you"
echo "changed, and (3) a full sentence saying what that code does after your fix and whether it needs the same change:"
echo "Other places checked:"
awk -F'|' '!seen[$1]++ {print $1}' "$places" | head -10 | while read -r g; do
  echo "- $g: \`<one line copied from $g that uses what you changed>\`: <what it does after my fix; same change needed, or why not>"
done
fi
rm -f "$places"
exit 0
