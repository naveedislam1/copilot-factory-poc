"""The answer key may only be read by modules that score results; never by anything an agent can reach."""

from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "factory_poc"
ALLOWED = {
    "services/dataset.py",  # splits the dataset, defines read_answer_key
    "services/grader.py",  # official grading
    "services/guard.py",  # compares lessons with the answer key; reports only which rule fired
    "services/reference.py",  # collects the reference of a scored task, after scoring only, and filters leaks
    "services/validation.py",  # scores probes and baseline runs
    "config.py",  # defines answer_key_dir
}


# Identifiers and paths that give access. Docstrings that merely mention the folder are fine.
CODE_REFERENCES = ("read_answer_key", "answer_key_dir", "dataset.jsonl", "/answer-key")


def test_only_scoring_modules_touch_the_answer_key() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        text = path.read_text()
        if rel not in ALLOWED and any(name in text for name in CODE_REFERENCES):
            offenders.append(rel)
    assert offenders == []


def test_agent_runner_and_routers_never_mount_or_return_it() -> None:
    for rel in (
        "services/agent_runner.py",
        "api/routers/runs.py",
        "api/routers/tasks.py",
        "api/routers/pages.py",
    ):
        text = (SRC / rel).read_text()
        assert not any(name in text for name in CODE_REFERENCES), rel
