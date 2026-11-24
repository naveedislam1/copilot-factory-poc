"""Build the derived agent image (task image + Node + pinned CLIs, git history stripped) and check it."""

import json
import subprocess
from pathlib import Path

from factory_poc.config import Settings
from factory_poc.schemas.models import Task
from factory_poc.services import jsonlock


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


# --- image records: a run may only use an image with a passing isolation check on file -------------


def _records_path(settings: Settings) -> Path:
    return settings.root / "experiment" / "images.json"


def load_records(settings: Settings) -> dict[str, dict[str, object]]:
    p = _records_path(settings)
    try:
        return json.loads(p.read_text()) if p.is_file() else {}
    except ValueError:  # truncated by a full disk: treat as no records, so no image counts as verified
        return {}


def image_digest(tag: str) -> str:
    return subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", tag],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def record_image(settings: Settings, task: Task) -> dict[str, object]:
    """Run the isolation check and store digest + result for this task's image."""
    check = verify_isolation(settings, task)
    rec = {"tag": image_tag(task), "digest": image_digest(image_tag(task)), **check}
    jsonlock.update(_records_path(settings), lambda records: records.__setitem__(task.instance_id, rec))
    return rec


def require_verified_image(settings: Settings, task: Task) -> str:
    """Return the image digest, or raise when there is no passing record or the image has changed."""
    rec = load_records(settings).get(task.instance_id)
    if not rec or not rec.get("ok"):
        raise RuntimeError(
            f"no passing isolation record for {image_tag(task)}: run `poc verify-image {task.instance_id}`"
        )
    digest = image_digest(image_tag(task))
    if digest != rec["digest"]:
        raise RuntimeError(f"{image_tag(task)} changed since it was verified: re-run `poc verify-image`")
    return digest
