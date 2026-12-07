# ruff: noqa: E501
"""Reference material for the outer loop: the reference code diff and the PR discussion of a finished task.

The rules, from the manager's document:
  - It is collected only after the task's first result is recorded. Before that, nothing here can be read.
  - It never goes into a solving session. It is kept in `reference/`, a folder no run mounts.
  - Hidden-test details and future-task answers are filtered out of the learning input. A snippet we are unsure
    about is withheld, and the list of what was withheld (the rule that fired, never the text) is kept.
  - The test patch stays with the evaluator. It is used here only to decide what to withhold.
  - A task whose reference was used for learning is development data: running it again is not an independent test.

The PR text comes from the public GitHub API (read only). When it cannot be fetched the record says so and
keeps the dataset's own reference diff and issue comments. Nothing is made up.
"""

import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import RunStatus
from factory_poc.services import dataset, guard, run_store

Fetcher = Callable[[str], Any]  # url -> parsed JSON, or raises OSError
API = "https://api.github.com"
COPY_CHARS = guard.COPY_CHARS
NOTES = (
    "Discussions can be incomplete or disagree: treat them as evidence, not as guaranteed facts.",
    "A difference from the reference patch is not by itself evidence of a mistake.",
)


class ReferenceNotAllowed(PermissionError):
    """The task has no recorded result yet, so its reference must stay hidden."""


def reference_path(settings: Settings, task_id: str) -> Path:
    return settings.reference_dir / f"{task_id}.json"


def is_scored(settings: Settings, task_id: str) -> bool:
    """True once the task has a finished, graded run. Only then may its reference be read or collected."""
    return any(
        r.task_id == task_id and r.status is RunStatus.DONE and r.resolved is not None
        for r in run_store.list_runs(settings)
    )


