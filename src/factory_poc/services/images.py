"""Build the derived agent image (task image + Node + pinned CLIs, git history stripped) and check it."""

import subprocess

from factory_poc.config import Settings
from factory_poc.schemas.models import Task


def image_tag(task: Task) -> str:
    return f"poc-agent/{task.instance_id.lower()}:v1"


def build_image(settings: Settings, task: Task, claude_version: str = "") -> str:
    tag = image_tag(task)
    cmd = [
        "docker",
        "build",
        "--platform",
        settings.docker_platform,
        "-f",
        str(settings.root / "docker" / "agent.Dockerfile"),
        "--build-arg",
        f"BASE={task.docker_image}",
        "--build-arg",
        f"COPILOT_VERSION={settings.copilot_cli_version}",
        "--build-arg",
        f"CLAUDE_VERSION={claude_version}",
        "--build-arg",
        f"BASE_COMMIT={task.base_commit}",
        "-t",
        tag,
        str(settings.root / "docker"),
    ]
    subprocess.run(cmd, check=True)
    return tag


def verify_isolation(settings: Settings, task: Task) -> dict[str, object]:
    """No history past the base commit, no remotes, no tags, a single branch."""
    script = (
        "cd /testbed && echo head=$(git rev-parse HEAD) && "
        "echo all_top=$(git log --all --format=%H | head -1) && "
        "echo n_all=$(git rev-list --all --count) && echo n_head=$(git rev-list HEAD --count) && "
        "echo remotes=$(git remote | wc -l) && echo tags=$(git tag | wc -l) && "
        "echo refs=$(git for-each-ref --format=%\\(refname\\) | tr '\\n' ',')"
    )
    out = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--platform",
            settings.docker_platform,
            image_tag(task),
            "bash",
            "-lc",
            script,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    kv = dict(line.split("=", 1) for line in out.strip().splitlines() if "=" in line)
    ok = (
        kv.get("head") == task.base_commit
        and kv.get("all_top") == task.base_commit
        and kv.get("n_all") == kv.get("n_head")
        and kv.get("remotes") == "0"
        and kv.get("tags") == "0"
    )
    return {"ok": ok, **kv}
