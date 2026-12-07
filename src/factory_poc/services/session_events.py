# ruff: noqa: E501
"""The commands the agent ran and what they printed, read from the Copilot session events the run saved.

The runner copies the CLI's own session folder into the run (`session-state/`). Each folder has an
`events.jsonl` with `tool.execution_start` (tool name and arguments) and `tool.execution_complete` (success and
output). Shell tools are the ones whose arguments carry a command. When no events were saved (an older run, or
a session that could not be copied) the result says so instead of guessing.
"""

import json
from pathlib import Path
from typing import Any

OUTPUT_TAIL = 1500
MAX_COMMANDS = 200
SHELL_TOOLS = ("bash", "shell", "powershell", "run_command", "execute_command", "terminal")


def _command_of(name: str, args: Any) -> str | None:
    if not isinstance(args, dict):
        return None
    cmd = args.get("command") or args.get("cmd")
    if isinstance(cmd, str) and (cmd.strip() or name.lower() in SHELL_TOOLS):
        return cmd
    return None


def _output_of(result: Any) -> str:
    if isinstance(result, dict):
        result = result.get("content") or result.get("detailedContent") or ""
    return str(result)[-OUTPUT_TAIL:]


def local_commands(run_dir: Path) -> dict[str, Any]:
    """{"captured": bool, "commands": [...], "note": str}. Each command: tool, command, success, output_tail, time."""
    files = (
        sorted((run_dir / "session-state").glob("**/events.jsonl"))
        if (run_dir / "session-state").is_dir()
        else []
    )
    if not files:
        return {"captured": False, "commands": [], "note": "no saved session events for this run"}
    started: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for f in files:
        for line in f.read_text(errors="replace").splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            data = ev.get("data") or {}
            call = data.get("toolCallId")
            if ev.get("type") == "tool.execution_start" and call:
                cmd = _command_of(str(data.get("toolName", "")), data.get("arguments"))
                if cmd is not None:
                    started[call] = {"tool": data.get("toolName"), "command": cmd, "success": None,
                                     "output_tail": "", "time": ev.get("timestamp")}  # fmt: skip
                    order.append(call)
            elif ev.get("type") == "tool.execution_complete" and call in started:
                started[call]["success"] = data.get("success")
                started[call]["output_tail"] = _output_of(data.get("result"))
    commands = [started[c] for c in order][:MAX_COMMANDS]
    note = "" if commands else "the session events hold no shell commands"
    return {"captured": True, "commands": commands, "note": note}
