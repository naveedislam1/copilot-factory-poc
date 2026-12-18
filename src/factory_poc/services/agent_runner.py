"""Run one agent inside the derived image. The answer key is never mounted: only the run dir is."""

import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from dotenv import dotenv_values

from factory_poc.config import Settings
from factory_poc.schemas.models import Arm, Configuration, RunRecord, RunStatus, Task
from factory_poc.services import images, relevance, run_store
from factory_poc.services.images import image_tag

TOKEN_ENV = {Arm.COPILOT: "COPILOT_GITHUB_TOKEN", Arm.CLAUDE_CODE: "ANTHROPIC_API_KEY"}


GRACE_SECS = 300  # after the agent's own `timeout`, time left to extract the patch before we kill it
POLL_SECS = 5
SLEEP_GAP_SECS = 30  # a poll that takes this much longer than POLL_SECS means the host slept


def _run_container(
    cmd: list[str], name: str, limit_secs: float, env: dict[str, str]
) -> tuple[subprocess.CompletedProcess[bytes] | None, float]:
    """Run the container under a WALL-CLOCK limit, kept awake with caffeinate where available.

    subprocess's own timeout and the in-container `timeout` use clocks that stop while a laptop sleeps,
    so a sleeping host can turn a 30 minute limit into hours. Returns (process, seconds slept); the
    process is None when we had to kill the container.
    """
    if shutil.which("caffeinate"):
        cmd = ["caffeinate", "-i", *cmd]
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)  # noqa: S603
    start = time.time()
    slept = 0.0
    last = start
    while True:
        try:
            out, err = proc.communicate(timeout=POLL_SECS)
            return subprocess.CompletedProcess(cmd, proc.returncode, out, err), slept
        except subprocess.TimeoutExpired:
            now = time.time()
            gap = now - last - POLL_SECS
            if gap > SLEEP_GAP_SECS:
                slept += gap
            last = now
            if now - start > limit_secs:
                subprocess.run(["docker", "kill", name], check=False, capture_output=True)
                proc.kill()
                proc.communicate()
                return None, slept


def _agent_command(settings: Settings, arm: Arm) -> str:
    if arm is Arm.COPILOT:
        return (
            f'copilot -p "$(cat /out/prompt.txt)" --model {settings.copilot_model} '
            "--allow-all-tools --no-ask-user --no-auto-update --disable-builtin-mcps "
            f"--log-dir /out/copilot-logs --log-level debug --usage-output-file /out/usage.json "
            "--share /out/session.md "
            f"--max-ai-credits {settings.max_ai_credits_per_run}"
        )
    return (
        'claude -p "$(cat /out/prompt.txt)" --model '
        f"{settings.claude_model} --dangerously-skip-permissions "
        "--output-format stream-json --verbose"
    )


def kit_commit(kit_dir: Path) -> str:
    """The commit of the kit that will be mounted. Refuses a kit with uncommitted edits (not reproducible)."""

    def git(*a: str) -> str:
        r = subprocess.run(["git", "-C", str(kit_dir), *a], capture_output=True, text=True, check=False)  # noqa: S603, S607
        if r.returncode != 0:
            raise RuntimeError(f"kit at {kit_dir} is not a git repository: {r.stderr.strip()[:200]}")
        return r.stdout.strip()

    if git("status", "--porcelain"):
        raise RuntimeError(
            f"kit at {kit_dir} has uncommitted changes; commit them so the run is reproducible"
        )
    return git("rev-parse", "HEAD")


def driver_limits(s: Settings) -> dict[str, str]:
    """The time and credit limits and the switches the frozen driver reads from its environment."""
    return {
        "DRIVER_TOTAL_SECS": str(s.agent_timeout_min * 60 - 60),
        "DRIVER_IMPLEMENT_SECS": str(int(s.factory_min_implement * 60)),
        "DRIVER_REVIEW_SECS": str(int(s.factory_min_review * 60)),
        "DRIVER_REPAIR_SECS": str(int(s.factory_min_repair * 60)),
        "DRIVER_CREDITS_TOTAL": str(s.factory_credits_total),
        "DRIVER_CREDITS_IMPLEMENT": str(s.factory_credits_implement),
        "DRIVER_CREDITS_REVIEW": str(s.factory_credits_review),
        "DRIVER_CREDITS_TESTS": str(s.factory_credits_tests),
        "DRIVER_TESTS_SECS": str(int(s.factory_min_tests * 60)),
        "DRIVER_CREDITS_REPAIR": str(s.factory_credits_repair),
        "DRIVER_MAX_REPAIRS": str(s.factory_max_repairs),
        # Since 1.4 a separate call writes tests from the issue alone before the fix (G9; blocking since 1.5).
        "DRIVER_INDEP_TESTS": "1" if s.factory_independent_tests else "0",
    }


