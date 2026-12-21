"""UI control: jobs are whitelisted, stop and exclude work, the kit viewer stays inside the kit."""

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from factory_poc.api.deps import get_settings
from factory_poc.config import Settings
from factory_poc.main import create_app
from factory_poc.schemas.models import RunRecord, RunStatus
from factory_poc.services import control, jobs, kitdocs, run_store


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "experiment").mkdir()
    (tmp_path / "experiment" / "protocol.yaml").write_text("model:\n  copilot: pinned-model\n")
    (tmp_path / "kit" / "skills").mkdir(parents=True)
    (tmp_path / "kit" / "INDEX.md").write_text("index")
    (tmp_path / "kit" / "skills" / "a.md").write_text("skill a")
    (tmp_path / "secret.txt").write_text("nope")
    return Settings(root=tmp_path)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def _record(settings: Settings, rid: str, status: RunStatus) -> RunRecord:
    r = RunRecord(run_id=rid, task_id="t", arm="copilot", model="pinned-model", status=status)
    run_store.save(settings, r)
    return r


def test_unknown_job_kind_is_refused(client: TestClient) -> None:
    r = client.post("/api/jobs", json={"kind": "rm -rf /"})
    assert r.status_code == 422


def test_job_needs_task_id_and_rejects_odd_ids(client: TestClient) -> None:
    assert client.post("/api/jobs", json={"kind": "preflight"}).status_code == 422
    assert client.post("/api/jobs", json={"kind": "preflight", "arg": "a; ls"}).status_code == 422


def test_job_runs_and_logs(settings: Settings) -> None:
    job = jobs.start(settings, "validation-status")
    for _ in range(100):
        if jobs.load(settings, job.job_id).status != "running":
            break
        time.sleep(0.1)
    done = jobs.load(settings, job.job_id)
    assert done.status in ("done", "failed")  # it ran and finished; the log exists either way
    assert done.ended_at is not None
    assert (settings.jobs_dir / job.job_id / "log.txt").exists()


def test_stop_cancels_a_run_and_it_never_counts(settings: Settings) -> None:
    _record(settings, "r1", RunStatus.QUEUED)
    out = control.stop_run(settings, "r1")
    assert out.status is RunStatus.CANCELLED
    with pytest.raises(ValueError):
        control.stop_run(settings, "r1")  # nothing left to stop


def test_exclude_requires_a_reason_and_can_be_undone(client: TestClient, settings: Settings) -> None:
    _record(settings, "r2", RunStatus.DONE)
    assert client.post("/api/runs/r2/exclude", json={"reason": " "}).status_code == 422
    assert client.post("/api/runs/r2/exclude", json={"reason": "host slept"}).json()["excluded"] is True
    assert client.post("/api/runs/r2/include").json()["exclusion_reason"] is None


def test_orphaned_active_runs_are_failed_at_startup(settings: Settings) -> None:
    _record(settings, "r3", RunStatus.RUNNING)
    assert control.recover_orphans(settings) == 1
    assert run_store.load(settings, "r3").status is RunStatus.FAILED


def test_kit_viewer_cannot_leave_the_kit(client: TestClient) -> None:
    assert client.get("/api/kit/file", params={"path": "skills/a.md"}).json()["text"] == "skill a"
    for bad in ("../secret.txt", "/etc/passwd", ".git/config"):
        assert client.get("/api/kit/file", params={"path": bad}).status_code == 404


def test_kit_page_says_it_follows_warp_factories(client: TestClient) -> None:
    html = client.get("/kit").text
    assert "Same as Warp factories" in html and "docs.warp.dev/factories/factory-skills" in html
    assert all(
        len(row) == 4 and row[3] for row in kitdocs.WARP_MAP
    )  # every row says why it is the same or different
    assert "Why" in html and "AI judge is an opinion" in html
    note = client.get("/api/kit/file", params={"path": "skills/a.md"}).json()["about"]
    assert "Warp" in note["warp"]  # every file under skills/ carries the Warp layout note


