"""Shared test setup."""

import pytest

from factory_poc.services import reference


@pytest.fixture(autouse=True)
def _no_github(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach the real GitHub API: a PR that cannot be fetched is recorded as unavailable."""

    def down(url: str):
        raise OSError("network is off in tests")

    monkeypatch.setattr(reference, "_github_fetch", down)
