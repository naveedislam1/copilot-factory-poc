# ruff: noqa: E501
"""The Evaluation Orchestrator side: system input and output, task order, first results, Excel and graph."""

import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, RunRecord, RunStatus, Stage, Task, Usage
from factory_poc.services import evaluation, run_store


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "experiment").mkdir()
    (tmp_path / "experiment" / "protocol.yaml").write_text(
        "model:\n  copilot: pinned-model\nfocus_repo: p/p\nheld_out_tasks: []\n"
    )
    s = Settings(root=tmp_path)
    s.tasks_dir.mkdir(parents=True, exist_ok=True)
    for i, day in enumerate(("2024-01-01", "2024-02-01", "2024-03-01"), start=1):
        t = Task(instance_id=f"p__p-{i}", repo=s.focus_repo, created_at=day, base_commit="abc",
                 problem_statement=f"issue {i}", docker_image="img")  # fmt: skip
        (s.tasks_dir / f"p__p-{i}.json").write_text(t.model_dump_json())
    return s


def _run(settings, run_id, task_no, config=Configuration.BASELINE, resolved=True, outcome="passed", **kw):
    usage = Usage(
        ai_credits=2.5,
        usd_estimate=0.03,
        input_total=1,
        cache_read=0,
        cache_write=0,
        output=1,
        reasoning=0,
        model_calls=1,
        tool_calls=1,
    )
    r = RunRecord(run_id=run_id, task_id=f"p__p-{task_no}", arm="copilot", model=settings.pinned_model, status=RunStatus.DONE,
                  configuration=config, stage=Stage.VALIDATION if config is Configuration.BASELINE else Stage.MAIN,
                  resolved=resolved, outcome=outcome, usage=usage, **kw)  # fmt: skip
    run_store.save(settings, r)
    return r


def test_input_and_output_are_defined_for_both_systems(settings):
    i = evaluation.system_input(settings, "p__p-1", "factory", kit_version="abc123")
    assert (i.system, i.issue, i.base_commit, i.kit_version) == ("factory", "issue 1", "abc", "abc123")
    assert evaluation.system_input(settings, "p__p-1", "copilot", kit_version="abc123").kit_version is None
    out = evaluation.system_output(_run(settings, "r1", 1, task_status="passed_without_correction"))
    assert out.system == "copilot" and out.resolved is True and out.credits == 2.5
    assert set(out.model_dump()) == {"system", "run_id", "task_id", "status", "patch_path", "resolved", "outcome",
                                     "task_status", "kit_version", "stop_reason", "credits", "minutes"}  # fmt: skip


def test_task_order_is_oldest_first(settings):
    assert evaluation.task_order(settings) == ["p__p-1", "p__p-2", "p__p-3"]


def test_first_result_is_kept_when_a_task_is_rerun(settings):
    _run(settings, "20261201T000000-a", 1, resolved=False, outcome="failed")
    _run(settings, "20261202T000000-b", 1, resolved=True, outcome="passed")  # a favourable rerun
    rows = evaluation.result_rows(settings)
    assert rows[0]["baseline"] == "not passed" and rows[0]["baseline_outcome"] == "failed"
    assert rows[1]["baseline"] is None  # not run yet


def test_summary_counts_and_rate(settings):
    _run(settings, "20261201T000001-a", 1)
    _run(settings, "20261201T000002-b", 2, resolved=False, outcome="regression")
    _run(settings, "20261201T000003-c", 3, resolved=False, outcome="timeout")
    base = evaluation.summary_rows(settings)[0]
    assert (
        base["attempted"],
        base["passes"],
        base["fixed_with_regression"],
        base["no_patch_or_timeout"],
    ) == (3, 1, 1, 1)
    assert base["pass_rate_pct"] == 33.3 and base["infrastructure_errors"] == 0
    assert evaluation.summary_rows(settings)[1]["attempted"] == 0


def test_workbook_and_graph_are_written(settings, tmp_path):
    _run(settings, "20261201T000001-a", 1)
    _run(
        settings,
        "20261201T000002-b",
        2,
        config=Configuration.FACTORY,
        resolved=False,
        outcome="failed",
        kit_version="deadbeef1234",
    )
    paths = evaluation.export_results(settings, tmp_path / "out")
    names = zipfile.ZipFile(paths["workbook"]).namelist()
    assert any(n.startswith("xl/charts/") for n in names)  # the chart is inside the workbook
    book = zipfile.ZipFile(paths["workbook"]).read("xl/workbook.xml").decode()
    assert all(sheet in book for sheet in ("Summary", "Results", "Curve"))
    svg = paths["graph"].read_text()
    assert svg.startswith("<svg") and "Plain Copilot (baseline)" in svg and "Factory that learns" in svg