def _github_fetch(url: str) -> Any:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "factory-poc-reference"}
    token = os.environ.get("GITHUB_READ_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)  # noqa: S310 - fixed https API host
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
        return json.loads(resp.read().decode())


# ---------------------------------------------------------------- the leak filter


def _hidden_names(key: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for field in ("FAIL_TO_PASS", "PASS_TO_PASS"):
        for test_id in guard._as_list(key.get(field, [])):  # noqa: SLF001
            names.append(test_id)
            fn = guard._test_function(test_id)  # noqa: SLF001
            if len(fn) >= guard.MIN_TEST_NAME:
                names.append(fn)
    return names


def withhold_reason(settings: Settings, task_id: str, text: str) -> str | None:
    """The rule that fired for this snippet, or None when it may be used. Never returns the matching text."""
    key = dataset.read_answer_key(settings, task_id)
    if any(n and n in text for n in _hidden_names(key)):
        return "mentions a hidden test"
    norm = guard._norm(text)  # noqa: SLF001
    grams = guard._grams(norm)  # noqa: SLF001
    for line in guard._added_lines(str(key.get("test_patch", ""))):  # noqa: SLF001
        line = guard._norm(line)  # noqa: SLF001
        if len(line) >= COPY_CHARS and grams & guard._grams(line):  # noqa: SLF001
            return "copies the hidden test code"
    for other in dataset.list_task_ids(settings):
        if other == task_id:
            continue
        okey = dataset.read_answer_key(settings, other)
        short = other.split("__")[-1]
        if other in text or re.search(rf"(?<![\w-]){re.escape(short)}(?![\w])", text, re.IGNORECASE):
            return "names another benchmark task"
        for n in guard._numbers(okey.get("issue_numbers", ""), okey.get("pull_number", "")):  # noqa: SLF001
            if re.search(rf"(?:#|issues?/|pulls?/)\s*{n}\b", text, re.IGNORECASE):
                return "refers to another benchmark task's issue or pull request"
        for patch_field in ("patch", "test_patch"):
            for line in guard._added_lines(str(okey.get(patch_field, ""))):  # noqa: SLF001
                line = guard._norm(line)  # noqa: SLF001
                if len(line) >= COPY_CHARS and grams & guard._grams(line):  # noqa: SLF001
                    return "copies another task's fix or test"
    return None


# ---------------------------------------------------------------- collecting


def _item(
    kind: str, author: str | None, created: str | None, body: str, path: str | None = None
) -> dict[str, Any]:
    return {"kind": kind, "author": author, "created_at": created, "path": path, "body": body.strip()}


def _pr_items(
    repo: str, number: str, fetch: Fetcher
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[str]]:
    """The PR itself, its comments, and what could not be fetched."""
    problems: list[str] = []
    pr: dict[str, Any] | None = None
    items: list[dict[str, Any]] = []
    base = f"{API}/repos/{repo}"

    def get(url: str, label: str) -> Any:
        try:
            return fetch(url)
        except (OSError, ValueError, urllib.error.URLError) as exc:
            problems.append(f"{label}: {type(exc).__name__}")
            return None

    data = get(f"{base}/pulls/{number}", "pull request")
    if isinstance(data, dict):
        pr = {
            "title": data.get("title") or "",
            "description": data.get("body") or "",
            "author": (data.get("user") or {}).get("login"),
            "created_at": data.get("created_at"),
        }
    for kind, url, label in (
        ("conversation", f"{base}/issues/{number}/comments", "conversation comments"),
        ("review_summary", f"{base}/pulls/{number}/reviews", "review summaries"),
        ("inline", f"{base}/pulls/{number}/comments", "inline review comments"),
    ):
        rows = get(url, label)
        for row in rows if isinstance(rows, list) else []:
            body = row.get("body") or ""
            if body.strip():
                items.append(_item(kind, (row.get("user") or {}).get("login"),
                                   row.get("created_at") or row.get("submitted_at"), body, row.get("path")))  # fmt: skip
    return pr, items, problems


def collect(
    settings: Settings, task_id: str, fetch: Fetcher | None = None, force: bool = False
) -> dict[str, Any]:
    """Collect and filter the reference for one scored task and save it. Raises if the task is not scored yet."""
    if not is_scored(settings, task_id):
        raise ReferenceNotAllowed(f"{task_id} has no recorded result yet: its reference stays hidden")
    path = reference_path(settings, task_id)
    if path.is_file() and not force:
        return json.loads(path.read_text())  # type: ignore[no-any-return]
    key = dataset.read_answer_key(settings, task_id)
    number = str(key.get("pull_number") or "")
    withheld: list[dict[str, Any]] = []
    comments: list[dict[str, Any]] = []
    problems: list[str] = []
    pr: dict[str, Any] | None = None
    candidates: list[dict[str, Any]] = []
    for label, field in (("issue_discussion", "hints_text"),):
        text = str(key.get(field) or "").strip()
        if text:
            candidates.append(_item(label, None, None, text))
    if number:
        pr, fetched, problems = _pr_items(str(key.get("repo", "")), number, fetch or _github_fetch)
        candidates += fetched
    else:
        problems.append("the dataset has no pull request number for this task")
    if pr is not None:
        for field in ("title", "description"):
            reason = withhold_reason(settings, task_id, pr[field])
            if reason:
                withheld.append({"kind": f"pr_{field}", "author": pr["author"], "reason": reason})
                pr[field] = ""
    for item in candidates:
        reason = withhold_reason(settings, task_id, item["body"])
        if reason:
            withheld.append(
                {
                    "kind": item["kind"],
                    "author": item["author"],
                    "created_at": item["created_at"],
                    "reason": reason,
                }
            )
        else:
            comments.append(item)
    record = {
        "task_id": task_id,
        "pull_number": number or None,
        "pr_url": f"https://github.com/{key.get('repo')}/pull/{number}" if number else None,
        "collected_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "reference_diff": str(key.get("patch") or ""),  # the dataset's code patch; never the test patch
        "pr": pr,
        "comments": comments,
        "withheld": withheld,
        "unavailable": problems,
        "notes": list(NOTES),
        "used_for_learning": False,
    }
    settings.reference_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2))
    _link_into_handoffs(settings, task_id, record)
    return record


def files_of(diff: str) -> set[str]:
    """The files a unified diff touches."""
    return set(re.findall(r"^diff --git a/(\S+) b/", diff, re.MULTILINE)) or set(
        re.findall(r"^\+\+\+ b/(\S+)", diff, re.MULTILINE)
    )


def compare_patches(patch: str, reference_diff: str) -> dict[str, Any]:
    """Does a passing patch take a different approach from the reference patch? Stated as facts: which files
    each touches and how much of the added code is shared. A difference is not a mistake: it only marks the
    task for a person, and it never changes the kit."""
    mine, theirs = files_of(patch), files_of(reference_diff)
    added = {guard._norm(ln) for ln in guard._added_lines(patch) if ln.strip()}  # noqa: SLF001
    ref_added = {guard._norm(ln) for ln in guard._added_lines(reference_diff) if ln.strip()}  # noqa: SLF001
    shared = len(added & ref_added) / len(added | ref_added) if added | ref_added else 1.0
    differs = mine != theirs or shared < 0.3
    if not differs:
        text = "The patch changes the same files as the reference and much of the same code."
    elif mine != theirs:
        text = (
            f"The patch changes {', '.join(sorted(mine)) or 'no files'}; the reference changes "
            f"{', '.join(sorted(theirs)) or 'no files'}."
        )
    else:
        text = "The patch changes the same files as the reference but with mostly different code."
    return {
        "differs": differs,
        "patch_files": sorted(mine),
        "reference_files": sorted(theirs),
        "shared_added_code_pct": round(100 * shared),
        "description": text + " The tests passed, so this is recorded for review and the kit is not changed.",
    }


