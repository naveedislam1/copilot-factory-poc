"""Read what the inner-loop driver left in a run folder and put it on the run record."""

import json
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
    record.kit_items_loaded = list(ev.get("kit_items_loaded", []))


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
