# Sourced by the checks. Reads the repository profile (profile.env, next to INDEX.md) and sets defaults.
KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -f "$KIT_DIR/profile.env" ] && . "$KIT_DIR/profile.env"
SOURCE_DIRS="${SOURCE_DIRS:-src lib app}"        # directories whose files may change
TEST_DIRS="${TEST_DIRS:-tests test}"              # directories with tests
DOC_DIRS="${DOC_DIRS:-docs}"                      # documentation directories
EXTRA_DIRS="${EXTRA_DIRS:-}"                      # other directories the diff may touch
TEST_CMD="${TEST_CMD:-pytest -p no:cacheprovider -q -x}"
LINT_CMD="${LINT_CMD:-}"                          # empty: lint is skipped
SOURCE_EXT="${SOURCE_EXT:-py}"
# PREFIX:TESTFILE pairs: a change under PREFIX also runs TESTFILE
EXTRA_TESTS="${EXTRA_TESTS:-}"
alt() { echo "$*" | tr ' ' '\n' | sed '/^$/d' | paste -sd'|' -; }
