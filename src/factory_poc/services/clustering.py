"""Group the Patroni tasks into clusters (similar kinds of issue) for the clustered learning run.

The main learning run does not use these: it goes through all tasks oldest to latest. Only
`poc learn-clusters` reads the frozen file, to work through the groups one by one.

1. One AI call drafts the clusters from the issue text only (`problem_statement`). It never sees the
   answer key, the hidden tests or the real fixes.
2. A person reviews and edits the draft (moves tasks, renames clusters).
3. The result is frozen into experiment/clusters.yaml with a content hash. Clusters and the tasks in them
   are ordered oldest first, because the clustered run works through them in that order.

A frozen file is never rewritten. To change it, delete it by hand and bump the protocol version.
"""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from factory_poc.config import Settings
from factory_poc.schemas.models import Cluster, Task
from factory_poc.services import dataset

STATEMENT_CHARS = 1500  # enough to tell the kind of issue, small enough for one prompt

CLUSTER_PROMPT = (
    "Answer from the text below only. Do not use any tools and do not search.\n"
    "Below are {n} GitHub issues from the {repo} project. Group them into between 4 and 7 clusters\n"
    "of similar issues: the same area of the program or the same kind of problem.\n"
    "Every issue must be in exactly one cluster. Give each cluster a short name and a one-sentence\n"
    "description that a non-programmer can follow.\n\n"
    "{issues}\n\n"
    'Reply with only a JSON object: {{"clusters": [{{"name": "...", "description": "...", '
    '"task_ids": ["<id>", "..."]}}]}}'
)


def draft_path(settings: Settings) -> Path:
    return settings.root / "experiment" / "clusters.draft.yaml"


def frozen_path(settings: Settings) -> Path:
    return settings.root / "experiment" / "clusters.yaml"


def patroni_tasks(settings: Settings) -> list[Task]:
    """The tasks to cluster: the ones the main run goes through, oldest first. Agent-visible fields only."""
    return dataset.ordered_tasks(settings)


title = dataset.title


def build_prompt(tasks: list[Task]) -> str:
    issues = "\n\n".join(
        f"### {t.instance_id}\n{t.problem_statement.strip()[:STATEMENT_CHARS]}" for t in tasks
    )
    return CLUSTER_PROMPT.format(n=len(tasks), repo=tasks[0].repo if tasks else "", issues=issues)


def normalise(raw: list[dict[str, Any]], tasks: list[Task]) -> list[Cluster]:
    """Order tasks inside each cluster oldest first, drop empty clusters, number clusters oldest first.

    Unknown or repeated task ids are dropped (first place wins); tasks left out go to 'Unsorted'.
    """
    by_id = {t.instance_id: t for t in tasks}
    placed: set[str] = set()
    groups: list[dict[str, Any]] = []
    for g in raw:
        ids = []
        for tid in g.get("task_ids", []):
            if tid in by_id and tid not in placed:
                placed.add(tid)
                ids.append(tid)
        if ids:
            groups.append(
                {
                    "name": str(g.get("name", "")).strip() or "Unnamed",
                    "description": str(g.get("description", "")).strip(),
                    "task_ids": ids,
                }
            )
    leftover = [t.instance_id for t in tasks if t.instance_id not in placed]
    if leftover:
        groups.append(
            {
                "name": "Unsorted",
                "description": "Not placed by the draft: assign these during review.",
                "task_ids": leftover,
            }
        )
    for g in groups:
        g["task_ids"].sort(key=lambda i: (by_id[i].created_at, i))
    groups.sort(key=lambda g: (by_id[g["task_ids"][0]].created_at, g["task_ids"][0]))
    return [
        Cluster(
            cluster_id=f"c{i}", name=g["name"], description=g["description"], order=i, task_ids=g["task_ids"]
        )
        for i, g in enumerate(groups, start=1)
    ]


