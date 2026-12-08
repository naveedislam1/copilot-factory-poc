import json
import subprocess
from pathlib import Path

from test_lessons import settings as settings  # noqa: F401  (shared fixture)

from factory_poc.config import Settings
from factory_poc.services import stage1


def _fake(calls: list, check_rc: int = 0):
    def docker(*args: str, input: str | None = None, timeout: float | None = None, env=None):  # noqa: ANN001
        calls.append((args, input))
        rc = check_rc if args[:2] == ("exec", "-i") else 0
        out = "GitHub Copilot CLI 1.0.114.\n" if args[-1] == "--version" else ""
        return subprocess.CompletedProcess(list(args), rc, out, "")

    return docker


def test_a_run_is_recorded_and_the_check_is_piped_in_only_after_the_agent(settings: Settings) -> None:  # noqa: F811
    calls: list = []
    rec = stage1.run_one(settings, stage1.CODE_FIX, 1, docker=_fake(calls), token="SECRET-TOKEN")  # noqa: S106
    assert rec["passed"] is True and rec["cli_version"] == "GitHub Copilot CLI 1.0.114." and rec["model"]
    saved = json.loads((Path(settings.root) / "stage1" / rec["run_id"] / "record.json").read_text())
    assert saved["scenario"] == "code-fix"
    # the check script is only given as input, after the agent's own command, and is never copied in
    steps = [a for a, _ in calls]
    agent_at = next(
        i for i, a in enumerate(steps) if "copilot" in " ".join(a) and a[0] == "exec" and "-p" in " ".join(a)
    )
    check_at = next(i for i, (a, inp) in enumerate(calls) if inp == stage1.CODE_FIX.check)
    assert check_at > agent_at
    assert all(stage1.CODE_FIX.check not in " ".join(a) for a in steps)
    # the token is passed by name only: its value is in no docker argument
    assert all("SECRET-TOKEN" not in " ".join(a) for a in steps)
    assert any(a[:3] == ("run", "-d", "--name") and "COPILOT_GITHUB_TOKEN" in a for a in steps)


def test_a_failed_check_is_a_failed_run_and_the_container_is_removed(settings: Settings) -> None:  # noqa: F811
    calls: list = []
    rec = stage1.run_one(settings, stage1.DB_SETUP, 2, docker=_fake(calls, check_rc=1))
    assert rec["passed"] is False
    assert calls[-1][0][:2] == ("rm", "-f")


def test_skill_agent_and_home_folder_scenarios(settings: Settings) -> None:  # noqa: F811
    by = {s.name: s for s in stage1.skill_scenarios()}
    assert ".github/skills/done-file/SKILL.md" in by["skill-project-folder"].files
    assert ".copilot/skills/done-file/SKILL.md" in by["skill-home-folder"].home_files
    assert by["custom-agent"].agent == "stage1-agent"
    calls: list = []
    stage1.run_one(settings, by["custom-agent"], 1, docker=_fake(calls))
    assert any("--agent stage1-agent" in " ".join(a) for a, _ in calls)


def test_parallel_runs_and_the_report(settings: Settings) -> None:  # noqa: F811
    p = stage1.run_parallel(settings, 3, docker=_fake([]))
    assert p["containers"] == 3 and p["passed"] == 3 and p["errors"] == 0
    stage1.run_one(settings, stage1.DB_SETUP, 1, docker=_fake([]))
    text = Path(stage1.report(settings)).read_text()
    assert "database-setup" in text and "Parallel: 3 containers" in text
