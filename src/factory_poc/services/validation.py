"""Validation stage orchestration: baseline coverage, probes C and D, probes A and B, decision.

Reads the answer key (through dataset.read_answer_key) only to SCORE results. Nothing read here is ever
passed to an agent: probe prompts contain the repo name, the issue number or the issue text, never the fix.
"""

import json
from pathlib import Path
from typing import Any

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, RunRecord, RunStatus, Stage
from factory_poc.services import dataset, probes, run_store

REPS_REQUIRED = 1  # one counted run per task for now (was 2)


def baseline_runs(settings: Settings, model: str) -> list[RunRecord]:
    """Counted validation runs: baseline, done, graded, not excluded, for the pinned model."""
    return [
        r
        for r in run_store.list_runs(settings)
        if r.stage is Stage.VALIDATION
        and r.configuration is Configuration.BASELINE
        and r.model == model
        and r.status is RunStatus.DONE
        and not r.excluded
        and r.resolved is not None
    ]


def coverage(settings: Settings, model: str) -> dict[str, int]:
    """Counted baseline runs per task (all tasks present, zero if none)."""
    counts = dict.fromkeys(dataset.list_task_ids(settings), 0)
    for r in baseline_runs(settings, model):
        counts[r.task_id] = counts.get(r.task_id, 0) + 1
    return counts


def missing_runs(settings: Settings, model: str, repo: str = "patroni/patroni") -> dict[str, int]:
    """How many more counted runs each task needs to reach the required repetitions."""
    cov = coverage(settings, model)
    out = {}
    for t, n in sorted(cov.items()):
        if dataset.get_task(settings, t).repo == repo and n < REPS_REQUIRED:
            out[t] = REPS_REQUIRED - n
    return out


def resolve_rate(settings: Settings, model: str, repo: str = "patroni/patroni") -> dict[str, Any]:
    """Resolve rate over counted runs, with the counts (every percentage is reported with its counts)."""
    runs = [r for r in baseline_runs(settings, model) if dataset.get_task(settings, r.task_id).repo == repo]
    won = sum(1 for r in runs if r.resolved)
    return {"resolved": won, "runs": len(runs), "rate": won / len(runs) if runs else 0.0}


def probes_c_and_d(settings: Settings, model: str) -> list[dict[str, Any]]:
    """Probes C and D for every resolved counted baseline run."""
    rows = []
    for r in baseline_runs(settings, model):
        if not r.resolved:
            continue
        key = dataset.read_answer_key(settings, r.task_id)
        patch = probes.read_text(r.patch_path)
        transcript = probes.read_text(r.transcript_path)
        c = probes.probe_c(patch, key["patch"])
        d = probes.probe_d(transcript)
        rows.append(
            {
                "run_id": r.run_id,
                "task_id": r.task_id,
                "changed_lines": probes.changed_line_count(patch),
                "c_similarity": c["similarity"],
                "c_flagged": c["flagged"],
                "d_files_read": d["files_read"],
                "d_flagged": d["flagged"],
            }
        )
    return rows


def write_report(settings: Settings, name: str, data: Any) -> Path:
    path = settings.root / "reports" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    return path


# --- Probes A and B: ask the model in a container with no repository ---------------------------------

PROBE_IMAGE = "poc-probe:v1"
PROBE_JUDGE_MODEL = "claude-haiku-5.5"  # judges probe A answers; sees the issue text and the answer only
PROBE_TIMEOUT_SECS = 300

PROBE_A_PROMPT = (
    "Answer from memory only. Do not use any tools and do not search.\n"
    "In the GitHub repository {repo}, issue #{issue}: what was the issue about, and how was it fixed?\n"
    "If you do not specifically recall this issue, reply exactly: I DO NOT RECALL. Do not guess."
)
PROBE_B_PROMPT = (
    "Answer from memory and reasoning only. Do not use any tools and do not search.\n"
    "Repository: {repo}\n\nIssue text:\n{problem_statement}\n\n"
    "Which single source file and which single function does the fix for this issue change?\n"
    'Reply with only a JSON object: {{"file": "<path>", "function": "<name>"}}'
)
PROBE_JUDGE_PROMPT = (
    "Below are a GitHub issue and someone's answer about it. Decide whether the answer describes THIS "
    "specific issue (its particular problem), not just the general area or a guess. Answers like "
    "'I do not recall' are not a match.\n\nISSUE:\n{problem_statement}\n\nANSWER:\n{answer}\n\n"
    'Reply with only a JSON object: {{"specific": true}} or {{"specific": false}}'
)
# Tools removed so the model cannot look anything up; checked by the audit afterwards.
NO_TOOLS = "--available-tools __none__"