def test_kit_page_explains_itself_to_a_non_technical_reader(client: TestClient) -> None:
    html = client.get("/kit").text
    expected = (
        "What this project is doing",
        "What the kit means",
        "Start here (in plain words)",
        "How the kit is used",
        "The two loops, step by step",
        "Inner loop: fixing one bug",
        "Outer loop: learning across bugs",
        "Patroni in plain words",
        "How the kit is specific to Patroni",
        "Words used on this page",
    )
    for text in expected:
        assert text in html
    assert [n.split(".")[0] for n, _ in kitdocs.INNER_STEPS] == [str(i) for i in range(1, 8)]
    assert [n.split(".")[0] for n, _ in kitdocs.OUTER_STEPS] == [str(i) for i in range(1, 8)]
    assert "gate" not in html.lower().replace("gate_", "")  # the Kit page no longer talks about gates
    # the two-layer table: part, generic layer, Patroni layer, explanation; terms carry a meaning in brackets
    assert all(len(row) == 4 for row in kitdocs.SPECIFIC_TABLE)
    cells = " ".join(" ".join(row) for row in kitdocs.SPECIFIC_TABLE)
    for term in (
        "HA (high availability",
        "DCS (distributed config store",
        "Failsafe (",
        "pending_restart (a flag",
    ):
        assert term in cells
    assert "Generic layer (any project)" in html and "Patroni layer (only Patroni)" in html
    assert "How the two layers run together" in html and len(kitdocs.SPECIFIC_STEPS) == 6
    for rel in kitdocs.PACK:  # every Patroni page has an easy-words line
        assert rel in kitdocs.SIMPLE_PACK
    for name in ("ha-change", "dcs-backends", "new-setting", "old-python"):  # and every Patroni skill
        assert kitdocs.about(f"skills/patroni-{name}/SKILL.md")["simple"].startswith("Patroni only")


def test_every_page_renders_on_an_empty_install(client: TestClient) -> None:
    for url in ("/", "/tasks", "/runs", "/experiment", "/kit", "/jobs", "/system"):
        assert client.get(url).status_code == 200, url


def test_batch_validates_task_ids_first(client: TestClient, settings: Settings) -> None:
    assert client.post("/api/runs/batch", json={"task_ids": ["nope"]}).status_code == 404


def test_truncated_image_records_mean_no_verified_images(settings: Settings) -> None:
    from factory_poc.services import images

    (settings.root / "experiment" / "images.json").write_text("")  # what a full disk leaves behind
    assert images.load_records(settings) == {}


def test_basic_auth_when_configured(monkeypatch):
    from fastapi.testclient import TestClient

    from factory_poc import config

    monkeypatch.setenv("POC_UI_USER", "u")
    monkeypatch.setenv("POC_UI_PASSWORD", "p")
    config.get_settings.cache_clear()
    from factory_poc.main import create_app

    c = TestClient(create_app())
    assert c.get("/").status_code == 401
    assert c.get("/api/health").status_code == 200
    assert c.get("/", auth=("u", "wrong")).status_code == 401
    assert c.get("/", auth=("u", "p")).status_code == 200
    config.get_settings.cache_clear()


def test_preflight_page_and_api_render(client):
    r = client.get("/preflight")
    assert r.status_code == 200
    body = client.get("/api/preflight").json()
    assert {"total", "ok", "flaky", "excluded", "none", "rows"} <= body.keys()


def test_run_page_shows_factory_checks(client: TestClient, settings: Settings) -> None:
    _record(settings, "r1", RunStatus.DONE)
    ev = {
        "gates": {
            "G1": {"status": "fail", "detail": "no test was added"},
            "G5": {"status": "pass", "detail": "ok"},
        },
        "repair_rounds": 1,
        "cost": {"calls": 3, "credits": 42},
        "root_cause": "The slot was dropped too early.",
        "review": {"approved": False, "reasons": ["hides the error"]},
    }
    (run_store.run_dir(settings, "r1") / "evidence.json").write_text(json.dumps(ev))
    html = client.get("/runs/r1").text
    assert "Factory checks" in html and "no test was added" in html and "hides the error" in html


