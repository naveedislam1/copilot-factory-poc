#!/usr/bin/env bash
# Practice run of the first N learning tasks (default 3) on the CURRENT kit, to try a driver change.
# Stage learning_dev: nothing here counts toward a result or shows in the main reports. No lessons are written.
# Afterwards it prints, per task: the result, the gates, the repair rounds, and whether the planner opened /kit.
set -euo pipefail
cd "$(dirname "$0")/.."
N="${1:-3}"
export PATH="$HOME/.local/bin:$PWD/.venv/bin:$PATH" POC_UI_USER= POC_UI_PASSWORD= N
if pgrep -f "poc learn" >/dev/null; then echo "a learn job is running: stop it first"; exit 1; fi
if docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^poc-'; then echo "a run container is active: stop"; exit 1; fi
echo "code: $(git log --oneline -1)"
python - <<'PY'
import json, os
from factory_poc.config import get_settings
from factory_poc.services import dataset, kitstore, orchestrator, run_store

s = get_settings()
n = int(os.environ["N"])
print("protocol", s.root.joinpath("experiment/protocol.yaml").read_text().split('protocol_version: "')[1][:3])
print("kit head", kitstore.head_commit(s)[:8], flush=True)
tasks = [t.instance_id for t in dataset.ordered_tasks(s)][:n]
rows = []
for i, tid in enumerate(tasks, 1):
    rec = orchestrator._start_run(s, tid, True)
    print("started", i, tid, rec.run_id, rec.configuration.value, rec.stage.value, flush=True)
    fin = orchestrator._wait_for(s, rec.run_id, 10)
    print("done", i, tid.split("-")[-1], fin.status.value, "resolved", fin.resolved, "ready", fin.ready,
          "credits", round((fin.usage.ai_credits if fin.usage else 0) or 0, 1), "err", fin.error, flush=True)
    rows.append((tid, fin.run_id, fin.resolved))
print()
print("task  resolved  repairs  first_failed  G7  G8  planner_kit_mentions  planner_knowledge_pages")
for tid, rid, res in rows:
    d = s.runs_dir / rid
    ev = {}
    try:
        ev = json.loads((d / "evidence.json").read_text())
    except Exception:
        pass
    g = ev.get("gates", {})
    plan = d / "scratch" / "plan.transcript.txt"
    text = plan.read_text(errors="replace") if plan.is_file() else ""
    pages = sorted({p for p in __import__("re").findall(r"/kit/knowledge/[a-z-]+\.md", text)})
    print(tid.split("-")[-1], res, ev.get("repair_rounds"), ev.get("first_failed_gate"),
          g.get("G7", {}).get("status"), g.get("G8", {}).get("status"),
          text.count("/kit/") if text else "no-plan-transcript", ",".join(pages) or "-")
print("DONE")
PY
