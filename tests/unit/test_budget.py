"""The total spending cap: counted from every run's usage, enforced at the queue and before a run starts."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from factory_poc.api.deps import get_settings
from factory_poc.config import Settings
from factory_poc.main import create_app
from factory_poc.schemas.models import RunRecord, RunStatus, Usage
from factory_poc.services import budget, run_store


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "experiment").mkdir()
    (tmp_path / "experiment" / "protocol.yaml").write_text("model:\n  copilot: pinned-model\n")
    return Settings(root=tmp_path)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def _usage(credits: float) -> Usage:
    return Usage(
        ai_credits=credits, usd_estimate=credits / 100, input_total=1, cache_read=0, cache_write=0,
        output=1, reasoning=0, model_calls=1, tool_calls=1,
    )  # fmt: skip


def _run(settings: Settings, rid: str, status: RunStatus, credits: float | None = None) -> None:
    r = RunRecord(run_id=rid, task_id="t", arm="copilot", model="m", status=status)
    if credits is not None:
        r.usage = _usage(credits)
    run_store.save(settings, r)


def test_snapshot_counts_every_run_and_reserves_for_waiting_ones(settings: Settings) -> None:
    s = settings.model_copy(update={"budget_credits_total": 100, "budget_estimate_per_run": 10})
    _run(s, "a", RunStatus.DONE, 20.5)
    _run(s, "b", RunStatus.FAILED, 4.5)  # failed runs cost money too
    _run(s, "c", RunStatus.QUEUED)
    b = budget.snapshot(s)
    assert b["spent"] == 25.0 and b["reserved"] == 10.0 and b["remaining"] == 65.0 and b["waiting"] == 1


def test_queue_is_refused_when_the_cap_would_be_passed(settings: Settings) -> None:
    s = settings.model_copy(update={"budget_credits_total": 50, "budget_estimate_per_run": 10})
    _run(s, "a", RunStatus.DONE, 35)
    budget.check_can_queue(s, 1)  # 35 + 10 = 45 fits
    with pytest.raises(budget.BudgetExceeded, match="budget cap reached"):
        budget.check_can_queue(s, 2)  # 35 + 20 = 55 does not


def test_a_queued_run_does_not_start_after_the_cap_is_reached(settings: Settings) -> None:
    s = settings.model_copy(update={"budget_credits_total": 30})
    _run(s, "a", RunStatus.DONE, 30)
    with pytest.raises(budget.BudgetExceeded):
        budget.check_can_start(s)
    budget.check_can_start(settings.model_copy(update={"budget_credits_total": 31}))


def test_cap_of_zero_means_no_cap(settings: Settings) -> None:
    s = settings.model_copy(update={"budget_credits_total": 0})
    _run(s, "a", RunStatus.DONE, 9999)
    budget.check_can_queue(s, 50)
    budget.check_can_start(s)
    assert budget.snapshot(s)["enabled"] is False


def test_api_and_pages_show_the_budget(client: TestClient) -> None:
    assert {"total", "spent", "remaining", "pct"} <= client.get("/api/budget").json().keys()
    assert "Spending cap" in client.get("/").text
    assert "Spending cap" in client.get("/experiment").text


def test_batch_api_refuses_a_batch_that_does_not_fit(settings: Settings) -> None:
    s = settings.model_copy(update={"budget_credits_total": 50, "budget_estimate_per_run": 30})
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: s
    r = TestClient(app).post("/api/runs/batch", json={"task_ids": ["a", "b"]})
    assert r.status_code == 422 and "budget cap reached" in r.json()["detail"]