def test_download_endpoints(settings):
    from factory_poc.config import get_settings
    from factory_poc.main import app

    app.dependency_overrides[get_settings] = lambda: settings
    try:
        _run(settings, "20261201T000001-a", 1)
        c = TestClient(app)
        x = c.get("/api/results/export.xlsx")
        assert (
            x.status_code == 200
            and x.content[:2] == b"PK"
            and "attachment" in x.headers["content-disposition"]
        )
        g = c.get("/api/results/curve.svg")
        assert g.status_code == 200 and g.text.startswith("<svg")
        assert "Download Excel" in c.get("/results").text
    finally:
        app.dependency_overrides.clear()


def test_same_eligible_task_set_for_every_setup_with_exclusions_explained(settings):
    # plain Copilot ran tasks 1, 2, 3; the learning Factory ran 1 and 2 only, and task 3 hit a setup error there
    _run(settings, "20261201T000001-a", 1)
    _run(settings, "20261201T000002-b", 2, resolved=False, outcome="failed")
    _run(settings, "20261201T000003-c", 3)
    _run(settings, "20261202T000001-d", 1, config=Configuration.LEARNING_FACTORY)
    _run(settings, "20261202T000002-e", 2, config=Configuration.LEARNING_FACTORY)
    broken = _run(
        settings,
        "20261202T000003-f",
        3,
        config=Configuration.LEARNING_FACTORY,
        resolved=None,
        outcome="infra_error",
        task_status="setup_error",
    )
    broken.status = RunStatus.FAILED
    run_store.save(settings, broken)
    cmp = evaluation.comparison(settings)
    assert cmp["eligible_tasks"] == ["p__p-1", "p__p-2"]  # the same two tasks for both setups
    assert [e["task_id"] for e in cmp["left_out"]] == ["p__p-3"]
    assert "setup or evaluator error" in cmp["left_out"][0]["reason"]
    base, learn = cmp["by_setup"]["baseline"], cmp["by_setup"]["learning"]
    assert (base["eligible"], base["passes"], base["pass_rate_pct"]) == (2, 1, 50.0)
    assert (learn["eligible"], learn["passes"], learn["pass_rate_pct"]) == (2, 2, 100.0)
    assert learn["more_tasks_than_baseline"] == 1 and learn["points_vs_baseline"] == 50.0
    assert learn["infrastructure_errors"] == 1 and base["attempted"] == 3
    assert (
        cmp["by_setup"]["factory"]["active"] is False
    )  # the optional setup has no results: not part of the set
    rows = evaluation.summary_rows(settings)
    assert (
        rows[0]["pass_rate_pct"] == 50.0 and rows[1]["points"] == 50.0
    )  # the optional Factory row is hidden


def test_no_patch_and_timeout_stay_in_the_denominator(settings):
    _run(settings, "20261201T000001-a", 1, resolved=False, outcome="no_patch")
    _run(settings, "20261201T000002-b", 2, resolved=False, outcome="timeout")
    _run(settings, "20261201T000003-c", 3)
    base = evaluation.comparison(settings)["by_setup"]["baseline"]
    assert base["eligible"] == 3 and base["passes"] == 1 and base["pass_rate_pct"] == 33.3
    assert base["counts"]["no_patch"] == 1 and base["counts"]["timeout"] == 1


def test_workbook_summary_lists_the_tasks_left_out(settings, tmp_path):
    _run(settings, "20261201T000001-a", 1)
    _run(settings, "20261202T000001-d", 2, config=Configuration.LEARNING_FACTORY)
    paths = evaluation.export_results(settings, tmp_path / "out")
    strings = zipfile.ZipFile(paths["workbook"]).read("xl/sharedStrings.xml").decode()
    assert "Tasks left out of the comparison" in strings and "no counted result yet" in strings
    assert "percentage points" in strings


def test_optional_factory_setup_is_never_shown(settings, tmp_path):
    _run(settings, "20261201T000001-a", 1)
    _run(settings, "20261202T000001-d", 1, config=Configuration.LEARNING_FACTORY)
    # even with a counted result, the optional plain Factory is not shown in the Excel file or the graph
    _run(settings, "20261203T000001-e", 1, config=Configuration.FACTORY)
    assert [r["setup"] for r in evaluation.summary_rows(settings)] == [
        "Plain Copilot (baseline)",
        "Factory that learns and updates its kit",
    ]
    paths = evaluation.export_results(settings, tmp_path / "a")
    strings = zipfile.ZipFile(paths["workbook"]).read("xl/sharedStrings.xml").decode()
    assert "Factory %" not in strings and "Factory: result" not in strings
    assert "Factory that learns and updates its kit %" in strings
    assert ">Factory<" not in evaluation.curve_svg(settings)


def test_hidden_factory_results_do_not_shrink_the_eligible_tasks(settings):
    tasks = evaluation.task_order(settings)
    _run(settings, "20261201T000001-a", 1)
    _run(settings, "20261202T000001-d", 1, config=Configuration.LEARNING_FACTORY)
    # a stray result of the hidden plain Factory on another task must not make the comparison empty
    _run(settings, "20261203T000001-e", 2, config=Configuration.FACTORY)
    cmp = evaluation.comparison(settings)
    assert tasks[0] in cmp["eligible_tasks"]
