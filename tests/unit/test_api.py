from fastapi.testclient import TestClient

from factory_poc.main import app

client = TestClient(app)


def test_health() -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_unknown_task_is_404() -> None:
    assert client.get("/api/tasks/nope").status_code == 404


def test_index_renders() -> None:
    r = client.get("/")
    assert r.status_code == 200 and "Copilot Factory POC" in r.text
