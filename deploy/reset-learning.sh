#!/usr/bin/env bash
# Archive every learning-track run, the lessons and the kit, then start a new kit at v0.
# Copilot baseline runs, preflight results and the dataset are NOT touched.
# Default is a dry run that only lists what would move. Run with --do to archive and reset.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PWD/.venv/bin:$PATH" POC_UI_USER= POC_UI_PASSWORD=
DO=0; [ "${1:-}" = "--do" ] && DO=1
A="archive/learning-run-$(date +%Y%m%d)"
if pgrep -f "poc learn" >/dev/null; then echo "a learn job is running: stop it first"; exit 1; fi
if docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^poc-'; then echo "a run container is active: stop"; exit 1; fi
export A DO
python3 - <<'PY'
import glob, json, os, shutil
A, do = os.environ["A"], os.environ["DO"] == "1"
LEARNING = ("learning_factory", "factory")
moved, kept = [], 0
for d in sorted(glob.glob("runs/2026*")):
    try:
        r = json.load(open(d + "/record.json"))
    except Exception:
        kept += 1
        continue
    if r.get("configuration") in LEARNING:
        moved.append(d)
    else:
        kept += 1
print(f"learning runs to archive: {len(moved)}; other runs left in place: {kept}")
for d in moved:
    print("  ", os.path.basename(d))
if do:
    os.makedirs(A + "/runs", exist_ok=True)
    for d in moved:
        shutil.move(d, A + "/runs/" + os.path.basename(d))
PY
echo "lessons: $(ls experiment/lessons 2>/dev/null | wc -l) files; kit: $(git -C kit describe --tags --abbrev=0 2>/dev/null || echo none)"
if [ "$DO" != 1 ]; then echo "dry run: nothing moved. Run again with --do."; exit 0; fi
[ -d runs/_lessons ] && mv runs/_lessons "$A/runs_lessons" || true
mv experiment/lessons "$A/experiment_lessons"; mkdir -p experiment/lessons
mv kit "$A/kit"
poc kit-init --repo patroni
python3 - <<'PY'
import glob, json
n = 0
for f in glob.glob("reference/*.json"):
    d = json.load(open(f))
    if d.get("used_for_learning") or d.get("used_at"):
        d["used_for_learning"] = False; d["used_at"] = None
        json.dump(d, open(f, "w"), indent=2); n += 1
print("reference flags reset:", n)
PY
tar czf "$A.tgz" "$A"
echo "backup: $A (folder) and $A.tgz ($(du -h "$A.tgz" | cut -f1))"
echo "new kit: $(git -C kit log --oneline | head -1); tags: $(git -C kit tag | tr '\n' ' ')"
