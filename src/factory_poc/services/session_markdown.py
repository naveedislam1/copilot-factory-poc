# ruff: noqa: E501
"""A readable Markdown copy of the agent's sessions, written from the session events the run saved.

The Factory driver starts Copilot itself and is frozen, so it cannot pass `--share`. The runner already copies
the CLI's own session folder into the run (`session-state/`, one `events.jsonl` per session). This turns those
events into `session.md`: who said what, every tool call, and what each one printed. It is a rendering of the
saved events, not Copilot's own export, and the file says so at the top.

Nothing is recreated. If a run saved no events there is no `session.md`, and the run record shows it as
missing. A `session.md` that already exists (the baseline run's own `--share` export) is never overwritten.
Long tool arguments and outputs are shortened here; the full text stays in `events.jsonl`.
"""

import json
from pathlib import Path
from typing import Any

FILE = "session.md"
ARGS_LIMIT = 2000
OUTPUT_LIMIT = 4000
MESSAGE_LIMIT = 12000
SKIP_USER_SOURCES = ("memory",)  # the automatic memory block is not something anyone typed


def _cut(text: str, limit: int, tail: bool = False) -> str:
    if len(text) <= limit:
        return text
    kept = text[-limit:] if tail else text[:limit]
    return f"{kept}\n... (shortened: {len(text)} characters in all; the full text is in events.jsonl)"


def _fence(text: str) -> str:
    """A code fence that the text itself cannot close."""
    ticks = "```"
    while ticks in text:
        ticks += "`"
    return f"{ticks}\n{text}\n{ticks}"


def _result_text(result: Any) -> str:
    if isinstance(result, dict):
        result = result.get("content") or result.get("detailedContent") or ""
    return str(result)


def _events(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(ev, dict):
            out.append(ev)
    return out


def _one_session(events: list[dict[str, Any]]) -> tuple[str, str]:
    """(start time, Markdown body) for one session's events."""
    start = ""
    lines: list[str] = []
    n_tools = 0
    for ev in events:
        kind, data, ts = ev.get("type", ""), ev.get("data") or {}, ev.get("timestamp", "")
        if kind == "session.start":
            start = data.get("startTime") or ts
            lines.append(f"- Copilot {data.get('copilotVersion', '?')}, started {start}")
        elif kind == "session.model_change" and data.get("newModel"):
            lines.append(f"- Model: {data['newModel']}")
        elif kind == "user.message":
            text = (data.get("content") or "").strip()
            if text and data.get("source") not in SKIP_USER_SOURCES:
                lines += ["", f"### User  \n<sub>{ts}</sub>", "", _fence(_cut(text, MESSAGE_LIMIT))]
        elif kind == "assistant.message":
            text = (data.get("content") or "").strip()
            if text:
                lines += ["", f"### Copilot  \n<sub>{ts}</sub>", "", _cut(text, MESSAGE_LIMIT)]
        elif kind == "tool.execution_start":
            n_tools += 1
            name = data.get("toolName", "?")
            args = data.get("arguments")
            cmd = args.get("command") if isinstance(args, dict) else None
            lines += ["", f"#### Tool: `{name}`  \n<sub>{ts}</sub>", ""]
            if isinstance(cmd, str):
                lines.append(_fence(_cut(cmd, ARGS_LIMIT)))
            elif args:
                lines.append(_fence(_cut(json.dumps(args, indent=2, ensure_ascii=False), ARGS_LIMIT)))
        elif kind == "tool.execution_complete":
            ok = data.get("success")
            label = "succeeded" if ok else ("failed" if ok is False else "finished")
            text = _result_text(data.get("result")).strip()
            lines += ["", f"Result: **{label}**"]
            if text:
                lines += ["", _fence(_cut(text, OUTPUT_LIMIT, tail=True))]
        elif kind == "session.error":
            lines += ["", f"> **Error** ({data.get('errorType', 'unknown')}): {data.get('message', '')}"]
        elif kind == "session.shutdown":
            snap = data.get("accountingSnapshot") or {}
            if snap:
                lines += ["", f"- Session ended. AI credits status: {snap.get('aiCreditsStatus', 'unknown')}"]
    lines.append(f"\n_{n_tools} tool call(s) in this session._")
    return start, "\n".join(lines)


def render(run_dir: Path) -> str | None:
    """The Markdown text, or None when the run saved no session events."""
    root = run_dir / "session-state"
    files = sorted(root.glob("**/events.jsonl")) if root.is_dir() else []
    sessions: list[tuple[str, str, str]] = []
    for f in files:
        try:
            events = _events(f)
        except OSError:
            continue
        if events:
            start, body = _one_session(events)
            sessions.append((start, f.parent.name, body))
    if not sessions:
        return None
    sessions.sort(key=lambda s: (s[0] or "~", s[1]))
    head = [
        f"# Agent session: {run_dir.name}",
        "",
        "> Written from the session events this run saved (`session-state/`). It is a readable copy, not Copilot's "
        "own `--share` export. Long outputs are shortened; the full text is in `events.jsonl`.",
        "",
        f"This run had {len(sessions)} session(s), in the order they started.",
    ]
    parts = ["\n".join(head)]
    for i, (_, sid, body) in enumerate(sessions, 1):
        parts.append(f"\n---\n\n## Session {i}: `{sid}`\n\n{body}")
    return "\n".join(parts) + "\n"


def ensure(run_dir: Path) -> bool:
    """Write session.md when it is missing and events exist. True when a file was written. Never raises."""
    target = run_dir / FILE
    try:
        if target.exists():
            return False
        text = render(run_dir)
        if text is None:
            return False
        target.write_text(text)
        return True
    except (OSError, ValueError):
        return False
