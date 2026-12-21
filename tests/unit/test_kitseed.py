# ruff: noqa: S602, S603, E501
"""The starting kit is built from a generic core plus a repository pack, and its checks follow the profile."""

import subprocess

import pytest

from factory_poc.services import kitseed, kitstore


def sh(cmd, cwd):
    return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, check=False)


def test_core_has_no_repository_name():
    for f in (kitseed.SEED / "core").rglob("*"):
        if f.is_file():
            assert "patroni" not in f.read_text().lower(), f"{f} names a repository"


def test_kit_is_built_with_the_pack_and_tagged_v0(tmp_path):
    dest = tmp_path / "kit"
    kitseed.init_kit("patroni", dest)
    assert kitstore.git(dest, "tag").split() == ["v0"]
    index = (dest / "INDEX.md").read_text()
    assert "{{" not in index and "knowledge.slots" in index and "companion.engineering" in index
    assert (dest / "knowledge/repo.md").is_file() and (dest / "profile.env").is_file()
    assert not (dest / "companion/patroni.md").exists()


def test_unknown_repository_is_refused(tmp_path):
    with pytest.raises(ValueError, match="no repository pack"):
        kitseed.init_kit("nope", tmp_path / "k")


def test_checks_follow_the_profile_of_another_repository(tmp_path):
    seed = tmp_path / "seed"
    (seed / "repos/demo").mkdir(parents=True)
    (seed / "core").mkdir()
    import shutil

    shutil.copytree(kitseed.SEED / "core", seed / "core", dirs_exist_ok=True)
    (seed / "repos/demo/profile.env").write_text('SOURCE_DIRS="lib"\nTEST_DIRS="spec"\nTEST_CMD="echo ran"\n')
    kit = tmp_path / "kit"
    kitseed.init_kit("demo", kit, seed)
    repo = tmp_path / "repo"
    (repo / "lib").mkdir(parents=True)
    (repo / "spec").mkdir()
    (repo / "lib/util.py").write_text("x = 1\n")
    (repo / "spec/test_util.py").write_text("")
    sh("git init -q && git add -A && git -c user.name=a -c user.email=a@b commit -qm i", repo)
    (repo / "lib/util.py").write_text("x = 2\n")
    assert sh(f"bash {kit}/checks/source_only.sh {repo}", repo).returncode == 0
    out = sh(f"bash {kit}/checks/nearby_tests.sh {repo}", repo).stdout
    assert "running: spec/test_util.py" in out
    (repo / "stray.txt").write_text("x")
    assert sh(f"bash {kit}/checks/source_only.sh {repo}", repo).returncode == 1


def test_improver_prompt_and_driver_name_no_repository():
    from pathlib import Path

    from factory_poc.driver import driver
    from factory_poc.services import lessons

    assert "patroni" not in lessons.SKILL.read_text().lower()
    assert "patroni" not in Path(driver.__file__).read_text().lower()


def test_existing_tests_check_lists_the_tests_that_use_a_changed_function(tmp_path):
    kit = tmp_path / "kit"
    kitseed.init_kit("patroni", kit)
    repo = tmp_path / "repo"
    (repo / "patroni").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "patroni/slots.py").write_text(
        "def advance_slots(x):\n    return x\n\ndef other(y):\n    return y\n"
    )
    (repo / "tests/test_slots.py").write_text(
        "from patroni.slots import advance_slots\n\ndef test_a():\n    assert advance_slots(1) == 1\n"
    )
    (repo / "tests/test_other.py").write_text("def test_b():\n    assert True\n")
    sh("git init -q && git add -A && git -c user.name=a -c user.email=a@b commit -qm i", repo)
    (repo / "patroni/slots.py").write_text(
        "def advance_slots(x):\n    return x + 1\n\ndef other(y):\n    return y\n"
    )
    out = sh(f"bash {kit}/checks/existing_tests.sh {repo}", repo)
    assert out.returncode == 0
    assert "- advance_slots: tests/test_slots.py" in out.stdout
    assert "test_other" not in out.stdout and "must pass UNCHANGED" in out.stdout
    # the reminder at the end of nearby_tests carries it, so a cut-off tail still shows it
    near = sh(f"bash {kit}/checks/nearby_tests.sh {repo}", repo).stdout
    assert "existing tests that use what you changed: - advance_slots: tests/test_slots.py" in near