def parse_draft(answer: str, tasks: list[Task]) -> list[Cluster]:
    start, end = answer.find("{"), answer.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("the model's reply had no JSON object")
    try:
        data = json.loads(answer[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ValueError(f"the model's reply was not valid JSON: {exc}") from None
    clusters = data.get("clusters")
    if not isinstance(clusters, list) or not clusters:
        raise ValueError("the model's reply had no clusters")
    return normalise([c for c in clusters if isinstance(c, dict)], tasks)


def problems(clusters: list[Cluster], tasks: list[Task]) -> list[str]:
    """What stops this set of clusters from being frozen. Empty list = ready to freeze."""
    out = []
    ids = [t for c in clusters for t in c.task_ids]
    want = {t.instance_id for t in tasks}
    if set(ids) != want or len(ids) != len(want):
        out.append(
            f"every task must be in exactly one cluster ({len(set(ids) & want)} of {len(want)} placed)"
        )
    if len(clusters) < 2:
        out.append("at least 2 clusters are needed")
    if any(c.name == "Unsorted" for c in clusters):
        out.append("the 'Unsorted' cluster must be emptied: assign those tasks to a real cluster")
    return out


def content_hash(clusters: list[Cluster]) -> str:
    canon = json.dumps([c.model_dump() for c in clusters], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()


def write_draft(settings: Settings, clusters: list[Cluster], source: str, model: str | None = None) -> None:
    doc = {
        "status": "draft",
        "source": source,
        "model": model,
        "drafted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "clusters": [c.model_dump() for c in clusters],
    }
    draft_path(settings).write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))


def read_draft(settings: Settings) -> dict[str, Any] | None:
    p = draft_path(settings)
    return yaml.safe_load(p.read_text()) if p.is_file() else None


def read_frozen(settings: Settings) -> dict[str, Any] | None:
    """The frozen file with `intact` saying whether its hash still matches its content."""
    p = frozen_path(settings)
    if not p.is_file():
        return None
    doc = yaml.safe_load(p.read_text())
    clusters = [Cluster(**c) for c in doc["clusters"]]
    doc["intact"] = content_hash(clusters) == doc.get("content_sha256")
    return doc  # type: ignore[no-any-return]


def draft(settings: Settings, token: str, model: str | None = None) -> list[Cluster]:
    """Ask the model for a draft (one no-tools call in an empty container) and save it for review."""
    from factory_poc.services import validation

    if frozen_path(settings).is_file():
        raise ValueError("clusters are already frozen; a new draft would not be used")
    model = model or settings.pinned_model
    tasks = patroni_tasks(settings)
    answer = validation._ask_in_empty_container(  # noqa: SLF001 - same no-tools helper the probes use
        settings, build_prompt(tasks), model, settings.runs_dir / "_clusters" / "draft", token
    )
    clusters = parse_draft(answer, tasks)
    write_draft(settings, clusters, source="ai", model=model)
    return clusters


def save_edits(settings: Settings, raw: list[dict[str, Any]]) -> list[Cluster]:
    """Save a person's edits (moved tasks, new names) as the draft. Ordering is recomputed."""
    if frozen_path(settings).is_file():
        raise ValueError("clusters are frozen and cannot be edited")
    clusters = normalise(raw, patroni_tasks(settings))
    write_draft(settings, clusters, source="human-edited")
    return clusters


def freeze(settings: Settings) -> dict[str, Any]:
    """Freeze the current draft into clusters.yaml with a content hash. Refuses an incomplete draft."""
    if frozen_path(settings).is_file():
        raise ValueError("clusters are already frozen")
    doc = read_draft(settings)
    if doc is None:
        raise ValueError("there is no draft to freeze")
    tasks = patroni_tasks(settings)
    clusters = normalise(doc["clusters"], tasks)
    bad = problems(clusters, tasks)
    if bad:
        raise ValueError("cannot freeze: " + "; ".join(bad))
    frozen = {
        "status": "frozen",
        "frozen_on": datetime.now(UTC).isoformat(timespec="seconds"),
        "content_sha256": content_hash(clusters),
        "source": doc.get("source"),
        "clusters": [c.model_dump() for c in clusters],
    }
    frozen_path(settings).write_text(yaml.safe_dump(frozen, sort_keys=False, allow_unicode=True))
    return frozen


def frozen_doc(settings: Settings) -> dict[str, Any]:
    """The frozen clusters, checked. Raises ValueError if missing or changed after freezing."""
    doc = read_frozen(settings)
    if doc is None:
        raise ValueError("clusters are not frozen yet: freeze the groups on the Clusters page first")
    if doc.get("intact") is False:
        raise ValueError("the frozen clusters file was changed after it was frozen")
    return doc


def frozen_order(settings: Settings) -> list[Cluster]:
    """The frozen clusters, oldest group first; the tasks in each are oldest first.

    Held-out tasks are left out of their groups (the frozen file is not touched, so its hash stays valid):
    the clustered run must never run, learn from or write a group lesson from them.
    """
    doc = frozen_doc(settings)
    held = set(settings.held_out_tasks)
    groups = []
    for raw in sorted(doc["clusters"], key=lambda c: c["order"]):
        c = Cluster(**raw)
        c.task_ids = [t for t in c.task_ids if t not in held]
        if c.task_ids:
            groups.append(c)
    return groups