def _factory_mounts(
    settings: Settings, task: Task, record: RunRecord, out: Path
) -> tuple[list[str], list[str]]:
    """Mounts and env for a factory run: the kit and the driver, read-only. Never the answer key."""
    commit = kit_commit(settings.kit_dir)
    if record.kit_version and record.kit_version != commit:
        raise RuntimeError(f"requested kit {record.kit_version[:10]} but the mounted kit is {commit[:10]}")
    record.kit_version = commit
    (out / "problem_statement.txt").write_text(task.problem_statement)
    # The lessons that fit this issue, found by the harness (no model), read by the agent from /out/relevant.
    taken_out = frozenset({record.removed_lesson_id} if record.removed_lesson_id else ())
    page, record.lessons_offered = relevance.relevant_page(settings, task.problem_statement, taken_out)
    (out / "relevant").mkdir(exist_ok=True)
    (out / "relevant" / "RELEVANT.md").write_text(page)
    s = settings
    env = {
        "DRIVER_REPO": s.repo_path,
        "DRIVER_BASE_COMMIT": task.base_commit, "DRIVER_MODEL": record.model, "DRIVER_KIT_VERSION": commit,
        "DRIVER_RUN_ID": record.run_id, "DRIVER_TASK_ID": record.task_id,
        "DRIVER_CLUSTER_ID": "",  # tasks are no longer grouped; the frozen driver still reads this variable
        **driver_limits(s),
    }  # fmt: skip
    mounts = ["-v", f"{s.kit_dir.resolve()}:/kit:ro", "-v", f"{s.driver_dir}:/driver:ro"]
    env_args = [a for k, v in env.items() for a in ("-e", f"{k}={v}")]
    return mounts, env_args


