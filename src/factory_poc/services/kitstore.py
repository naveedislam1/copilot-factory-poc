"""Git operations on the kit repository. The live kit folder stays clean and on main.

A lesson is prepared in a separate worktree on its own branch, so a factory run mounting the live kit never
sees a half-made change. Approving a lesson fast-forwards main to the branch and tags the next version.
"""

import re
import subprocess
from pathlib import Path

from factory_poc.config import Settings

IDENTITY = [
    "-c",
    "user.name=factory-improver",
    "-c",
    "user.email=improver@factory.invalid",
    "-c",
    "safe.directory=*",
]
LESSON_FOLDERS = ("companion", "knowledge", "checks")


class KitError(RuntimeError):
    pass


def kit_dir(settings: Settings) -> Path:
    return settings.kit_dir


def init_track(settings: Settings) -> None:
    """Make this track's kit if missing: a clone of the main kit cut back to v0, with no later history.

    The clustered run starts from the same v0 as the main run and then grows on its own. Nothing is shared
    afterwards (no remote, no later commits or tags), so a lesson in one kit never reaches the other.
    """
    dest = kit_dir(settings)
    if (dest / ".git").exists() or settings.kit_override:
        return
    main = settings.for_track("main").kit_dir
    try:
        v0 = git(main, "rev-parse", "v0^{commit}").strip()
    except KitError:
        v0 = git(main, "rev-list", "--max-parents=0", "HEAD").split()[0]
    git(dest.parent, "clone", "-q", "--no-hardlinks", str(main), str(dest))
    git(dest, "checkout", "-q", "-B", "main", v0)
    for tag in git(dest, "tag").split():
        git(dest, "tag", "-d", tag)
    git(dest, "tag", "v0", v0)
    git(dest, "remote", "remove", "origin")
    git(dest, "reflog", "expire", "--expire=now", "--all")
    git(dest, "gc", "-q", "--prune=now")


def git(repo: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", *IDENTITY, "-C", str(repo), *args], capture_output=True, text=True, check=False
    )
    if check and proc.returncode != 0:
        raise KitError(f"git {' '.join(args)} failed: {(proc.stderr or proc.stdout).strip()[:300]}")
    return proc.stdout


def current_branch(settings: Settings) -> str:
    return git(kit_dir(settings), "branch", "--show-current").strip()


def is_clean(settings: Settings) -> bool:
    return git(kit_dir(settings), "status", "--porcelain").strip() == ""


def next_version(settings: Settings) -> str:
    nums = [
        int(m.group(1)) for t in git(kit_dir(settings), "tag").split() if (m := re.fullmatch(r"v(\d+)", t))
    ]
    return f"v{max(nums, default=-1) + 1}"


def head_commit(settings: Settings) -> str:
    return git(kit_dir(settings), "rev-parse", "HEAD").strip()


def version_label(settings: Settings, commit: str | None = None) -> str:
    """A short readable name for a kit commit: its version tag (v0, v1, ...), else the first 7 characters.

    With no commit, the live kit's head. Never raises: a missing kit gives "kit".
    """
    try:
        commit = commit or head_commit(settings)
        tags = git(kit_dir(settings), "tag", "--points-at", commit, check=False).split()
    except (KitError, OSError):
        return (commit or "kit")[:7]
    versions = sorted((t for t in tags if re.fullmatch(r"v\d+", t)), key=lambda t: int(t[1:]))
    return versions[-1] if versions else commit[:7]


def start_branch(settings: Settings, branch: str, work: Path) -> None:
    """Create `branch` from main in a fresh worktree at `work`."""
    if not is_clean(settings) or current_branch(settings) != "main":
        raise KitError("the live kit must be clean and on main before a lesson is prepared")
    git(kit_dir(settings), "worktree", "add", "-b", branch, str(work), "main")


def changed_files(work: Path) -> list[str]:
    git(work, "add", "-A")
    return [ln for ln in git(work, "diff", "--cached", "--name-only").splitlines() if ln]


def added_text(work: Path) -> str:
    """The lines a lesson adds (staged diff against main), without the diff markers."""
    git(work, "add", "-A")
    diff = git(work, "diff", "--cached", "--unified=0")
    return "\n".join(ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++"))


def lines_changed(work: Path) -> int:
    git(work, "add", "-A")
    stat = git(work, "diff", "--cached", "--numstat")
    return sum(int(a) + int(d) for a, d, _ in (ln.split("\t") for ln in stat.splitlines() if ln) if a != "-")


def commit(work: Path, message: str) -> str:
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", message)
    return git(work, "rev-parse", "HEAD").strip()


def branch_diff(settings: Settings, branch: str) -> str:
    return git(kit_dir(settings), "diff", f"main..{branch}")


def branch_added_text(settings: Settings, branch: str) -> str:
    diff = git(kit_dir(settings), "diff", "--unified=0", f"main..{branch}")
    return "\n".join(ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++"))


def merge_and_tag(settings: Settings, branch: str) -> tuple[str, str]:
    """Fast-forward main to `branch` and tag the next version. Returns (commit, version)."""
    if not is_clean(settings) or current_branch(settings) != "main":
        raise KitError("the live kit must be clean and on main to approve a lesson")
    git(kit_dir(settings), "merge", "--ff-only", branch)
    version = next_version(settings)
    git(kit_dir(settings), "tag", version)
    return head_commit(settings), version


def discard(settings: Settings, branch: str, work: Path) -> None:
    """Remove a lesson's worktree and branch (after a rejection, a guard failure or a merge)."""
    git(kit_dir(settings), "worktree", "remove", "--force", str(work), check=False)
    git(kit_dir(settings), "branch", "-D", branch, check=False)
    git(kit_dir(settings), "worktree", "prune", check=False)


def revert_and_tag(settings: Settings, commit: str) -> tuple[str, str]:
    """Undo one lesson's commit with a new commit and tag the next version. Nothing is deleted: the lesson's
    own commit and version stay in history. Returns (commit, version). Raises KitError when later lessons
    changed the same lines, in which case the kit is left as it was."""
    if not is_clean(settings) or current_branch(settings) != "main":
        raise KitError("the live kit must be clean and on main to reverse a lesson")
    try:
        git(kit_dir(settings), "revert", "--no-edit", commit)
    except KitError:
        git(kit_dir(settings), "revert", "--abort", check=False)
        raise
    version = next_version(settings)
    git(kit_dir(settings), "tag", version)
    return head_commit(settings), version
