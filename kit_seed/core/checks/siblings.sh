#!/usr/bin/env bash
# check.siblings: for the names you changed, list the other files that use them, so you can decide for each
# whether it needs the same change. It only lists; it never fails.
cd /testbed 2>/dev/null || exit 0
. "$(dirname "$0")/_profile.sh"
srcs=$(echo $SOURCE_DIRS); pats=(); for d in $srcs; do [ -d "$d" ] && pats+=("$d"); done
[ ${#pats[@]} -gt 0 ] || { echo "no source directory found"; exit 0; }
spec=(); for d in "${pats[@]}"; do spec+=("$d/*.$SOURCE_EXT" "$d/**/*.$SOURCE_EXT"); done
git diff -U0 -- "${spec[@]}" 2>/dev/null | grep -E '^(@@|[+-][^+-])' | sed -E 's/^@@[^@]*@@//' | grep -oE '[A-Za-z_][A-Za-z_0-9]{4,}' \
  | grep -vxE 'return|import|class|self|None|True|False|else|elif|raise|except|while|lambda|assert|yield|global|pass|from|with|continue|break|finally|function|const|this|null|undefined|public|private|static|void' \
  | sort | uniq -c | sort -rn | awk '{print $2}' | head -25 > /tmp/siblings.names
changed=$(git diff --name-only -- "${spec[@]}")
echo "Names you changed, and the other source files that use them:"
while read -r n; do
  files=$(grep -rlw --include="*.$SOURCE_EXT" -- "$n" "${pats[@]}" 2>/dev/null | grep -vxF "$changed" | head -6 | tr '\n' ' ')
  [ -n "$files" ] && echo "- $n: $files"
done < /tmp/siblings.names
echo "Decide for each file above: same change needed, or not and why."
exit 0
