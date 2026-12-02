import csv
from pathlib import Path

import pytest

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, RunRecord, RunStatus, Stage
from factory_poc.services import export, run_store


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "experiment").mkdir()
    (tmp_path / "experiment" / "protocol.yaml").write_text("model:\n  copilot: pinned-model\n")
    return Settings(root=tmp_path)


def _rec(settings, run_id, **kw):
    r = RunRecord(run_id=run_id, task_id="t__t-1", arm="copilot", model="m", **kw)
    run_store.save(settings, r)
    d = run_store.run_dir(settings, run_id)
    for name in ("patch.diff", "agent_test_changes.diff", "otel.jsonl", "transcript.txt"):
        (d / name).write_text("x")
    (d / "eval").mkdir()
    (d / "eval" / "report.json").write_text("{}")
    return r


def test_export_copies_only_safe_files_and_indexes(settings, tmp_path):
    _rec(
        settings, "20261202T100000-baseline-validation-nokit-t__t-1-r1", status=RunStatus.DONE, resolved=True
    )
    _rec(
        settings,
        "20261202T110000-factory-main-v0-t__t-1-r1",
        status=RunStatus.DONE,
        configuration=Configuration.FACTORY,
        stage=Stage.MAIN,
        kit_version="a92f6e9abc",
    )
    _rec(settings, "20261202T120000-factory-main-v0-t__t-1-r2", status=RunStatus.RUNNING)
    out = export.export_runs(settings, out_root=tmp_path / "ex")
    rows = list(csv.DictReader((out / "index.csv").open()))
    assert [r["configuration"] for r in rows] == ["baseline", "factory"]
    run_dir = out / rows[1]["folder"]
    assert run_dir.name == "factory__main__a92f6e9__r1__20261202T110000"
    assert (run_dir / "patch.diff").is_file() and (run_dir / "record.json").is_file()
    for hidden in ("eval", "agent_test_changes.diff", "otel.jsonl", "transcript.txt"):
        assert not (run_dir / hidden).exists()
