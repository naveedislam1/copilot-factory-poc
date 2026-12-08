import json
from pathlib import Path

from factory_poc.services import session_markdown as sm


def _write_events(run: Path, sid: str, start: str, rows: list[dict]) -> None:
    d = run / "session-state" / sid
    d.mkdir(parents=True)
    (d / "events.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def _ev(kind: str, ts: str = "2026-12-08T10:00:00Z", **data) -> dict:
    return {"type": kind, "timestamp": ts, "data": data}


def test_renders_messages_commands_and_outputs(tmp_path: Path) -> None:
    run = tmp_path / "r1"
    _write_events(
        run,
        "s1",
        "t",
        [
            _ev("session.start", startTime="2026-12-08T10:00:00Z", copilotVersion="1.0.114"),
            _ev("user.message", content="Fix the bug", source="user"),
            _ev("user.message", content="<memories>none</memories>", source="memory"),
            _ev("assistant.message", content="I will run the tests."),
            _ev("tool.execution_start", toolCallId="c1", toolName="bash", arguments={"command": "pytest -q"}),
            _ev("tool.execution_complete", toolCallId="c1", success=False, result={"content": "1 failed"}),
            _ev("session.error", errorType="authentication", message="not logged in"),
        ],
    )
    text = sm.render(run)
    assert text and "not Copilot's own `--share` export" in text
    assert "Fix the bug" in text and "I will run the tests." in text
    assert "pytest -q" in text and "1 failed" in text and "**failed**" in text
    assert "<memories>" not in text  # the automatic memory block is not part of the conversation
    assert "not logged in" in text


def test_long_output_is_shortened_but_says_so(tmp_path: Path) -> None:
    run = tmp_path / "r2"
    _write_events(
        run,
        "s1",
        "t",
        [
            _ev("tool.execution_start", toolCallId="c1", toolName="bash", arguments={"command": "cat big"}),
            _ev("tool.execution_complete", toolCallId="c1", success=True, result={"content": "x" * 9000}),
        ],
    )
    text = sm.render(run)
    assert "shortened: 9000 characters" in text and "x" * 9000 not in text


def test_text_with_code_fences_cannot_break_the_file(tmp_path: Path) -> None:
    run = tmp_path / "r3"
    _write_events(run, "s1", "t", [_ev("user.message", content="a ```python\nx\n``` b", source="user")])
    text = sm.render(run)
    assert "````" in text


def test_sessions_are_ordered_by_start_time(tmp_path: Path) -> None:
    run = tmp_path / "r4"
    _write_events(run, "late", "t", [_ev("session.start", startTime="2026-12-08T11:00:00Z")])
    _write_events(run, "early", "t", [_ev("session.start", startTime="2026-12-08T09:00:00Z")])
    text = sm.render(run)
    assert text.index("`early`") < text.index("`late`")


def test_missing_events_write_nothing_and_never_overwrite(tmp_path: Path) -> None:
    run = tmp_path / "r5"
    run.mkdir()
    assert sm.render(run) is None and sm.ensure(run) is False and not (run / "session.md").exists()
    own = run / "session.md"
    own.write_text("Copilot's own export")
    _write_events(run, "s1", "t", [_ev("session.start", startTime="2026-12-08T09:00:00Z")])
    assert sm.ensure(run) is False and own.read_text() == "Copilot's own export"


def test_ensure_writes_once_when_events_exist(tmp_path: Path) -> None:
    run = tmp_path / "r6"
    _write_events(run, "s1", "t", [_ev("session.start", startTime="2026-12-08T09:00:00Z")])
    assert sm.ensure(run) is True and (run / "session.md").is_file()
    assert sm.ensure(run) is False
