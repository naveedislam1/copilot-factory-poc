"""Step 7: clusters are drafted from issue text only, edited by a person, then frozen with a hash."""

import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from factory_poc.api.deps import get_settings
from factory_poc.config import Settings
from factory_poc.main import create_app
from factory_poc.schemas.models import Task
from factory_poc.services import clustering


def _task(i: int, repo: str = "patroni/patroni") -> Task:
    return Task(
        instance_id=f"patroni__patroni-{i}",
        repo=repo,
        created_at=f"2025-0{i}-01T00:00:00Z",
        base_commit="abc",
        problem_statement=f"# Issue {i}\nsomething is wrong with part {i}",
        docker_image="img",
    )


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "experiment").mkdir()
    (tmp_path / "experiment" / "protocol.yaml").write_text("model:\n  copilot: pinned-model\n")
    (tmp_path / "tasks").mkdir()
    for i in (1, 2, 3, 4):
        (tmp_path / "tasks" / f"patroni__patroni-{i}.json").write_text(_task(i).model_dump_json())
    other = _task(9, repo="reata/sqllineage")
    (tmp_path / "tasks" / "patroni__patroni-9.json").write_text(other.model_dump_json())
    return Settings(root=tmp_path)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


ANSWER = json.dumps(
    {
        "clusters": [
            {
                "name": "B group",
                "description": "later",
                "task_ids": ["patroni__patroni-4", "patroni__patroni-3"],
            },
            {
                "name": "A group",
                "description": "earlier",
                "task_ids": ["patroni__patroni-2", "patroni__patroni-1"],
            },
        ]
    }
)


def test_prompt_uses_only_agent_visible_text_for_patroni_tasks(settings: Settings) -> None:
    tasks = clustering.patroni_tasks(settings)
    assert [t.instance_id for t in tasks] == [f"patroni__patroni-{i}" for i in (1, 2, 3, 4)]  # no sqllineage
    prompt = clustering.build_prompt(tasks)
    assert "something is wrong with part 3" in prompt and "patroni__patroni-9" not in prompt


def test_draft_is_ordered_oldest_first_and_tasks_inside_too(settings: Settings) -> None:
    out = clustering.parse_draft("Sure! " + ANSWER + " done", clustering.patroni_tasks(settings))
    assert [c.name for c in out] == ["A group", "B group"]  # the cluster with the oldest task comes first
    assert out[0].task_ids == ["patroni__patroni-1", "patroni__patroni-2"] and out[0].order == 1
    assert out[1].task_ids == ["patroni__patroni-3", "patroni__patroni-4"]


def test_missing_repeated_and_unknown_tasks_are_handled(settings: Settings) -> None:
    raw = [
        {"name": "X", "task_ids": ["patroni__patroni-1", "patroni__patroni-1", "nope"]},
        {"name": "Y", "task_ids": ["patroni__patroni-2"]},
    ]
    out = clustering.normalise(raw, clustering.patroni_tasks(settings))
    assert out[0].task_ids == ["patroni__patroni-1"]  # repeat and unknown id dropped
    assert out[-1].name == "Unsorted" and out[-1].task_ids == ["patroni__patroni-3", "patroni__patroni-4"]
    assert clustering.problems(out, clustering.patroni_tasks(settings))  # cannot freeze with Unsorted
    for bad in ("no json here", '{"clusters": []}', "{not json}"):
        with pytest.raises(ValueError):
            clustering.parse_draft(bad, clustering.patroni_tasks(settings))


def test_freeze_writes_a_hash_refuses_incomplete_drafts_and_never_overwrites(settings: Settings) -> None:
    tasks = clustering.patroni_tasks(settings)
    with pytest.raises(ValueError, match="no draft"):
        clustering.freeze(settings)
    clustering.write_draft(
        settings, clustering.normalise([{"name": "X", "task_ids": ["patroni__patroni-1"]}], tasks), "ai"
    )
    with pytest.raises(ValueError, match="cannot freeze"):  # the leftover Unsorted cluster
        clustering.freeze(settings)
    clustering.write_draft(settings, clustering.parse_draft(ANSWER, tasks), "ai")
    frozen = clustering.freeze(settings)
    assert len(frozen["content_sha256"]) == 64
    assert clustering.read_frozen(settings)["intact"] is True
    with pytest.raises(ValueError, match="already frozen"):
        clustering.freeze(settings)
    with pytest.raises(ValueError, match="frozen"):
        clustering.save_edits(settings, [])


def test_tampering_with_the_frozen_file_is_detected_and_tasks_read_their_cluster(settings: Settings) -> None:
    from factory_poc.services import dataset

    tasks = clustering.patroni_tasks(settings)
    clustering.write_draft(settings, clustering.parse_draft(ANSWER, tasks), "ai")
    clustering.freeze(settings)
    t = dataset.get_task(settings, "patroni__patroni-3")
    assert t.cluster_id == "c2" and t.order_in_cluster == 1
    doc = yaml.safe_load(clustering.frozen_path(settings).read_text())
    doc["clusters"][0]["name"] = "changed after the fact"
    clustering.frozen_path(settings).write_text(yaml.safe_dump(doc))
    assert clustering.read_frozen(settings)["intact"] is False


def test_draft_calls_the_model_once_with_no_answers_and_saves_it(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from factory_poc.services import validation

    seen = {}

    def fake(_s: Settings, prompt: str, model: str, out: Path, token: str) -> str:
        seen.update(prompt=prompt, model=model)
        return ANSWER

    monkeypatch.setattr(validation, "_ask_in_empty_container", fake)
    out = clustering.draft(settings, "tok")
    assert len(out) == 2 and seen["model"] == "pinned-model" and "Issue 2" in seen["prompt"]
    assert clustering.read_draft(settings)["source"] == "ai"


def test_api_edit_then_freeze_and_page(client: TestClient, settings: Settings) -> None:
    tasks = clustering.patroni_tasks(settings)
    clustering.write_draft(settings, clustering.parse_draft(ANSWER, tasks), "ai")
    page = client.get("/clusters").text
    assert "A group" in page and "Freeze clusters" in page
    moved = {
        "clusters": [
            {
                "name": "One",
                "description": "d",
                "task_ids": ["patroni__patroni-1", "patroni__patroni-2", "patroni__patroni-3"],
            },
            {"name": "Two", "description": "d", "task_ids": ["patroni__patroni-4"]},
        ]
    }
    assert client.put("/api/clusters/draft", json=moved).status_code == 200
    assert client.post("/api/clusters/freeze").status_code == 200
    assert client.post("/api/clusters/freeze").status_code == 409  # never frozen twice
    assert client.put("/api/clusters/draft", json=moved).status_code == 409
    html = client.get("/clusters").text
    assert "Frozen" in html and "file matches its fingerprint" in html
    assert client.get("/api/clusters").json()["frozen"]["clusters"][1]["task_ids"] == ["patroni__patroni-4"]
