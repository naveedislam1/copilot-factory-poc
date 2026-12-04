"""The code's location in the container is a parameter, and today's value gives today's exact prompt."""

from pathlib import Path

import yaml

from factory_poc.config import Settings
from factory_poc.driver import driver as d

ROOT = Path(__file__).resolve().parents[2]
GATES = {g: {"status": "pass", "detail": "ok"} for g in ("G1", "G2", "G3", "G5", "G6")}


def test_default_repo_path_is_testbed() -> None:
    assert Settings().repo_path == "/testbed"
    assert d.Config().repo == Path("/testbed")


def test_implement_prompt_uses_the_given_path_and_testbed_is_unchanged() -> None:
    assert d.implement_prompt("ISSUE", "/testbed").startswith(
        "Resolve the following issue in the repository at /testbed.\n\nWork like a careful engineer"
    )
    assert "at /work/repo.\n" in d.implement_prompt("ISSUE", "/work/repo")
    assert "/testbed" not in d.implement_prompt("ISSUE", "/work/repo")


def test_review_prompt_uses_the_given_path() -> None:
    args = ("ISSUE", "diff", GATES, "tail", "rc")
    assert "Do NOT modify any file under /testbed or /kit." in d.review_prompt(*args, "/testbed")
    other = d.review_prompt(*args, "/work/repo")
    assert "under /work/repo or /kit." in other and "/testbed" not in other


def test_baseline_wrapper_is_a_template_that_renders_to_the_same_text() -> None:
    want = (
        "Resolve the following issue in the repository at /testbed. "
        "Make your changes to the source code.\n\nISSUE"
    )
    s = Settings()
    assert s.prompt_wrapper.format(repo_path=s.repo_path, problem_statement="ISSUE") == want
    proto = yaml.safe_load((ROOT / "experiment" / "protocol.yaml").read_text())["prompt_wrapper"]
    assert proto.format(repo_path="/testbed", problem_statement="ISSUE").strip() == want