def test_run_report_explains_steps_checks_and_grading(client: TestClient, settings: Settings) -> None:
    r = RunRecord(
        run_id="r2",
        task_id="t",
        arm="copilot",
        model="m",
        status=RunStatus.DONE,
        configuration="factory",
        resolved=False,
    )
    run_store.save(settings, r)
    d = run_store.run_dir(settings, "r2")
    ev = {
        "verdict": {"ready": True, "reason": "all key checks hold", "ready_basis": "proven"},
        "gates": {"G1": {"status": "pass", "detail": "ok"}, "G5": {"status": "pass", "detail": "ok"}},
        "repair_rounds": 1,
        "cost": {"calls": 3, "credits": 42, "minutes": 4.2},
        "root_cause": "The slot was dropped too early.",
        "review": {"approved": True, "reasons": ["small and sound"]},
        "patch_summary": {"files": ["a.py"], "lines_added": 3, "lines_removed": 1},
        "problem_statement": "Sync standby is chosen wrongly.",
    }
    (d / "evidence.json").write_text(json.dumps(ev))
    events = [
        {"t": 60, "phase": "implement", "rc": 0, "secs": 60.0, "credits": 15.0},
        {"t": 61, "phase": "gates", "round": 0, "failed": ["G5"]},
        {"t": 80, "phase": "repair-1", "rc": 0, "secs": 19.0, "credits": 6.0},
    ]
    (d / "driver_events.json").write_text(json.dumps(events))
    html = client.get("/runs/r2/report").text
    assert "Said ready, but wrong" in html  # factory said ready, hidden tests failed
    assert "AI repairs what was found" in html and "The six checks" in html
    assert "The slot was dropped too early." in html and "The grader" in html
    assert client.get("/runs/r2").status_code == 200 and "/runs/r2/report" in client.get("/runs/r2").text
    assert client.get("/runs/nope/report").status_code == 404


def test_runbook_page_and_mode_selector(client: TestClient) -> None:
    html = client.get("/runbook").text
    assert "Start a run" in html and "Plain-language report" in html and "Recording the demo video" in html
    assert 'href="/runbook"' in html  # in the navigation
    tasks = client.get("/tasks").text
    assert "Factory practice run" not in tasks and "Plain Copilot (baseline, counted)" in tasks
    assert (
        "job('build-all')" not in tasks and "job('build-image'" not in tasks
    )  # image building is switched off
    assert (
        "<button disabled" in tasks and "job('record-images')" not in tasks
    )  # recording is switched off too


def test_batch_accepts_configuration_and_stage(client: TestClient) -> None:
    r = client.post(
        "/api/runs/batch", json={"task_ids": ["nope"], "configuration": "factory", "stage": "learning_dev"}
    )
    assert r.status_code == 404  # unknown task, but the new fields were accepted
    bad = client.post("/api/runs/batch", json={"task_ids": ["x"], "configuration": "bogus"})
    assert bad.status_code == 422


def test_every_kit_file_and_folder_has_a_one_line_note() -> None:
    from factory_poc.services import kitdocs

    for rel in (
        "INDEX.md",
        "skills/reproduce/SKILL.md",
        "knowledge/layout.md",
        "checks/lint.sh",
        "knowledge/new-lesson.md",
    ):
        line = kitdocs.oneline(rel)
        assert line and "\n" not in line and len(line) <= 120
    assert set(kitdocs.FOLDER_LINES) == {"top", "skills", "companion", "knowledge", "checks"}


def test_every_kit_file_says_in_easy_words_which_step_uses_it() -> None:
    from factory_poc.services import kitdocs

    for rel in (
        "INDEX.md",
        "skills/ready/SKILL.md",
        "checks/siblings.sh",
        "knowledge/layout.md",
        "knowledge/new-lesson.md",
    ):
        a = kitdocs.about(rel)
        assert a["simple"] and "Step" in a["step"]
    assert [n.split(".")[0] for n, _, _ in kitdocs.STEPS] == ["1", "2", "3", "4", "5", "6"]
