from pathlib import Path

import pytest

from factory_poc.services.agent_runner import check_agent_started


def _run(tmp_path: Path, code: str, transcript: str = "") -> Path:
    (tmp_path / "agent_exit_code").write_text(code + "\n")
    (tmp_path / "transcript.txt").write_text(transcript)
    return tmp_path


def test_exit_error_with_no_credits_is_a_failed_start(tmp_path: Path) -> None:
    out = _run(tmp_path, "1", "Error: Failed to load models\n\nModel catalog request timed out")
    with pytest.raises(RuntimeError, match="did not start.*timed out"):
        check_agent_started(out, 0.0, timed_out=False)


def test_exit_error_without_usage_file_is_a_failed_start(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="did not start"):
        check_agent_started(_run(tmp_path, "1"), None, timed_out=False)


def test_real_work_with_nonzero_exit_is_left_to_the_grader(tmp_path: Path) -> None:
    check_agent_started(_run(tmp_path, "1"), 12.5, timed_out=False)


def test_clean_exit_and_timeout_are_not_failed_starts(tmp_path: Path) -> None:
    check_agent_started(_run(tmp_path, "0"), 0.0, timed_out=False)
    check_agent_started(_run(tmp_path, "124"), 0.0, timed_out=True)


def test_grader_failure_reports_the_evaluators_own_message(tmp_path: Path) -> None:
    from factory_poc.services.grader import _log_tail

    log = tmp_path / "eval_stdout.log"
    log.write_text("Loaded 1 predictions.\n\n--- stderr ---\nDocker error: no space left on device\n")
    assert "no space left on device" in _log_tail(log)
    assert _log_tail(tmp_path / "missing.log") == "no log written"


def test_a_quota_message_is_a_setup_error_even_when_the_cli_exits_zero(tmp_path: Path) -> None:
    out = _run(
        tmp_path, "0", "===== implement =====\n\nYou have exceeded your monthly quota (Request ID: X)\n"
    )
    with pytest.raises(RuntimeError, match="quota"):
        check_agent_started(out, 0.0, timed_out=False)


def test_a_budget_message_in_a_later_phase_makes_the_run_incomplete(tmp_path: Path) -> None:
    out = _run(
        tmp_path, "0",
        "===== implement =====\ndid work\n===== repair-2 =====\n\n"
        "Your organization or enterprise has exceeded its Copilot budget. "
        "Contact your admin to resume usage.\n",
    )  # fmt: skip
    with pytest.raises(RuntimeError, match="budget"):
        check_agent_started(out, 48.0, timed_out=False)


def test_a_generic_rate_limit_phrase_after_real_work_is_left_to_the_grader(tmp_path: Path) -> None:
    out = _run(tmp_path, "0", "did work\nthe client retries on a rate limit exceeded error")
    check_agent_started(out, 12.0, timed_out=False)


def test_the_budget_message_is_recognised(tmp_path: Path) -> None:
    from factory_poc.services.agent_runner import account_limit_reached

    assert account_limit_reached("Your organization or enterprise has exceeded its Copilot budget.")
    assert account_limit_reached("You have exceeded your monthly quota")
    assert not account_limit_reached("the quota module exceeded its line budget")
