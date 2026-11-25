"""Read-only views the UI needs: task table, readiness, experiment status, kit contents, host facts.

Nothing here reads the answer key directly; scoring numbers come from `validation`, which does."""

import json
import os
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from factory_poc.config import Settings
from factory_poc.schemas.models import RunStatus
from factory_poc.services import control, dataset, images, jobs, probes, run_store, validation


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text()) if path.is_file() else None
    except (OSError, ValueError):
        return None


def preflight_records(settings: Settings) -> dict[str, Any]:
    return _json(settings.root / "experiment" / "preflight.json") or {}


FOCUS_REPO = "patroni/patroni"  # the POC measures Patroni only; other loaded repos are hidden in the UI


def tasks_overview(settings: Settings) -> list[dict[str, Any]]:
    model = settings.pinned_model
    recs = images.load_records(settings)
    pre = preflight_records(settings)
    runs = run_store.list_runs(settings)
    busy = {(j.kind, j.arg) for j in jobs.list_jobs(settings) if j.status == "running"}
    any_all = any(k == "preflight-all" for k, _ in busy)
    rows = []
    for tid in dataset.list_task_ids(settings):
        task = dataset.get_task(settings, tid)
        if task.repo != FOCUS_REPO:
            continue
        mine = [r for r in runs if r.task_id == tid and r.model == model]
        counted = [
            r for r in mine if r.status is RunStatus.DONE and not r.excluded and r.resolved is not None
        ]
        active = [r for r in mine if r.status in control.ACTIVE]
        rows.append(
            {
                "id": tid,
                "repo": task.repo,
                "created_at": task.created_at,
                "image": "ok" if recs.get(tid, {}).get("ok") else ("bad" if tid in recs else "none"),
                "preflight": pre.get(tid, {}).get("status", "none"),
                "preflight_running": any_all or ("preflight", tid) in busy,
                "runs": len(counted),
                "resolved": sum(1 for r in counted if r.resolved),
                "active": active[0].run_id if active else None,
                "last": mine[0].run_id if mine else None,
            }
        )
    return rows


def readiness(settings: Settings) -> list[dict[str, Any]]:
    rows = tasks_overview(settings)
    pat = rows
    n = len(pat)
    img = sum(1 for r in pat if r["image"] == "ok")
    pre_ok = sum(1 for r in pat if r["preflight"] in ("ok", "flaky"))
    cov = validation.coverage(settings, settings.pinned_model)
    full = sum(1 for r in pat if cov.get(r["id"], 0) >= validation.REPS_REQUIRED)
    kit = kit_info(settings)
    return [
        {"name": "Patroni tasks loaded", "done": n, "of": 21, "ok": n == 21},
        {"name": "Patroni images built and verified", "done": img, "of": n, "ok": n > 0 and img == n},
        {
            "name": "Grader preflight (gold passes, no-op fails)",
            "done": pre_ok,
            "of": n,
            "ok": n > 0 and pre_ok == n,
        },
        {"name": "Baseline: 2 counted runs per task", "done": full, "of": n, "ok": n > 0 and full == n},
        {"name": "Copilot token configured", "done": int(token_set()), "of": 1, "ok": token_set()},
        {"name": "Kit present", "done": int(kit["present"]), "of": 1, "ok": kit["present"]},
    ]


def token_set() -> bool:
    from factory_poc.config import get_settings

    s = get_settings()
    return bool(
        os.environ.get("COPILOT_GITHUB_TOKEN") or dotenv_values(s.root / ".env").get("COPILOT_GITHUB_TOKEN")
    )


def experiment(settings: Settings) -> dict[str, Any]:
    model = settings.pinned_model
    rate = validation.resolve_rate(settings, model)
    missing = validation.missing_runs(settings, model)
    cd = _json(settings.root / "reports" / "validation-probes-cd.json") or []
    ab = _json(settings.root / "reports" / "validation-probes-ab.json") or []
    return {
        "model": model,
        "rate": rate,
        "missing": missing,
        "missing_total": sum(missing.values()),
        "decision": probes.decide(rate["rate"], None),
        "probes_c": probes.summarize_flags(cd, "c_flagged"),
        "probes_d": probes.summarize_flags(cd, "d_flagged"),
        "probes_cd_n": len(cd),
        "probe_a": probes.summarize_flags(ab, "a_hit"),
        "probe_b_file": probes.summarize_flags(ab, "b_file_hit"),
        "probe_b_fn": probes.summarize_flags(ab, "b_function_hit"),
        "probes_ab_n": len(ab),
        "cd": cd,
        "ab": ab,
    }


def excluded_runs(settings: Settings) -> list[Any]:
    return [r for r in run_store.list_runs(settings) if r.excluded]


def protocol_text(settings: Settings) -> str:
    p = settings.root / "experiment" / "protocol.yaml"
    return p.read_text() if p.is_file() else ""


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    return out.stdout.strip() if out.returncode == 0 else ""


def kit_info(settings: Settings) -> dict[str, Any]:
    d = settings.kit_dir
    if not (d / "INDEX.md").is_file():
        return {"present": False, "dir": str(d), "files": {}, "version": "", "commit": "", "loaded": {}}
    files: dict[str, list[str]] = {"skills": [], "companion": [], "knowledge": [], "checks": [], "top": []}
    for p in sorted(d.rglob("*")):
        if p.is_file() and ".git" not in p.relative_to(d).parts:
            rel = p.relative_to(d).as_posix()
            top = rel.split("/")[0]
            files[top if "/" in rel and top in files else "top"].append(rel)
    loaded: Counter[str] = Counter()
    for r in run_store.list_runs(settings):
        loaded.update(r.kit_items_loaded)
    return {
        "present": True,
        "dir": str(d),
        "files": files,
        "version": _git(d, "describe", "--tags", "--always", "--dirty"),
        "commit": _git(d, "rev-parse", "--short", "HEAD"),
        "loaded": dict(loaded),
    }


def kit_file(settings: Settings, rel: str) -> str:
    base = settings.kit_dir.resolve()
    target = (base / rel).resolve()
    if base not in target.parents or ".git" in target.relative_to(base).parts or not target.is_file():
        raise KeyError(rel)
    return target.read_text(errors="replace")


def system_info(settings: Settings) -> dict[str, Any]:
    host = settings.root / "experiment" / "host-spec.txt"
    du = shutil.disk_usage(settings.root)
    docker = subprocess.run(
        ["docker", "--version"], capture_output=True, text=True, check=False
    ).stdout.strip()
    return {
        "host_spec": host.read_text() if host.is_file() else "",
        "docker": docker or "docker not found",
        "disk_free_gb": round(du.free / 1e9),
        "disk_total_gb": round(du.total / 1e9),
        "poc_commit": _git(settings.root, "rev-parse", "--short", "HEAD"),
        "poc_branch": _git(settings.root, "rev-parse", "--abbrev-ref", "HEAD"),
        "pinned_model": settings.pinned_model,
        "env_model": settings.copilot_model,
        "workers": settings.workers,
        "cpus": settings.run_cpus or "no limit",
        "memory": settings.run_memory or "no limit",
        "timeout": settings.agent_timeout_min,
        "max_credits": settings.max_ai_credits_per_run,
        "usd_per_credit": settings.usd_per_credit,
        "cli_version": settings.copilot_cli_version,
        "token_set": token_set(),
    }