def note_approach(settings: Settings, run: Any, fetch: Fetcher | None = None) -> dict[str, Any] | None:
    """For a task that passed with no correction: collect its reference and record whether the passing patch
    took a different approach. Never changes the kit, never raises."""
    try:
        patch_file = run_store.run_dir(settings, run.run_id) / "patch.diff"
        if not run.resolved or not patch_file.is_file() or not patch_file.read_text().strip():
            return None
        data = collect(settings, run.task_id, fetch)
        found = compare_patches(patch_file.read_text(), data["reference_diff"])
        found["run_id"] = run.run_id
        found["patch_file"] = f"runs/{run.run_id}/patch.diff"
        data["approach"] = found
        reference_path(settings, run.task_id).write_text(json.dumps(data, indent=2))
        _link_into_handoffs(settings, run.task_id, data)
        return found
    except (ReferenceNotAllowed, KeyError, OSError, ValueError):
        return None


def summary_of(data: dict[str, Any]) -> dict[str, Any]:
    """The reference as it appears in a handoff record: links and counts, never the text."""
    return {
        "available": True,
        "file": f"reference/{data['task_id']}.json",
        "pr_url": data.get("pr_url"),
        "discussion_items": len(data.get("comments", [])),
        "withheld_items": len(data.get("withheld", [])),
        "unavailable": data.get("unavailable", []),
        "used_for_learning": data.get("used_for_learning", False),
        "approach": data.get("approach"),
    }


def _link_into_handoffs(settings: Settings, task_id: str, data: dict[str, Any]) -> None:
    """Point the task's handoff records at the reference now that it exists."""
    for r in run_store.list_runs(settings):
        p = run_store.run_dir(settings, r.run_id) / "handoff.json"
        if r.task_id == task_id and p.is_file():
            try:
                h = json.loads(p.read_text())
                h["reference"] = summary_of(data)
                p.write_text(json.dumps(h, indent=2))
            except (OSError, ValueError):
                continue


def collect_safely(settings: Settings, task_id: str, fetch: Fetcher | None = None) -> dict[str, Any] | None:
    """Collect, but never stop the learning run: a missing reference is recorded, not fatal."""
    try:
        return collect(settings, task_id, fetch)
    except (ReferenceNotAllowed, KeyError, OSError, ValueError):
        return None


def read(settings: Settings, task_id: str) -> dict[str, Any] | None:
    """The saved reference, only for a scored task. Raises for a task that has no result yet."""
    if not is_scored(settings, task_id):
        raise ReferenceNotAllowed(f"{task_id} has no recorded result yet: its reference stays hidden")
    path = reference_path(settings, task_id)
    return json.loads(path.read_text()) if path.is_file() else None


def mark_used(settings: Settings, task_id: str) -> None:
    """The reference was given to the improver: the task is development data from now on."""
    path = reference_path(settings, task_id)
    if path.is_file():
        data = json.loads(path.read_text())
        if not data.get("used_for_learning"):
            data["used_for_learning"] = True
            data["used_at"] = datetime.now(UTC).isoformat(timespec="seconds")
            path.write_text(json.dumps(data, indent=2))
            _link_into_handoffs(settings, task_id, data)


def development_tasks(settings: Settings) -> set[str]:
    """Tasks whose answer was used for learning. Re-running one is not an independent test of transfer."""
    out: set[str] = set()
    if settings.reference_dir.is_dir():
        for p in settings.reference_dir.glob("*.json"):
            try:
                if json.loads(p.read_text()).get("used_for_learning"):
                    out.add(p.stem)
            except (OSError, ValueError):
                continue
    return out


def reference_text(data: dict[str, Any]) -> str:
    """The reference as the improver reads it. Authors and times are kept: they tell a developer's reasoning
    from a reviewer's suggestion."""
    lines = [
        "Reference diff (one accepted way to fix the issue, not the only correct one):",
        data["reference_diff"] or "(none)",
    ]
    pr = data.get("pr")
    if pr:
        lines += [
            f"\nPR title: {pr['title']}",
            f"PR description (by {pr['author']}, {pr['created_at']}):",
            pr["description"] or "(empty)",
        ]
    for c in data.get("comments", []):
        where = f" on {c['path']}" if c.get("path") else ""
        lines.append(
            f"\n[{c['kind']}] {c['author'] or 'unknown'} {c['created_at'] or ''}{where}:\n{c['body']}"
        )
    if data.get("withheld"):
        lines.append(
            f"\n({len(data['withheld'])} item(s) were withheld as possible leaks of hidden tests or other tasks.)"
        )
    if data.get("unavailable"):
        lines.append("\nNot available: " + "; ".join(data["unavailable"]))
    lines += ["", *data.get("notes", [])]
    return "\n".join(lines)
