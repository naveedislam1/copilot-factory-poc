"""Run one agent inside the derived image. The answer key is never mounted: only the run dir is."""

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from factory_poc.config import Settings
from factory_poc.schemas.models import Arm, RunRecord, RunStatus, Task
from factory_poc.services import run_store
from factory_poc.services.images import image_tag

TOKEN_ENV = {Arm.COPILOT: "COPILOT_GITHUB_TOKEN", Arm.CLAUDE_CODE: "ANTHROPIC_API_KEY"}


def _agent_command(settings: Settings, arm: Arm) -> str:
    if arm is Arm.COPILOT:
        return (
            f'copilot -p "$(cat /out/prompt.txt)" --model {settings.copilot_model} '
            "--allow-all-tools --no-ask-user --no-auto-update --disable-builtin-mcps "
            "--log-dir /out/copilot-logs --log-level debug"
        )
    return (
        'claude -p "$(cat /out/prompt.txt)" --model '
        f"{settings.claude_model} --dangerously-skip-permissions "
        "--output-format stream-json --verbose"
    )


def run_agent(settings: Settings, task: Task, record: RunRecord) -> RunRecord:
    token_var = TOKEN_ENV[record.arm]
    if not os.environ.get(token_var):
        raise RuntimeError(f"{token_var} is not set in the environment")

    out = run_store.run_dir(settings, record.run_id).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "prompt.txt").write_text(
        settings.prompt_wrapper.format(problem_statement=task.problem_statement)
    )

    secs = settings.agent_timeout_min * 60
    # The patch is taken inside the container, so new files are included (git add -A).
    script = (
        f"cd /testbed && timeout {secs} {_agent_command(settings, record.arm)} "
        "> /out/transcript.txt 2>&1; echo $? > /out/agent_exit_code; "
        f"git add -A && git diff --cached {task.base_commit} --text > /out/patch_raw.diff"
    )
    name = f"poc-{record.run_id}".replace("_", "-")
    cmd = [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--platform",
        settings.docker_platform,
        "-e",
        token_var,  # name only: Docker copies the value from our env, it never appears in argv
        "-e",
        "COPILOT_AUTO_UPDATE=false",
        "-e",
        "IS_SANDBOX=1",
        "-v",
        f"{out}:/out",
        "-w",
        "/testbed",
        image_tag(task),
        "bash",
        "-lc",
        script,
    ]
    record.status = RunStatus.RUNNING
    record.started_at = datetime.now(UTC)
    run_store.save(settings, record)
    try:
        subprocess.run(cmd, timeout=secs + 300, check=False, capture_output=True)
    except subprocess.TimeoutExpired:
        record.timed_out = True
        subprocess.run(["docker", "kill", name], check=False, capture_output=True)
    record.ended_at = datetime.now(UTC)
    record.minutes = round((record.ended_at - record.started_at).total_seconds() / 60, 2)
    exit_file = out / "agent_exit_code"
    if exit_file.exists() and exit_file.read_text().strip() == "124":
        record.timed_out = True
    record.transcript_path = str(out / "transcript.txt")
    return record


def read_raw_patch(settings: Settings, run_id: str) -> str:
    p: Path = run_store.run_dir(settings, run_id) / "patch_raw.diff"
    return p.read_text() if p.is_file() else ""
