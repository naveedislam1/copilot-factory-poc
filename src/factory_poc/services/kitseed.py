"""Build the starting kit (v0) for a repository from the generic core plus that repository's pack.

Skills are folders (skills/<name>/SKILL.md), the layout Warp's factories use; copytree below
copies them as they are, so adding a skill folder to kit_seed/core is all it takes (and one INDEX.md line).
kit_seed/core holds everything that is true for any repository (process skills, general habits, the checks).
kit_seed/repos/<name> holds what is true for one repository: its profile (profile.env, read by the checks),
its knowledge pages and the INDEX lines for them. A new repository needs only a new pack, not a new factory.
"""

import shutil
from pathlib import Path

from factory_poc.services import kitstore

SEED = Path(__file__).resolve().parents[3] / "kit_seed"
MARKER = "{{REPO_INDEX}}"
ESSENTIALS_MARKER = "{{REPO_ESSENTIALS}}"  # the pack's short rules, in the first lines of the index
SKILLS_MARKER = "{{REPO_SKILLS}}"  # in the first command: the repository pack's own skills, as paths


def repos(seed: Path = SEED) -> list[str]:
    return sorted(p.name for p in (seed / "repos").iterdir() if p.is_dir())


def build(repo: str, dest: Path, seed: Path = SEED) -> None:
    """Write the kit files for `repo` into `dest` (an empty or new folder). No git."""
    pack = seed / "repos" / repo
    if not pack.is_dir():
        raise ValueError(f"no repository pack for {repo!r}; known: {', '.join(repos(seed))}")
    shutil.copytree(seed / "core", dest, dirs_exist_ok=True)
    for sub in ("knowledge", "companion", "skills", "checks"):
        if (pack / sub).is_dir():
            shutil.copytree(pack / sub, dest / sub, dirs_exist_ok=True)
    shutil.copy(pack / "profile.env", dest / "profile.env")
    lines = (
        (pack / "INDEX.knowledge.md").read_text().rstrip("\n")
        if (pack / "INDEX.knowledge.md").is_file()
        else ""
    )
    skill_dirs = sorted(f.parent for f in (pack / "skills").glob("*/SKILL.md"))
    skills = " ".join(f"/kit/skills/{d.name}/SKILL.md" for d in skill_dirs)
    essentials_file = pack / "INDEX.essentials.md"
    essentials = essentials_file.read_text().rstrip("\n") if essentials_file.is_file() else ""
    index = (dest / "INDEX.md").read_text()
    index = index.replace(MARKER, lines).replace(f" {SKILLS_MARKER}", f" {skills}".rstrip())
    index = index.replace(f"\n{ESSENTIALS_MARKER}", f"\n{essentials}" if essentials else "")
    (dest / "INDEX.md").write_text(index.replace("\n\n\n", "\n\n"))
    for sh in (dest / "checks").glob("*.sh"):
        sh.chmod(0o755)


def init_kit(repo: str, dest: Path, seed: Path = SEED) -> str:
    """Make a fresh kit git repository at `dest` with the starting files committed and tagged v0."""
    if dest.exists() and any(dest.iterdir()):
        raise ValueError(f"{dest} is not empty; move the old kit away first")
    dest.mkdir(parents=True, exist_ok=True)
    build(repo, dest, seed)
    kitstore.git(dest, "init", "-q", "-b", "main")
    kitstore.git(dest, "add", "-A")
    kitstore.git(dest, "commit", "-q", "-m", f"Kit v0 for {repo}: generic core plus the {repo} pack")
    kitstore.git(dest, "tag", "v0")
    return kitstore.git(dest, "rev-parse", "HEAD").strip()
