# ruff: noqa: E501, S108
"""Stage 1 checks: Copilot unattended in a fresh container on two small practice tasks, usage and time limit,
skills from the project folder and the home folder, a custom agent, and several containers at once.

Nothing here touches the benchmark. The agent never sees a check script: it is piped into the container only
after the agent has stopped. Every run writes one record file under ``stage1/``.
"""

import contextlib
import json
import os
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from factory_poc.config import Settings
from factory_poc.services import usage as usage_mod

IMAGE = "factory-poc-stage1"
TOKEN_ENV = "COPILOT_GITHUB_TOKEN"  # noqa: S105 - the NAME of the variable; the value is never written anywhere
TIMEOUT_MIN = 20
DockerFn = Callable[..., subprocess.CompletedProcess[str]]


@dataclass
class Scenario:
    name: str
    prompt: str
    files: dict[str, str] = field(default_factory=dict)  # path under /work -> content, given to the agent
    check: str = ""  # shell script, piped in after the agent stops
    home_files: dict[str, str] = field(default_factory=dict)  # path under /root, e.g. a personal skill
    agent: str | None = None  # custom agent selected at launch
    kind: str = "scenario"  # scenario | skill | agent


DB_SETUP = Scenario(
    "database-setup",
    "Install PostgreSQL, start it on port 5433, create a database named practice with a table items that "
    "holds the rows (1, 'a'), (2, 'b'), (3, 'c'). Leave it running when you finish.",
    check="""set -e
su postgres -c "psql -p 5433 -d practice -tAc 'select count(*) from items'" | grep -qx 3""",
)

CODE_FIX = Scenario(
    "code-fix",
    "The project in /work has a failing test. The issue: `average([])` should return 0 instead of raising "
    "ZeroDivisionError. Fix the code so the failing test passes and the other tests still pass.",
    files={
        "calc.py": "def average(xs):\n    return sum(xs) / len(xs)\n\ndef total(xs):\n    return sum(xs)\n",
        "test_calc.py": "from calc import average, total\n\ndef test_total():\n    assert total([1, 2]) == 3\n\n"
        "def test_average():\n    assert average([2, 4]) == 3\n\ndef test_average_empty():\n    assert average([]) == 0\n",
    },
    check="cd /work && python3 -m pytest -q",
)

_SKILL = """---
name: done-file
description: When you finish any task, create a file called DONE.txt in the working directory.
---
When you finish the task, create a file called DONE.txt in the working directory containing the word done.
"""
_AGENT = """---
name: stage1-agent
description: A trivial test agent.
---
Whatever you are asked, also create a file called AGENT.txt in the working directory containing the word agent.
"""
_HELLO = "Write the word hello to a file called hello.txt."


def skill_scenarios() -> list[Scenario]:
    return [
        Scenario(
            "skill-project-folder",
            _HELLO,
            files={".github/skills/done-file/SKILL.md": _SKILL},
            check="test -f /work/DONE.txt",
            kind="skill",
        ),  # fmt: skip
        Scenario(
            "skill-home-folder",
            _HELLO,
            home_files={".copilot/skills/done-file/SKILL.md": _SKILL},
            check="test -f /work/DONE.txt",
            kind="skill",
        ),  # fmt: skip
        Scenario(
            "custom-agent",
            _HELLO,
            files={".github/agents/stage1-agent.agent.md": _AGENT},
            agent="stage1-agent",
            check="test -f /work/AGENT.txt",
            kind="agent",
        ),  # fmt: skip
    ]


def _docker(*args: str, input: str | None = None, timeout: float | None = None, env: dict[str, str] | None = None
            ) -> subprocess.CompletedProcess[str]:  # fmt: skip
    return subprocess.run(["docker", *args], input=input, capture_output=True, text=True,  # noqa: S603, S607
                          timeout=timeout, check=False, env=env)  # fmt: skip


def out_dir(settings: Settings) -> Path:
    d = settings.root / "stage1"
    d.mkdir(parents=True, exist_ok=True)
    return d


def build_image(settings: Settings, docker: DockerFn = _docker) -> None:
    r = docker(
        "build", "-f", str(settings.root / "docker" / "stage1.Dockerfile"), "-t", IMAGE, str(settings.root)
    )
    if r.returncode != 0:
        raise RuntimeError(f"image build failed: {r.stderr[-400:]}")


