"""Bring run records written under protocol 0.1 up to the 0.2 schema, without losing anything.

Old records have `run_number` (now `repetition`) and none of the new fields. Existing runs were all
baseline runs of the validation stage. Fields that cannot be known are left empty rather than guessed:
`image_digest` (the image was not recorded at the time) and `kit_version`. The original files are copied
to runs/_backup_records_0.1/ first. Running it twice changes nothing.
"""

import json
import shutil
from pathlib import Path

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, RunRecord, Stage
from factory_poc.services import run_store


def _cli_version_from_otel(run_dir: Path) -> str | None:
    otel = run_dir / "otel.jsonl"
    if not otel.is_file():
        return None
    for line in otel.read_text(errors="replace").splitlines():
        try:
            attrs = json.loads(line).get("resource", {}).get("attributes", {})
        except json.JSONDecodeError:
            continue
        if attrs.get("service.name") == "github-copilot" and attrs.get("service.version"):
            return str(attrs["service.version"])
    return None


def migrate_record(settings: Settings, run_id: str) -> bool:
    """Rewrite one record in the new schema. Returns True if the file changed."""
    path = run_store.run_dir(settings, run_id) / "record.json"
    before = path.read_text()
    raw = json.loads(before)
    rec = RunRecord.model_validate(raw)  # the run_number -> repetition alias is applied here
    if "stage" not in raw:
        rec.stage = Stage.VALIDATION
        rec.configuration = Configuration.BASELINE
    if rec.usage:
        rec.tokens = rec.tokens if rec.tokens is not None else rec.usage.input_total + rec.usage.output
        rec.agent_steps = rec.agent_steps if rec.agent_steps is not None else rec.usage.tool_calls
    rec.cli_version = rec.cli_version or _cli_version_from_otel(run_store.run_dir(settings, run_id))
    after = rec.model_dump_json(indent=2)
    if after == before:
        return False
    path.write_text(after)
    return True


def migrate_all(settings: Settings) -> tuple[int, int]:
    """Migrate every record. Returns (changed, total)."""
    backup = settings.runs_dir / "_backup_records_0.1"
    changed = total = 0
    for p in sorted(settings.runs_dir.glob("*/record.json")):
        run_id = p.parent.name
        if run_id.startswith("_"):
            continue
        total += 1
        dest = backup / run_id / "record.json"
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
        changed += migrate_record(settings, run_id)
    return changed, total
