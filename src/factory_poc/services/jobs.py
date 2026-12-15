"""Setup and measurement steps started from the UI. Each runs the same `poc` command a person would type,
as a child process, with its output captured to jobs/<id>/log.txt. Only the commands listed here can run."""

import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from factory_poc.config import Settings

# kind -> (poc arguments, needs a task id, one-line description shown in the UI)
KINDS: dict[str, tuple[list[str], bool, str]] = {
    "load-tasks": (
        ["load-tasks"],
        False,
        "Download the pinned dataset into tasks/ (answer key stays separate)",
    ),
    "build-all": (
        ["build-all", "--repo", "patroni/patroni"],
        False,
        "Build the agent image for every Patroni task (slow; skips images that exist)",
    ),
    "build-image": (["build-image"], True, "Build the agent image for one task"),
    "record-images": (["record-images"], False, "Verify isolation and record digests of every built image"),
    "verify-image": (["verify-image"], True, "Verify isolation and record the digest for one image"),
    "preflight-all": (
        ["preflight-all", "--parallel", "2"],
        False,
        "Grader check on all Patroni tasks: gold passes, no-op fails (about 4.5 min per task)",
    ),
    "preflight": (["preflight"], True, "Grader check on one task"),
    "run-held-out": (
        ["run-held-out"],
        False,
        "After learning has finished: run each held-out task once on the final kit",
    ),
    "validation-status": (
        ["validation-status"],
        False,
        "Recompute baseline rate, probes C/D and the decision",
    ),
    "cluster-draft": (
        ["cluster-draft"],
        False,
        "Group the tasks with one AI call that reads only the issue texts (a few Copilot credits)",
    ),
    "learn-clusters": (
        ["learn-clusters"],
        False,
        "Learning factory, clustered: group by group, own kit and lessons, apart from the main run",
    ),
    "learn-practice": (
        ["learn", "--practice"],
        False,
        "Learning factory, practice: oldest task first, nothing counts (uses Copilot credits)",
    ),
    "learn-practice-select": (
        ["learn", "--practice", "--only"],
        True,
        "Learning factory, practice, on the tasks you ticked: oldest first, a lesson after each wrong fix, "
        "nothing counts (uses Copilot credits)",
    ),
    "learn": (
        ["learn"],
        False,
        "Learning factory, real: all tasks oldest to latest, counted (uses Copilot credits)",
    ),
    "removal-checks": (
        ["removal-checks", "--run"],
        False,
        "Rerun gained tasks on a kit without one lesson, to see if the lesson caused the gain (uses credits)",
    ),
    "probe-ab": (["probe-ab"], True, "Memorization probes A and B for one task (uses Copilot credits)"),
}

_lock = threading.Lock()


class Job(BaseModel):
    job_id: str
    kind: str
    arg: str | None = None
    status: str = "running"  # running | done | failed | stopped | interrupted
    pid: int | None = None
    started_at: datetime
    ended_at: datetime | None = None
    returncode: int | None = None
    description: str = ""


def _dir(settings: Settings, job_id: str) -> Path:
    return settings.jobs_dir / job_id


def _save(settings: Settings, job: Job) -> None:
    d = _dir(settings, job.job_id)
    d.mkdir(parents=True, exist_ok=True)
    with _lock:
        (d / "job.json").write_text(job.model_dump_json(indent=2))


def load(settings: Settings, job_id: str) -> Job:
    p = _dir(settings, job_id) / "job.json"
    if not p.is_file():
        raise KeyError(job_id)
    return Job.model_validate_json(p.read_text())


def list_jobs(settings: Settings) -> list[Job]:
    jobs = [Job.model_validate_json(p.read_text()) for p in settings.jobs_dir.glob("*/job.json")]
    return sorted(jobs, key=lambda j: j.started_at, reverse=True)


def log_tail(settings: Settings, job_id: str, limit: int = 30000) -> str:
    p = _dir(settings, job_id) / "log.txt"
    return p.read_text(errors="replace")[-limit:] if p.is_file() else ""


def is_running(job: Job) -> bool:
    if job.status != "running" or job.pid is None:
        return False
    try:
        os.kill(job.pid, 0)
    except OSError:
        return False
    return True


def start(settings: Settings, kind: str, arg: str | None = None) -> Job:
    if kind not in KINDS:
        raise ValueError(f"unknown job kind {kind!r}")
    args, needs_arg, description = KINDS[kind]
    if needs_arg and not arg:
        raise ValueError(f"{kind} needs a task id")
    allowed = "_-.," if kind == "learn-practice-select" else "_-."  # this kind takes a list of task ids
    if arg and not all(c.isalnum() or c in allowed for c in arg):
        raise ValueError("invalid task id")
    for j in list_jobs(settings):
        if j.kind == kind and j.arg == arg and is_running(j):
            raise ValueError(f"{kind} {arg or ''} is already running ({j.job_id})")
        if kind.startswith("learn") and j.kind.startswith("learn") and is_running(j):
            # one learning run at a time: they share the Copilot budget and the one machine
            raise ValueError(f"{j.kind} is already running ({j.job_id}); wait for it to stop first")
    tag = (
        hashlib.sha256(arg.encode()).hexdigest()[:8] if arg and "," in arg else arg
    )  # a list is too long for a name
    job_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + f"-{kind}" + (f"-{tag}" if tag else "")
    job = Job(job_id=job_id, kind=kind, arg=arg, started_at=datetime.now(UTC), description=description)
    d = _dir(settings, job_id)
    d.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-c", "from factory_poc.cli import app; app()", *args, *([arg] if arg else [])]
    log = open(d / "log.txt", "wb")  # noqa: SIM115 - handed to the child process
    proc = subprocess.Popen(
        cmd, cwd=settings.root, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
    )
    job.pid = proc.pid
    _save(settings, job)

    def waiter() -> None:
        rc = proc.wait()
        log.close()
        cur = load(settings, job_id)
        cur.returncode = rc
        cur.ended_at = datetime.now(UTC)
        if cur.status == "running":
            cur.status = "done" if rc == 0 else "failed"
        _save(settings, cur)

    threading.Thread(target=waiter, daemon=True).start()
    return job


def stop(settings: Settings, job_id: str) -> Job:
    job = load(settings, job_id)
    if is_running(job) and job.pid:
        job.status = "stopped"
        _save(settings, job)
        os.killpg(job.pid, signal.SIGTERM)
    return load(settings, job_id)


def mark_interrupted(settings: Settings) -> int:
    """After a restart, jobs that were running but whose process is gone are marked interrupted."""
    n = 0
    for j in list_jobs(settings):
        if j.status == "running" and not is_running(j):
            j.status = "interrupted"
            j.ended_at = j.ended_at or datetime.now(UTC)
            _save(settings, j)
            n += 1
    return n


def as_dict(job: Job) -> dict[str, object]:
    return json.loads(job.model_dump_json())
