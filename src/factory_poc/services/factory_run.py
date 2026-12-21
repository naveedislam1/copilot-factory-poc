"""Read what the inner-loop driver left in a run folder and put it on the run record."""

import json
import re
from pathlib import Path

from factory_poc.schemas.models import RunRecord


def read_evidence(run_dir: Path) -> dict | None:  # type: ignore[type-arg]
    p = run_dir / "evidence.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())  # type: ignore[no-any-return]
    except json.JSONDecodeError:
        return None


_COMMAND_RE = re.compile(r'"command":\s*"((?:[^"\\]|\\.)*)"')
_KIT_FILE_RE = re.compile(r"/kit/([A-Za-z0-9_./-]+\.(?:md|sh))")


def kit_pages_opened(run_dir: Path) -> list[str]:
    """Kit files the agent really opened: the paths inside its shell commands in the Copilot debug logs.

    The debug logs repeat the whole index in every request, so a plain search for `/kit/...` counts pages
    the agent only saw named. Only the text of a `command` argument is a read. The index itself is not listed.
    """
    opened: set[str] = set()
    for log in sorted((run_dir / "copilot-logs").glob("*.log")):
        for command in _COMMAND_RE.findall(log.read_text(errors="replace")):
            opened |= set(_KIT_FILE_RE.findall(command))
    opened.discard("INDEX.md")
    return sorted(opened)


def apply_evidence(record: RunRecord, run_dir: Path) -> None:
    """Copy the driver's verdict and scorers onto the record. A run with no evidence is not ready."""
    ev = read_evidence(run_dir)
    if ev is None:
        record.ready = False
        record.ready_reason = "the driver left no evidence.json (it did not finish)"
        return
    record.ready = bool(ev["verdict"]["ready"])
    record.ready_reason = ev["verdict"]["reason"]
    record.scorers = dict(ev.get("scorers", {}))
    record.kit_items_loaded = sorted({*ev.get("kit_items_loaded", []), *kit_pages_opened(run_dir)})


def record_grade(record: RunRecord, run_dir: Path) -> None:
    """After grading: add the one value taken from the answer key (the boolean) to the evidence and scorers.

    `ready_but_failed` (the factory said ready, the hidden tests said no) is computed here, by the harness,
    from the boolean alone. The improver reads evidence.json, so nothing else from grading may go in it.
    """
    record.scorers["ready_but_failed"] = bool(record.ready and record.resolved is False)
    ev = read_evidence(run_dir)
    if ev is not None:
        ev["resolved"] = record.resolved
        ev["scorers"]["ready_but_failed"] = record.scorers["ready_but_failed"]
        (run_dir / "evidence.json").write_text(json.dumps(ev, indent=2))