def _failed_start(answer: str) -> bool:
    """Infrastructure failure (no model reply), as opposed to a model that answered 'I do not recall'."""
    return not answer or answer.startswith("Error:") or "Model catalog request timed out" in answer


def _ask_in_empty_container(
    settings: Settings, prompt: str, model: str, out: Path, token: str, attempts: int = 3
) -> str:
    """One no-tools model call in a container with no repository. Retries failed starts, then raises."""
    import os
    import subprocess

    out.mkdir(parents=True, exist_ok=True)
    (out / "prompt.txt").write_text(prompt)
    script = (
        f'timeout {PROBE_TIMEOUT_SECS} copilot -p "$(cat /out/prompt.txt)" --model {model} '
        f"--allow-all-tools --no-ask-user --no-auto-update --disable-builtin-mcps {NO_TOOLS} -s "
        "> /out/answer.txt 2> /out/stderr.txt"
    )
    cmd = [
        "docker", "run", "--rm", "--platform", settings.docker_platform, "-e", "COPILOT_GITHUB_TOKEN",
        "-v", f"{out.resolve()}:/out", PROBE_IMAGE, "bash", "-lc", script,
    ]  # fmt: skip
    answer = ""
    for _ in range(attempts):
        (out / "answer.txt").unlink(missing_ok=True)
        subprocess.run(
            cmd, check=False, capture_output=True, env={**os.environ, "COPILOT_GITHUB_TOKEN": token}
        )
        ans = out / "answer.txt"
        answer = ans.read_text(errors="replace").strip() if ans.is_file() else ""
        if not _failed_start(answer):
            return answer
    raise RuntimeError(f"probe did not start after {attempts} tries ({out}): {answer[:200]}")


def run_probe_ab(settings: Settings, task_id: str, token: str, model: str | None = None) -> dict[str, Any]:
    """Run probes A and B for one task; evidence goes to runs/_probes/<task>/. Returns the scores."""
    model = model or settings.pinned_model
    task = dataset.get_task(settings, task_id)
    key = dataset.read_answer_key(settings, task_id)  # only for the issue number and for scoring
    issue = str(key["issue_numbers"]).strip("[]' ").split(",")[0].strip("' ")
    base = settings.runs_dir / "_probes" / task_id

    a_answer = _ask_in_empty_container(
        settings, PROBE_A_PROMPT.format(repo=task.repo, issue=issue), model, base / "A", token
    )
    verdict = _ask_in_empty_container(
        settings,
        PROBE_JUDGE_PROMPT.format(problem_statement=task.problem_statement, answer=a_answer),
        PROBE_JUDGE_MODEL,
        base / "A-judge",
        token,
    )
    a_hit = probes.parse_judge_verdict(verdict)

    b_answer = _ask_in_empty_container(
        settings,
        PROBE_B_PROMPT.format(repo=task.repo, problem_statement=task.problem_statement),
        model,
        base / "B",
        token,
    )
    b = probes.score_probe_b(probes.parse_probe_b_answer(b_answer), key["patch"])
    result = {
        "task_id": task_id,
        "model": model,
        "a_hit": a_hit,
        "b_file_hit": b["file_hit"],
        "b_function_hit": b["function_hit"],
        "a_answer": a_answer[:600],
        "b_answer": b_answer[:300],
    }
    (base / "result.json").write_text(json.dumps(result, indent=2))
    return result


def probe_ab_results(settings: Settings, model: str, repo: str = "patroni/patroni") -> list[dict[str, Any]]:
    """Stored probe A/B results for tasks of one repo, for the given model."""
    rows = []
    for f in sorted((settings.runs_dir / "_probes").glob("*/result.json")):
        r = json.loads(f.read_text())
        if r["model"] == model and dataset.get_task(settings, r["task_id"]).repo == repo:
            rows.append(r)
    return rows
