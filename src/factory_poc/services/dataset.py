"""Load the pinned dataset and split it into agent-visible tasks and the grader-only answer key."""

import json
from pathlib import Path
from typing import Any

import yaml
from datasets import load_dataset

from factory_poc.config import Settings
from factory_poc.schemas.models import Task

# Everything the agent may see is the problem statement plus what is needed to start the container.
AGENT_FIELDS = (
    "instance_id",
    "repo",
    "created_at",
    "base_commit",
    "problem_statement",
    "docker_image",
)


def load_tasks(settings: Settings) -> int:
    ds = load_dataset(
        settings.dataset_name,
        split=settings.dataset_split,
        revision=settings.dataset_revision,
    )
    rows = sorted(
        (dict(r) for r in ds if r["repo"] in settings.repos),
        key=lambda r: str(r["created_at"]),
    )
    settings.tasks_dir.mkdir(parents=True, exist_ok=True)
    settings.answer_key_dir.mkdir(parents=True, exist_ok=True)
    for r in rows:
        task = Task(**{k: str(r[k]) for k in AGENT_FIELDS})
        (settings.tasks_dir / f"{task.instance_id}.json").write_text(task.model_dump_json(indent=2))
        (settings.answer_key_dir / f"{r['instance_id']}.json").write_text(
            json.dumps(r, default=str, indent=2)
        )
    # The official evaluator reads a local jsonl; this file lives only in answer-key/.
    with (settings.answer_key_dir / "dataset.jsonl").open("w") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")
    return len(rows)


def list_task_ids(settings: Settings) -> list[str]:
    return sorted(p.stem for p in settings.tasks_dir.glob("*.json"))


def get_task(settings: Settings, task_id: str) -> Task:
    path = settings.tasks_dir / f"{task_id}.json"
    if not path.is_file():
        raise KeyError(task_id)
    task = Task.model_validate_json(path.read_text())
    return _with_experiment_fields(settings, task)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text()) if path.is_file() else {}


def _with_experiment_fields(settings: Settings, task: Task) -> Task:
    """Add preflight status, image digest and cluster placement from the experiment files, if present."""
    exp = settings.root / "experiment"
    pre = _read_json(exp / "preflight.json").get(task.instance_id)
    img = _read_json(exp / "images.json").get(task.instance_id)
    update: dict[str, Any] = {}
    if pre:
        update["preflight"] = pre["status"]
    if img:
        update["image_digest"] = img.get("digest")
    clusters_file = exp / "clusters.yaml"  # written and frozen by the clustering step (plan Step 7)
    clusters = yaml.safe_load(clusters_file.read_text()) if clusters_file.is_file() else {}
    for c in (clusters or {}).get("clusters", []):
        if task.instance_id in c["task_ids"]:
            update["cluster_id"] = c["cluster_id"]
            update["order_in_cluster"] = c["task_ids"].index(task.instance_id) + 1
    return Task.model_validate({**task.model_dump(), **update})


def read_answer_key(settings: Settings, task_id: str) -> dict[str, Any]:
    """Grader-only. Do not import this from the API routers or the agent runner."""
    return json.loads((settings.answer_key_dir / f"{task_id}.json").read_text())
