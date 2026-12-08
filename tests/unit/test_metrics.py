# ruff: noqa: E501
"""Step 10: metrics are deterministic and count only the right runs."""

import json

from fastapi.testclient import TestClient
from test_lessons import settings as settings  # noqa: F401  (shared fixture)

from factory_poc.api.deps import get_settings
from factory_poc.config import Settings
from factory_poc.main import create_app
from factory_poc.schemas.models import (
    Configuration,
    Lesson,
    LessonKind,
    LessonStatus,
    RunRecord,
    RunStatus,
    Stage,
    Usage,
)
from factory_poc.services import lessons, metrics, run_store


def _r(
    s: Settings,
    rid: str,
    task: int,
    cfg: Configuration,
    resolved: bool,
    stage: Stage = Stage.MAIN,
    **kw: object,
) -> None:
    rec = RunRecord(run_id=rid, task_id=f"patroni__patroni-{task}", arm="copilot", model="m", configuration=cfg, stage=stage,
                    status=kw.get("status", RunStatus.DONE), resolved=resolved, ready=None if cfg is Configuration.BASELINE else True,
                    removed_lesson_id=kw.get("removed"),
                    usage=Usage(ai_credits=10, usd_estimate=0.1, input_total=1, cache_read=0, cache_write=0, output=1, reasoning=0, model_calls=1, tool_calls=1))  # fmt: skip
    if kw.get("excluded"):
        rec.exclude("bad setup")
    run_store.save(s, rec)


B, F, L = Configuration.BASELINE, Configuration.FACTORY, Configuration.LEARNING_FACTORY


def test_gain_categories_and_pass_rates(settings: Settings) -> None:  # noqa: F811
    _r(settings, "b1", 1, B, False)
    _r(settings, "f1", 1, F, True)  # structure gain  # noqa: E702
    _r(settings, "b2", 2, B, True)
    _r(settings, "f2", 2, F, False)  # regression  # noqa: E702
    _r(settings, "b3", 3, B, True)
    _r(settings, "f3", 3, F, True)  # unchanged  # noqa: E702
    m = metrics.compute(settings)
    assert m["gains"]["structure"] == {"gain": 1, "unchanged": 1, "regression": 1, "not comparable": 1}
    assert (
        m["summary"]["baseline"]["resolve_rate_pct"] == 67
        and m["summary"]["factory"]["resolve_rate_pct"] == 67
    )
    assert m["summary"]["factory"]["credits"] == 30.0


def test_practice_excluded_failed_and_removal_runs_are_never_counted(settings: Settings) -> None:  # noqa: F811
    _r(settings, "a", 1, F, True, Stage.LEARNING_DEV)
    _r(settings, "b", 1, F, True, excluded=True)
    _r(settings, "c", 1, F, True, status=RunStatus.FAILED)
    _r(settings, "d", 1, F, True, Stage.REMOVAL_CHECK)
    m = metrics.compute(settings)
    assert m["summary"]["factory"]["runs"] == 0
    assert [e["run_id"] for e in m["excluded_runs"]] == ["b"]


def test_learning_gain_attribution_and_curve(settings: Settings) -> None:  # noqa: F811
    _r(settings, "f1", 1, F, False)
    _r(settings, "f2", 2, F, False)  # noqa: E702
    les = Lesson(lesson_id="L001", source_task_ids=["patroni__patroni-1"], source_run_ids=["f1"],
                 kind=LessonKind.KNOWLEDGE, files=[], status=LessonStatus.APPROVED, trigger_task_id="patroni__patroni-1", title="check slots")  # fmt: skip
    lessons.save(settings, les)
    _r(settings, "l2", 2, L, True)  # task 2 comes after task 1
    m = metrics.compute(settings)
    row = next(r for r in m["tasks"] if r["task_id"] == "patroni__patroni-2")
    assert row["learning_category"] == "gain" and "removal check not run yet" in row["attribution"]
    assert [p["lessons_in_kit"] for p in m["curve"]] == [
        1,
        1,
        1,
        1,
    ]  # the lesson is in the kit from task 1 on
    _r(settings, "rc", 2, F, False, Stage.REMOVAL_CHECK, removed="L001")
    assert metrics.compute(settings)["tasks"][1]["attribution"].startswith("confirmed")


def test_a_gain_with_no_earlier_lesson_is_not_attributed(settings: Settings) -> None:  # noqa: F811
    _r(settings, "f3", 3, F, False)
    _r(settings, "l3", 3, L, True)  # noqa: E702
    row = next(r for r in metrics.compute(settings)["tasks"] if r["task_id"] == "patroni__patroni-3")
    assert row["learning_category"] == "gain" and row["attribution"].startswith("no lesson")


def test_results_page_renders_with_an_approved_lesson(settings: Settings) -> None:  # noqa: F811
    les = Lesson(lesson_id="L001", source_task_ids=[], source_run_ids=[], kind=LessonKind.KNOWLEDGE, files=[], status=LessonStatus.APPROVED, trigger_task_id="patroni__patroni-1", title="x")  # fmt: skip
    lessons.save(settings, les)
    _r(settings, "f1", 1, F, False)
    _r(settings, "l2", 2, L, True)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    page = TestClient(app).get("/results")
    assert page.status_code == 200 and "L001" in page.text


def test_identical_output_on_rerun_and_page_and_api(settings: Settings) -> None:  # noqa: F811
    _r(settings, "b1", 1, B, False)
    _r(settings, "f1", 1, F, True)
    _r(settings, "l1", 1, L, True)  # noqa: E702
    assert json.dumps(metrics.compute(settings), sort_keys=True) == json.dumps(
        metrics.compute(settings), sort_keys=True
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    c = TestClient(app)
    assert c.get("/api/metrics").json()["summary"]["factory"]["runs"] == 1
    page = c.get("/results")
    assert page.status_code == 200 and "Improvement curve" in page.text and "<path" in page.text
    assert "How many problems were fixed" in page.text and "Task by task: what was fixed" in page.text


def test_pinned_model_baseline_from_validation_counts_but_other_models_do_not(settings: Settings) -> None:  # noqa: F811
    pinned = settings.pinned_model
    for rid, model, ok in (("v1", pinned, True), ("v2", "some-other-model", True)):
        rec = RunRecord(run_id=rid, task_id="patroni__patroni-1", arm="copilot", model=model, configuration=B,
                        stage=Stage.VALIDATION, status=RunStatus.DONE, resolved=ok)  # fmt: skip
        run_store.save(settings, rec)
    assert metrics.compute(settings)["summary"]["baseline"]["runs"] == 1


def test_curve_keeps_its_data_but_the_page_shows_only_baseline_and_learning(settings: Settings) -> None:  # noqa: F811
    _r(settings, "b1", 1, B, False)
    _r(settings, "f1", 1, F, False)
    _r(settings, "l1", 1, L, True)
    _r(settings, "b2", 2, B, True)
    _r(settings, "f2", 2, F, True)
    _r(settings, "l2", 2, L, True)
    curve = metrics.compute(settings)["curve"]
    assert [(p["baseline_cum_pct"], p["factory_cum_pct"], p["learning_cum_pct"]) for p in curve[:2]] == [
        (0, 0, 100),
        (50, 50, 100),
    ]
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    text = TestClient(app).get("/results").text
    assert "+50 points" in text and "vs plain Copilot" in text
    assert "fixed factory" not in text and "Factory vs plain Copilot" not in text
