import sys
from pathlib import Path

import pytest

from factory_poc.schemas.models import PreflightResult
from factory_poc.services import agent_runner, audit
from factory_poc.services.grader import classify_preflight


def _pf(kind: str, resolved: bool) -> PreflightResult:
    return PreflightResult(
        task_id="t",
        kind=kind,
        resolved=resolved,
        expected=kind != "noop",
        ok=resolved is (kind != "noop"),
        log_path="",  # type: ignore[arg-type]
    )


def test_preflight_classification() -> None:
    ok = [_pf("gold", True), _pf("noop", False), _pf("gold_repeat", True)]
    assert classify_preflight(ok) == "ok"
    assert classify_preflight([*ok[:2], _pf("gold_repeat", False)]) == "flaky"
    assert classify_preflight([_pf("gold", False), *ok[1:]]) == "excluded"
    assert classify_preflight([ok[0], _pf("noop", True), ok[2]]) == "excluded"


def test_audit_flags_repo_urls_but_not_ones_in_the_prompt(tmp_path: Path) -> None:
    (tmp_path / "otel.jsonl").write_text('{"type": "span", "name": "execute_tool web_fetch web_fetch"}\n')
    (tmp_path / "prompt.txt").write_text("see https://github.com/patroni/patroni/issues/1 for details")
    (tmp_path / "transcript.txt").write_text(
        "curl https://github.com/patroni/patroni/pull/99/files and https://github.com/patroni/patroni/issues/1"
    )
    (tmp_path / "copilot-logs").mkdir()
    (tmp_path / "copilot-logs" / "p.log").write_text(
        "GET https://api.github.com/repos/patroni/patroni/commits/abc"
    )
    assert audit.audit_run(tmp_path, "patroni/patroni") == [
        "https://api.github.com/repos/patroni/patroni/commits/abc",
        "https://github.com/patroni/patroni/pull/99/files",
    ]


def test_audit_ignores_mentions_without_a_web_tool(tmp_path: Path) -> None:
    (tmp_path / "transcript.txt").write_text(
        "permalink: https://github.com/patroni/patroni/blob/abc/ha.py#L1"
    )
    (tmp_path / "otel.jsonl").write_text('{"type": "span", "name": "execute_tool bash bash"}\n')
    assert audit.audit_run(tmp_path, "patroni/patroni") == []


def test_audit_clean_run(tmp_path: Path) -> None:
    (tmp_path / "transcript.txt").write_text("pip install flake8 from https://github.com/pycqa/flake8")
    assert audit.audit_run(tmp_path, "patroni/patroni") == []


def test_wall_clock_limit_kills_a_long_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_runner, "POLL_SECS", 0.2)
    monkeypatch.setattr(agent_runner.shutil, "which", lambda _: None)  # no caffeinate wrapper
    proc, slept = agent_runner._run_container(
        [sys.executable, "-c", "import time; time.sleep(30)"], "x", 1, {}
    )
    assert proc is None and slept == 0


def test_finished_run_returns_its_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_runner.shutil, "which", lambda _: None)
    proc, _ = agent_runner._run_container([sys.executable, "-c", "print('hi')"], "x", 30, {})
    assert proc is not None and proc.returncode == 0 and proc.stdout.strip() == b"hi"