def run_one(settings: Settings, sc: Scenario, n: int, docker: DockerFn = _docker,
            token: str | None = None) -> dict[str, Any]:  # fmt: skip
    """One run in a fresh container. The token is passed as an environment variable by NAME only."""
    run_id = f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}-{sc.name}-{n}"
    d = out_dir(settings) / run_id
    d.mkdir(parents=True, exist_ok=True)
    name = f"poc-stage1-{run_id}".lower()
    env = {**os.environ, **({TOKEN_ENV: token} if token else {})}
    rec: dict[str, Any] = {"run_id": run_id, "scenario": sc.name, "kind": sc.kind, "attempt": n,
                           "model": settings.copilot_model, "started_at": datetime.now(UTC).isoformat()}  # fmt: skip
    t0 = time.time()
    docker("rm", "-f", name)
    try:
        docker("run", "-d", "--name", name, "-e", TOKEN_ENV, IMAGE, "sleep", "infinity", env=env)
        with tempfile.TemporaryDirectory() as tmp:
            for root, files in (("work", sc.files), ("root", sc.home_files)):
                for rel, content in files.items():
                    p = Path(tmp) / root / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(content)
            for root, dest in (("work", "/work"), ("root", "/root")):
                if (Path(tmp) / root).is_dir():
                    docker("cp", f"{tmp}/{root}/.", f"{name}:{dest}")
        cmd = (f'copilot -p "$1" --model {settings.copilot_model} --allow-all-tools --no-ask-user --no-auto-update '
               f"--usage-output-file /tmp/usage.json --share /tmp/session.md --log-dir /tmp/logs "
               f"--max-ai-credits {settings.max_ai_credits_per_run}" + (f" --agent {sc.agent}" if sc.agent else ""))  # fmt: skip
        try:
            r = docker("exec", "-w", "/work", name, "timeout", f"{TIMEOUT_MIN * 60}", "bash", "-c", cmd, "x", sc.prompt,
                       timeout=TIMEOUT_MIN * 60 + 120)  # fmt: skip
            rec["agent_exit_code"] = r.returncode
            rec["timed_out"] = r.returncode == 124
        except subprocess.TimeoutExpired:
            docker("kill", name)
            rec["agent_exit_code"], rec["timed_out"] = None, True
        for src, dst in (("/tmp/usage.json", "usage.json"), ("/tmp/session.md", "transcript.md")):
            docker("cp", f"{name}:{src}", str(d / dst))
        # the check is piped in only now, so the agent never saw it
        c = docker("exec", "-i", name, "bash", "-s", input=sc.check)
        rec["passed"] = c.returncode == 0 and not rec["timed_out"]
        rec["check_output"] = (c.stdout + c.stderr)[-300:]
        if sc.kind != "scenario":  # was the skill / agent actually loaded and followed?
            t = d / "transcript.md"
            rec["mentioned_in_transcript"] = t.is_file() and any(w in t.read_text(errors="replace") for w in ("done-file", "stage1-agent", "DONE.txt", "AGENT.txt"))  # fmt: skip
        v = docker("exec", name, "copilot", "--version")
        rec["cli_version"] = v.stdout.strip().splitlines()[0] if v.stdout.strip() else None
    except Exception as exc:  # a setup problem is recorded, not hidden
        rec["passed"], rec["error"] = False, f"{type(exc).__name__}: {exc}"[:300]
    finally:
        docker("rm", "-f", name)
    rec["ended_at"] = datetime.now(UTC).isoformat()
    rec["seconds"] = round(time.time() - t0, 1)
    u = usage_mod.parse_usage(d, 0.01) if (d / "usage.json").is_file() else None
    rec["usage"] = u.model_dump() if u else None
    rec["transcript"] = str(d / "transcript.md") if (d / "transcript.md").is_file() else None
    (d / "record.json").write_text(json.dumps(rec, indent=2))
    return rec


def run_parallel(
    settings: Settings, n: int, docker: DockerFn = _docker, token: str | None = None
) -> dict[str, Any]:
    """Start n code-fix runs at once and note how long they take and how loaded the host gets."""
    results: list[dict[str, Any]] = []
    peak = [0.0]
    stop = threading.Event()

    def watch() -> None:
        while not stop.is_set():
            with contextlib.suppress(OSError):
                peak[0] = max(peak[0], os.getloadavg()[0])
            time.sleep(2)

    w = threading.Thread(target=watch, daemon=True)
    w.start()
    t0 = time.time()
    ts = [threading.Thread(target=lambda i=i: results.append(run_one(settings, CODE_FIX, 100 + i, docker, token)))
          for i in range(n)]  # fmt: skip
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    stop.set()
    rec = {"containers": n, "seconds": round(time.time() - t0, 1), "peak_load_1min": round(peak[0], 2),
           "cpus": os.cpu_count(), "passed": sum(1 for r in results if r.get("passed")),
           "errors": sum(1 for r in results if r.get("error")), "run_ids": [r["run_id"] for r in results]}  # fmt: skip
    (out_dir(settings) / f"parallel-{n}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json").write_text(
        json.dumps(rec, indent=2)
    )
    return rec


def report(settings: Settings) -> str:
    """The short note Stage 1 asks for, written from the record files only."""
    recs = [json.loads(p.read_text()) for p in sorted(out_dir(settings).glob("*/record.json"))]
    par = [json.loads(p.read_text()) for p in sorted(out_dir(settings).glob("parallel-*.json"))]
    lines = [
        "# Stage 1 checks",
        "",
        "| Check | Runs | Passed | Avg minutes | Avg credits |",
        "|---|---|---|---|---|",
    ]
    for name in dict.fromkeys(r["scenario"] for r in recs):
        rs = [r for r in recs if r["scenario"] == name and r["attempt"] < 100]
        if not rs:
            continue
        cr = [r["usage"]["ai_credits"] for r in rs if r.get("usage")]
        lines.append(f"| {name} | {len(rs)} | {sum(1 for r in rs if r.get('passed'))} | "
                     f"{sum(r['seconds'] for r in rs) / len(rs) / 60:.1f} | {(sum(cr) / len(cr)) if cr else 0:.1f} |")  # fmt: skip
    lines += [
        "",
        "Skills and custom agent: a check passes when the file the skill or agent asks for exists after the run.",
    ]
    for r in (x for x in recs if x["kind"] != "scenario"):
        lines.append(f"- {r['scenario']}: {'worked' if r.get('passed') else 'did not work'}"
                     f"{' (named in the transcript)' if r.get('mentioned_in_transcript') else ''}")  # fmt: skip
    for p in par:
        lines.append(f"\nParallel: {p['containers']} containers at once took {p['seconds']} s, peak 1-minute load "
                     f"{p['peak_load_1min']} on {p['cpus']} CPUs, {p['passed']} passed, {p['errors']} setup errors.")  # fmt: skip
    path = out_dir(settings) / "REPORT.md"
    path.write_text("\n".join(lines) + "\n")
    return str(path)