def run_agent(settings: Settings, task: Task, record: RunRecord) -> RunRecord:
    token_var = TOKEN_ENV[record.arm]
    # Shell environment wins; otherwise read it from the gitignored .env file.
    token = os.environ.get(token_var) or dotenv_values(settings.root / ".env").get(token_var)
    if not token:
        raise RuntimeError(f"{token_var} is not set in the environment or in .env")

    tag = image_tag(task)
    if subprocess.run(["docker", "image", "inspect", tag], capture_output=True, check=False).returncode != 0:
        raise RuntimeError(f"image {tag} not found: run `poc build-image {task.instance_id}` first")
    record.image_digest = images.require_verified_image(settings, task)

    out = run_store.run_dir(settings, record.run_id).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "prompt.txt").write_text(
        settings.prompt_wrapper.format(repo_path=settings.repo_path, problem_statement=task.problem_statement)
    )

    secs = settings.agent_timeout_min * 60
    factory = record.configuration is not Configuration.BASELINE
    mounts: list[str] = []
    env_args: list[str] = []
    if factory:
        mounts, env_args = _factory_mounts(settings, task, record, out)
        # The driver writes the merged transcript itself, so the shell must not also write to it.
        run_part = (
            f'PY=$(command -v python3 || command -v python); timeout {secs} "$PY" /driver/driver.py '
            "> /out/driver_stdout.txt 2>&1"
        )
    else:
        run_part = f"timeout {secs} {_agent_command(settings, record.arm)} > /out/transcript.txt 2>&1"
    # The patch is taken inside the container, so new files are included (git add -A). The factory
    # driver writes its own patch_raw.diff; the fallback covers a driver that died early.
    script = (
        f"cd {settings.repo_path} && {run_part}; echo $? > /out/agent_exit_code; "
        # keep the CLI's own session events (the container is thrown away); a missing folder is fine
        'cp -r "${HOME:-/root}/.copilot/session-state" /out/session-state 2>/dev/null || true; '
        "[ -f /out/patch_raw.diff ] || "
        f"(git add -A && git diff --cached {task.base_commit} --text > /out/patch_raw.diff); "
        # The container runs as root; on Linux hosts its files would be unreadable (and undeletable) for us.
        "chmod -R a+rwX /out"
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
        *(["--cpus", settings.run_cpus] if settings.run_cpus else []),
        *(["--memory", settings.run_memory] if settings.run_memory else []),
        "-e",
        token_var,  # name only: Docker copies the value from our env, it never appears in argv
        "-e",
        "COPILOT_AUTO_UPDATE=false",
        "-e",
        "IS_SANDBOX=1",
        "-e",
        "COPILOT_OTEL_FILE_EXPORTER_PATH=/out/otel.jsonl",
        "-v",
        f"{out}:/out",
        *mounts,
        *env_args,
        "-w",
        settings.repo_path,
        tag,
        "bash",
        "-lc",
        script,
    ]
    record.status = RunStatus.RUNNING
    record.started_at = datetime.now(UTC)
    run_store.save(settings, record)
    proc, slept = _run_container(cmd, name, secs + GRACE_SECS, {**os.environ, token_var: token})
    if proc is None:
        record.timed_out = True
    record.host_slept_seconds = round(slept, 1)
    record.ended_at = datetime.now(UTC)
    if proc is not None and proc.returncode != 0 and not (out / "agent_exit_code").exists():
        tail = proc.stderr.decode(errors="replace").strip()[-400:]
        raise RuntimeError(f"container did not run the agent (docker exit {proc.returncode}): {tail}")
    record.minutes = round((record.ended_at - record.started_at).total_seconds() / 60, 2)
    exit_file = out / "agent_exit_code"
    if exit_file.exists() and exit_file.read_text().strip() == "124":
        record.timed_out = True
    record.transcript_path = str(out / "transcript.txt")
    return record


def read_raw_patch(settings: Settings, run_id: str) -> str:
    p: Path = run_store.run_dir(settings, run_id) / "patch_raw.diff"
    return p.read_text() if p.is_file() else ""


QUOTA_MESSAGES = ("exceeded your monthly quota", "quota exceeded", "rate limit exceeded")
# Said only by the Copilot service when the account or organization has run out. Unlike the generic words
# above, it cannot come from the task's own text, so it counts at any point in a run, even after real work.
ACCOUNT_LIMIT_MESSAGES = (
    "exceeded your monthly quota",
    "exceeded its copilot budget",
    "contact your admin to resume usage",
)


def account_limit_reached(text: str) -> bool:
    low = text.lower()
    return any(m in low for m in ACCOUNT_LIMIT_MESSAGES)


def check_agent_started(out: Path, ai_credits: float | None, timed_out: bool) -> None:
    """Raise when the agent never did any work, so an infrastructure failure is not scored as a loss.

    Failed start = the CLI exited with an error (not 0, not the timeout code 124) AND no model call was
    billed. A run that billed credits did real work, so its exit code is left to the grader.
    """
    exit_file = out / "agent_exit_code"
    code = exit_file.read_text().strip() if exit_file.is_file() else ""
    transcript = out / "transcript.txt"
    text = transcript.read_text(errors="replace") if transcript.is_file() else ""
    if account_limit_reached(text):
        # A run cut short half way (a later repair or review call refused) is not a result either.
        raise RuntimeError(
            "Copilot quota or budget reached during the run: the result would be incomplete. "
            + " ".join(text.split())[-200:]
        )
    if (ai_credits or 0) == 0 and any(m in text.lower() for m in QUOTA_MESSAGES):
        # The CLI exits 0 and prints this. Without this check the run would be scored as a failed fix.
        raise RuntimeError(
            "Copilot quota or rate limit reached: no model call was made. " + " ".join(text.split())[:200]
        )
    if code in ("0", "124") or timed_out or (ai_credits or 0) > 0:
        return
    first = ""
    if transcript.is_file():
        first = " ".join(transcript.read_text(errors="replace").split())[:300]
    raise RuntimeError(f"agent did not start (exit {code or 'unknown'}, no model calls): {first}")