def test_existing_tests_check_never_fails_without_a_match(tmp_path):
    kit = tmp_path / "kit"
    kitseed.init_kit("patroni", kit)
    repo = tmp_path / "repo"
    (repo / "patroni").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "patroni/m.py").write_text("x = 1\n")
    sh("git init -q && git add -A && git -c user.name=a -c user.email=a@b commit -qm i", repo)
    (repo / "patroni/m.py").write_text("x = 2\n")
    out = sh(f"bash {kit}/checks/existing_tests.sh {repo}", repo)
    assert out.returncode == 0 and "none found by name" in out.stdout


def test_index_gives_the_real_paths_of_the_always_pages(tmp_path):
    """The agent skipped the ALWAYS pages when the index gave only ids: it must give a command with the paths."""
    dest = tmp_path / "kit"
    kitseed.build("patroni", dest)
    index = (dest / "INDEX.md").read_text()
    for page in ("/kit/companion/engineering.md", "/kit/knowledge/repo.md", "/kit/knowledge/cases.md"):
        assert page in index and (dest / page.removeprefix("/kit/")).is_file()
    assert "cat /kit/" in index and "skill.patroni-ha-change" in index
    # the rules that matter most sit in the first lines: the agent often reads only the top of the index
    lines = index.splitlines()
    rules = index.split("The rules that matter most")[1].split("## Full pages")[0]
    for text in ("old Pythons", "HA loop", "DCS backend", "pending_restart", "Fix the cause where it lives"):
        assert text in rules
    assert max(i for i, x in enumerate(lines) if "pending_restart" in x) < 50  # within `head -60`
    # the exact label G7 looks for is among the rules at the top, so a repair cannot lose it by renaming it
    assert min(i for i, x in enumerate(lines) if "Other places checked:" in x) < 20
    # a worked example of one filled-in line, and the entry-point rule, are among the top rules too
    assert "Example of one such line" in rules and "entry point your plan names" in rules
    assert max(i for i, x in enumerate(lines) if "entry point your plan names" in x) < 30
    assert "before your first edit, open the matching skill" in index
    # the pack's own skills are in the full-pages command, as real paths; no marker is left over
    full = index.split("## Full pages")[1].split("##")[0]
    for name in ("ha-change", "dcs-backends", "new-setting", "old-python"):
        path = f"/kit/skills/patroni-{name}/SKILL.md"
        assert path in full and (dest / path.removeprefix("/kit/")).is_file()
    assert "{{" not in index


def test_siblings_lists_files_that_changed_together_and_a_notes_skeleton(tmp_path):
    """check.siblings uses the repository's own history: the file that usually changes with yours is named, and
    the 'Other places checked:' skeleton asks for the file, one quoted line and a sentence for each place."""
    kit = tmp_path / "kit"
    kitseed.init_kit("patroni", kit)
    repo = tmp_path / "repo"
    (repo / "patroni").mkdir(parents=True)
    (repo / "tests").mkdir()
    git = "git -c user.name=a -c user.email=a@b"
    sh("git init -q", repo)
    for i in range(3):  # three past commits that changed handler.py and loader.py together
        (repo / "patroni/handler.py").write_text(f"def load_values(x):\n    return x + {i}\n")
        (repo / "patroni/loader.py").write_text(f"def read_values(x):\n    return x * {i}\n")
        (repo / "patroni/unrelated.py").write_text("def nothing():\n    return 0\n") if i == 0 else None
        (repo / "tests/test_handler.py").write_text(f"def test_a():\n    assert {i} >= 0\n")
        sh(f"git add -A && {git} commit -qm c{i}", repo)
    (repo / "patroni/handler.py").write_text("def load_values(x):\n    return x + 100\n")
    out = sh(f"bash {kit}/checks/siblings.sh {repo}", repo)
    assert out.returncode == 0
    assert "patroni/loader.py: often changed together with patroni/handler.py (3 past commits)" in out.stdout
    assert "unrelated.py" not in out.stdout and "test_handler" not in out.stdout
    assert "Other places checked:" in out.stdout
    assert "- patroni/loader.py: `<one line copied from patroni/loader.py" in out.stdout


def test_siblings_prints_no_skeleton_when_nothing_else_is_involved(tmp_path):
    kit = tmp_path / "kit"
    kitseed.init_kit("patroni", kit)
    repo = tmp_path / "repo"
    (repo / "patroni").mkdir(parents=True)
    (repo / "patroni/solo.py").write_text("def solitary_function(x):\n    return x\n")
    sh("git init -q && git add -A && git -c user.name=a -c user.email=a@b commit -qm i", repo)
    (repo / "patroni/solo.py").write_text("def solitary_function(x):\n    return x + 1\n")
    out = sh(f"bash {kit}/checks/siblings.sh {repo}", repo)
    assert out.returncode == 0 and "(none found)" in out.stdout and "Other places checked:" not in out.stdout
