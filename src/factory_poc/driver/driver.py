#!/usr/bin/env python3
"""Inner-loop driver: runs inside the run container, mounted read-only at /driver.

Design: docs/2026-11-25-inner-loop-design.md. The harness owns this script and the kit does not,
so the improver can change the knowledge the agent uses but never the rules of the loop.

Phases: implement (Copilot) -> measure gates (script) -> review (fresh Copilot) -> up to two repair
rounds -> verdict + evidence + patch. Gates are measured here from files and exit codes, never
self-reported by the model. Nothing here reads the answer key (it is not mounted in the container).

Standard library only, so it runs on whatever Python the task image has.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MIN_CALL_CREDITS = 30  # the Copilot CLI refuses --max-ai-credits below this
SAFETY_SECS = 45  # kept free at the end of the wall clock for the verdict and the patch
MIN_PHASE_SECS = 60  # a Copilot call with less time than this is skipped, not started
BLOCKING = ("G1", "G2", "G3", "G5", "G6", "G7")
KIT_PATH_RE = re.compile(r"/kit/([A-Za-z0-9_./-]+\.(?:md|sh))")
JUNK_DIRS = ("__pycache__", ".pytest_cache")


def _f(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


@dataclass
class Config:
    repo: Path = Path("/testbed")
    out: Path = Path("/out")
    kit: Path = Path("/kit")
    base_commit: str = ""
    model: str = ""
    kit_version: str = ""
    run_id: str = ""
    task_id: str = ""
    cluster_id: str | None = None
    copilot: str = "copilot"
    total_secs: float = 1740.0
    implement_secs: float = 1080.0
    review_secs: float = 240.0
    repair_secs: float = 420.0  # shared by all repair rounds
    credits_total: float = 250.0
    credits_implement: float = 100.0
    credits_review: float = 40.0
    credits_repair: float = 40.0
    max_repairs: int = 2

    @property
    def scratch(self) -> Path:
        return self.out / "scratch"

    @classmethod
    def from_env(cls) -> Config:
        e = os.environ
        return cls(
            repo=Path(e.get("DRIVER_REPO", "/testbed")),
            out=Path(e.get("DRIVER_OUT", "/out")),
            kit=Path(e.get("DRIVER_KIT", "/kit")),
            base_commit=e["DRIVER_BASE_COMMIT"],
            model=e.get("DRIVER_MODEL", ""),
            kit_version=e.get("DRIVER_KIT_VERSION", ""),
            run_id=e.get("DRIVER_RUN_ID", ""),
            task_id=e.get("DRIVER_TASK_ID", ""),
            cluster_id=e.get("DRIVER_CLUSTER_ID") or None,
            copilot=e.get("DRIVER_COPILOT", "copilot"),
            total_secs=_f("DRIVER_TOTAL_SECS", 1740),
            implement_secs=_f("DRIVER_IMPLEMENT_SECS", 1080),
            review_secs=_f("DRIVER_REVIEW_SECS", 240),
            repair_secs=_f("DRIVER_REPAIR_SECS", 420),
            credits_total=_f("DRIVER_CREDITS_TOTAL", 250),
            credits_implement=_f("DRIVER_CREDITS_IMPLEMENT", 100),
            credits_review=_f("DRIVER_CREDITS_REVIEW", 40),
            credits_repair=_f("DRIVER_CREDITS_REPAIR", 40),
            max_repairs=int(_f("DRIVER_MAX_REPAIRS", 2)),
        )


# ---------------------------------------------------------------- process helpers


def run_group(
    cmd: list[str], cwd: Path, timeout: float, env: dict[str, str] | None = None
) -> tuple[int, str]:
    """Run a command in its own process group and kill the whole group on timeout. Returns (rc, output)."""
    proc = subprocess.Popen(  # noqa: S603
        cmd, cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        out, _ = proc.communicate()
        rc = 124
    return rc, out.decode("utf-8", "replace")


def tail(text: str, n: int = 60) -> str:
    return "\n".join(text.splitlines()[-n:])


def git(cfg: Config, *args: str) -> tuple[int, str]:
    return run_group(["git", *args], cfg.repo, 120)


# ---------------------------------------------------------------- repository state


def is_test_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith("tests/") or name.startswith("test_") or name.endswith("_test.py")


def clean_junk(cfg: Config) -> None:
    """Remove interpreter and pytest caches so they never show up as stray files."""
    for junk in JUNK_DIRS:
        for p in cfg.repo.rglob(junk):
            if ".git" not in p.parts:
                shutil.rmtree(p, ignore_errors=True)


def normalise(cfg: Config) -> None:
    """If the agent committed despite the instructions, fold its commits back into the working tree."""
    git(cfg, "reset", "-q", "--soft", cfg.base_commit)
    clean_junk(cfg)


def changed_files(cfg: Config) -> list[str]:
    _, tracked = git(cfg, "diff", "--name-only", cfg.base_commit)
    _, untracked = git(cfg, "ls-files", "--others", "--exclude-standard")
    return sorted({f for f in (tracked + "\n" + untracked).splitlines() if f.strip()})


def fingerprint(cfg: Config) -> str:
    git(cfg, "add", "-A")
    _, diff = git(cfg, "diff", "--cached", "--binary", cfg.base_commit)
    return hashlib.sha256(diff.encode()).hexdigest()


def snapshot(cfg: Config) -> str:
    git(cfg, "add", "-A")
    return git(cfg, "diff", "--cached", "--binary", cfg.base_commit)[1]


def restore(cfg: Config, snap: str) -> None:
    """Put the tree back exactly as it was (used when the reviewer touched the repository)."""
    git(cfg, "reset", "-q", "--hard", cfg.base_commit)
    git(cfg, "clean", "-fdq")
    if snap.strip():
        patch = cfg.scratch / "restore.diff"
        patch.write_text(snap)
        git(cfg, "apply", "--index", str(patch))


def patch_summary(cfg: Config) -> dict[str, Any]:
    git(cfg, "add", "-A")
    _, stat = git(cfg, "diff", "--cached", "--numstat", cfg.base_commit)
    files, add, rem = [], 0, 0
    for line in stat.splitlines():
        a, r, name = (line.split("\t") + ["", "", ""])[:3]
        files.append(name)
        add += int(a) if a.isdigit() else 0
        rem += int(r) if r.isdigit() else 0
    return {"files": files, "lines_added": add, "lines_removed": rem}


# ---------------------------------------------------------------- gates


def gate(status: str, detail: str = "", **extra: Any) -> dict[str, Any]:
    return {"status": status, "detail": detail, **extra}


def pytest_cmd(tests: list[str]) -> list[str]:
    return [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-x", *tests]


def gate_reproduce(cfg: Config) -> tuple[dict[str, Any], str]:
    """G1: a test the agent added fails without its source change and passes with it."""
    files = changed_files(cfg)
    source = [f for f in files if not is_test_file(f) and f.endswith(".py")]
    tests = [f for f in files if is_test_file(f) and f.endswith(".py") and (cfg.repo / f).is_file()]
    if not files:
        return gate("fail", "no change was made"), ""
    cannot = cfg.scratch / "cannot_reproduce.md"
    if cannot.is_file() and cannot.read_text().strip():
        return gate("na", "agent says the bug cannot be reproduced in a unit test", basis="reasoned"), ""
    if not source:
        return gate("fail", "no source file was changed (only tests or other files)"), ""
    if not tests:
        return gate("fail", "no test was added or changed, so the bug was never reproduced"), ""
    tmp = Path(tempfile.mkdtemp(prefix="g1-"))
    try:
        before_repo = tmp / "repo"
        shutil.copytree(cfg.repo, before_repo, symlinks=True)
        for f in source:  # put the original source back; keep the agent's tests
            target = before_repo / f
            rc, _ = run_group(["git", "cat-file", "-e", f"{cfg.base_commit}:{f}"], before_repo, 30)
            if rc == 0:
                run_group(["git", "checkout", cfg.base_commit, "--", f], before_repo, 30)
            elif target.exists():
                target.unlink()
        env = {**os.environ, "PYTHONPATH": str(before_repo)}
        rc_before, out_before = run_group(pytest_cmd(tests), before_repo, 300, env)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    rc_after, out_after = run_group(pytest_cmd(tests), cfg.repo, 300)
    detail = f"before the fix: exit {rc_before}; after the fix: exit {rc_after}"
    ok = rc_before == 1 and rc_after == 0
    if not ok:
        if rc_before != 1:
            detail += " (the new test must FAIL on the original code)"
        if rc_after != 0:
            detail += " (the new test must PASS on the fixed code)"
    return gate(
        "pass" if ok else "fail",
        detail,
        failed_before=rc_before == 1,
        passed_after=rc_after == 0,
        basis="proven",
        tests=tests,
    ), tail(out_after)


def kit_check(cfg: Config, script: str) -> tuple[int, str]:
    return run_group(["bash", str(cfg.kit / "checks" / script), str(cfg.repo)], cfg.repo, 600)


def gate_root_cause(cfg: Config) -> dict[str, Any]:
    p = cfg.scratch / "root_cause.md"
    text = p.read_text().strip() if p.is_file() else ""
    if len(text) >= 25 and re.search(r"[A-Za-z]{3,}\s+[A-Za-z]{3,}", text):
        return gate("pass", "root cause stated")
    return gate("fail", "scratch/root_cause.md is missing or empty")


SIBLINGS_RE = re.compile(r"^\s*other places checked\s*:\s*(\S.*)$", re.IGNORECASE | re.MULTILINE)


def gate_siblings(cfg: Config) -> dict[str, Any]:
    """G7: the agent says which other places use what it changed, and what it decided for each."""
    p = cfg.scratch / "root_cause.md"
    m = SIBLINGS_RE.search(p.read_text()) if p.is_file() else None
    if m and len(m.group(1).strip()) >= 12:
        return gate("pass", "other places named: " + m.group(1).strip()[:200])
    return gate(
        "fail", "root_cause.md has no 'Other places checked:' line naming the other users of what changed"
    )


def gate_review(cfg: Config) -> dict[str, Any]:
    p = cfg.scratch / "review.json"
    if not p.is_file():
        return gate("fail", "the reviewer did not write a verdict", approved=False, reasons=[])
    try:
        d = json.loads(p.read_text())
    except json.JSONDecodeError:
        return gate("fail", "the reviewer's verdict was not valid JSON", approved=False, reasons=[])
    reasons = [str(r) for r in d.get("reasons", [])] if isinstance(d.get("reasons"), list) else []
    approved = d.get("approved") is True
    return gate("pass" if approved else "fail", "; ".join(reasons)[:500], approved=approved, reasons=reasons)


def measure(cfg: Config) -> tuple[dict[str, dict[str, Any]], str]:
    """Run the mechanical gates (everything except the reviewer). Returns (gates, test output tail)."""
    normalise(cfg)
    gates: dict[str, dict[str, Any]] = {}
    gates["G1"], out_tail = gate_reproduce(cfg)
    rc, out = kit_check(cfg, "nearby_tests.sh")
    ran = bool(out.strip()) and not out.lstrip().startswith("no matching tests")
    gates["G2"] = gate("pass" if rc == 0 else "fail", tail(out, 12), ran=ran)
    out_tail = tail((out + "\n" + out_tail).strip())
    rc, out = kit_check(cfg, "source_only.sh")
    gates["G3"] = gate("pass" if rc == 0 else "fail", tail(out, 8))
    rc, out = kit_check(cfg, "lint.sh")
    gates["G4"] = gate("pass" if rc == 0 else "fail", tail(out, 8))  # advisory, never blocks
    gates["G6"] = gate_root_cause(cfg)
    gates["G7"] = gate_siblings(cfg)
    return gates, out_tail


def failed_gates(gates: dict[str, dict[str, Any]]) -> list[str]:
    return [g for g in BLOCKING if gates.get(g, {}).get("status") not in ("pass", "na")]


# ---------------------------------------------------------------- prompts


def read_lessons(cfg: Config) -> str:
    """The lessons the harness matched to this issue (a file it wrote before the run); "" when none match."""
    p = cfg.out / "relevant" / "RELEVANT.md"
    text = p.read_text(errors="replace") if p.is_file() else ""
    return "" if "No earlier lesson matches" in text else text.split("\n\n", 2)[-1]


def implement_prompt(problem: str, repo: str, lessons: str = "") -> str:
    extra = (
        "Earlier lessons matched to this issue (selected for you; carry out their checks while you work):\n\n"
        f"{lessons.strip()}\n\n"
        if lessons.strip()
        else ""
    )
    return (
        f"Resolve the following issue in the repository at {repo}.\n\n"
        "Work like a careful engineer, in this order:\n"
        "1. Read /kit/INDEX.md and follow it: load every page it marks ALWAYS and any other page the task\n"
        "   needs, and follow skill.reproduce.\n"
        "2. Investigate before you edit. Find the code path, then list every other place that produces or\n"
        "   uses the broken value (other callers, backends, modes, settings sources, Python-version\n"
        "   variants) and decide for each whether it needs the same change.\n"
        "3. Reproduce the bug first: add a test that FAILS on the current code, for the reason in the\n"
        "   issue. Test the real behaviour, not only that your new branch is reached.\n"
        "4. Fix the cause in the source code (not the symptom), in the shared place where the cause\n"
        "   lives. Keep the change small and keep existing behaviour (log text, ordering, defaults)\n"
        "   unchanged.\n"
        "5. Run your new test and the nearby existing tests (bash /kit/checks/nearby_tests.sh).\n"
        "   Read all of its output, not only the last lines, and act on the reminders it prints.\n"
        "   Run the kit's sibling check as INDEX.md describes.\n"
        "6. Before you finish, re-read the issue and your diff: what else uses what you changed,\n"
        "   and what did you not verify? Do not stop at the first plausible fix: a quick fix is a\n"
        "   warning sign.\n"
        "7. Write the root cause in 1 to 3 sentences to /out/scratch/root_cause.md, then add one line\n"
        "   that starts with 'Other places checked:' and names the other places that use what you\n"
        "   changed and what you decided for each (if there are none, say how you know).\n"
        "   If the bug truly cannot be reproduced in a unit test (it needs a real database, say), write\n"
        "   why to /out/scratch/cannot_reproduce.md instead of adding a test.\n\n"
        "Rules: do not git commit or change git history; do not edit anything under /kit; do not look up\n"
        "the project's upstream fix or pull requests on the internet; change only the project's\n"
        "source, tests and docs (the source-only check in the kit tells you).\n\n"
        f"{extra}"
        f"The issue:\n\n{problem}"
    )


def review_prompt(
    problem: str, diff: str, gates: dict[str, Any], test_tail: str, root_cause: str, repo: str
) -> str:
    mech = "\n".join(f"- {g}: {gates[g]['status']}: {gates[g]['detail']}" for g in ("G1", "G2", "G3"))
    return (
        "REVIEW TASK. You are a code reviewer who has not seen this work before. Decide whether this change\n"
        f"correctly fixes the issue. Do NOT modify any file under {repo} or /kit.\n\n"
        "Check: does it fix the cause, not just the symptom? Could it break other behaviour? Does the added\n"
        "test really reproduce the issue? Is the change small and in the right place?\n"
        "Also check: did the author look at the other places that use the changed code (callers, backends,\n"
        "modes, Python versions), and does the test show the real behaviour and not only a mock of the new\n"
        "branch? If you find any gap the author did not close, set approved to false and name the gap in\n"
        "the reasons. Approve only when you have no open gap to list.\n\n"
        'Write your decision as JSON to /out/scratch/review.json, exactly: {"approved": true or false,\n'
        '"reasons": ["short reason", ...]}. Give at least one reason either way.\n\n'
        f"## Issue\n{problem}\n\n## Root cause the author wrote\n{root_cause or '(none)'}\n\n"
        f"## Automatic checks\n{mech}\n\n## Test output (tail)\n{test_tail}\n\n"
        f"## The change (diff)\n{diff[:40000]}"
    )


def repair_prompt(problem: str, failed: list[str], gates: dict[str, Any], test_tail: str) -> str:
    lines = [f"- {g}: {gates[g]['detail']}" for g in failed if g in gates]
    return (
        "REPAIR TASK. Your earlier attempt at the issue below did not pass the factory's checks. Fix the\n"
        "problems, keep the change small, and do not git commit. Update /out/scratch/root_cause.md if your\n"
        "understanding changed. Fix each problem where its cause lives, and check the other callers and\n"
        "sibling paths of what you change before you stop.\n\n"
        "What failed:\n" + "\n".join(lines) + "\n\n"
        "(G1 = a new test must fail on the original code and pass on the fix; G2 = nearby tests pass;\n"
        "G3 = only source, tests and docs changed; G5 = reviewer approval, see the reasons;\n"
        "G6 = root cause written; G7 = root_cause.md has an 'Other places checked:' line naming the\n"
        "other users of what you changed.)\n\n"
        f"## Test output (tail)\n{test_tail}\n\n## The issue\n{problem}"
    )


# ---------------------------------------------------------------- the loop


class Driver:
    def __init__(self, cfg: Config, problem: str) -> None:
        self.cfg, self.problem = cfg, problem
        self.start = time.time()
        self.deadline = self.start + cfg.total_secs
        self.calls: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        cfg.scratch.mkdir(parents=True, exist_ok=True)

    # budgets
    def credits_spent(self) -> float:
        return sum(c["credits"] for c in self.calls)

    def remaining_secs(self) -> float:
        return self.deadline - time.time() - SAFETY_SECS

    def event(self, phase: str, **kw: Any) -> None:
        self.events.append({"t": round(time.time() - self.start, 1), "phase": phase, **kw})

    def call(self, label: str, prompt: str, phase_secs: float, cap: float) -> dict[str, Any]:
        """One Copilot call under a time budget and a credit cap. Skipped (and recorded) if neither fits."""
        cfg = self.cfg
        secs = min(phase_secs, self.remaining_secs())
        cap_now = int(min(cap, cfg.credits_total - self.credits_spent()))
        if secs < MIN_PHASE_SECS:
            self.event(label, skipped="time")
            return {"label": label, "skipped": "time"}
        if cap_now < MIN_CALL_CREDITS:
            self.event(label, skipped="budget")
            return {"label": label, "skipped": "budget"}
        (cfg.scratch / f"{label}.prompt.txt").write_text(prompt)
        usage = cfg.scratch / f"usage-{label}.json"
        usage.unlink(missing_ok=True)
        cmd = [
            cfg.copilot, "-p", prompt, "--model", cfg.model, "--allow-all-tools", "--no-ask-user",
            "--add-dir", str(cfg.out), "--add-dir", "/kit",
            "--no-auto-update", "--disable-builtin-mcps", "--log-dir", str(cfg.out / "copilot-logs"),
            "--log-level", "debug", "--usage-output-file", str(usage), "--max-ai-credits", str(cap_now),
        ]  # fmt: skip
        env = {**os.environ, "COPILOT_OTEL_FILE_EXPORTER_PATH": str(cfg.scratch / f"otel-{label}.jsonl")}
        t0 = time.time()
        rc, out = run_group(cmd, cfg.repo, secs, env)
        (cfg.scratch / f"{label}.transcript.txt").write_text(out)
        credits = cap_now  # if the CLI left no usage file (killed), assume the whole cap was used
        if usage.is_file():
            with contextlib.suppress(ValueError, OSError):
                credits = float(json.loads(usage.read_text()).get("totalNanoAiu", 0)) / 1e9
        rec = {
            "label": label,
            "rc": rc,
            "secs": round(time.time() - t0, 1),
            "credits": credits,
            "cap": cap_now,
        }
        self.calls.append(rec)
        self.event(label, rc=rc, secs=rec["secs"], credits=round(credits, 2))
        return rec

    def review(self, gates: dict[str, Any], test_tail: str, label: str) -> dict[str, Any]:
        cfg = self.cfg
        (cfg.scratch / "review.json").unlink(missing_ok=True)
        snap = snapshot(cfg)
        before = fingerprint(cfg)
        rc_text = (
            (cfg.scratch / "root_cause.md").read_text() if (cfg.scratch / "root_cause.md").is_file() else ""
        )
        prompt = review_prompt(self.problem, snap, gates, test_tail, rc_text.strip(), str(cfg.repo))
        res = self.call(label, prompt, cfg.review_secs, cfg.credits_review)
        if fingerprint(cfg) != before:  # the reviewer must not change the code under review
            restore(cfg, snap)
            self.event(label, restored="reviewer touched the repository; change put back")
        if res.get("skipped"):
            return gate(
                "fail",
                f"review skipped ({res['skipped']})",
                approved=False,
                reasons=[],
                skipped=res["skipped"],
            )
        return gate_review(cfg)

    def run(self) -> dict[str, Any]:
        cfg = self.cfg
        history: list[dict[str, Any]] = []
        repair_left = cfg.repair_secs
        gates: dict[str, dict[str, Any]] = {}
        test_tail = ""
        timeout_phase = None

        prompt = implement_prompt(self.problem, str(cfg.repo), read_lessons(cfg))
        impl = self.call("implement", prompt, cfg.implement_secs, cfg.credits_implement)
        if impl.get("skipped"):
            timeout_phase = f"{impl['skipped']} in implement"
        elif impl.get("rc") == 124:
            timeout_phase = "timeout in implement"

        rounds = 0
        while True:
            gates, test_tail = measure(cfg)
            gates["G5"] = self.review(gates, test_tail, f"review-{rounds}")
            failed = failed_gates(gates)
            history.append(
                {"round": rounds, "failed": failed, "gates": {k: v["status"] for k, v in gates.items()}}
            )
            self.event("gates", round=rounds, failed=failed)
            if not failed or rounds >= cfg.max_repairs:
                break
            if (
                self.remaining_secs() < MIN_PHASE_SECS
                or self.credits_spent() > cfg.credits_total - MIN_CALL_CREDITS
            ):
                break
            rounds += 1
            t0 = time.time()
            res = self.call(f"repair-{rounds}", repair_prompt(self.problem, failed, gates, test_tail),
                            min(repair_left, cfg.repair_secs), cfg.credits_repair)  # fmt: skip
            repair_left -= time.time() - t0
            if res.get("skipped"):
                timeout_phase = f"{res['skipped']} in repair"
                break

        return self.finish(gates, test_tail, history, rounds, timeout_phase)

    # ---------------------------------------------------------------- results

    def finish(self, gates, test_tail, history, rounds, timeout_phase) -> dict[str, Any]:  # noqa: ANN001
        cfg = self.cfg
        failed = failed_gates(gates)
        proven = gates["G1"]["status"] == "pass"
        ready = not failed
        if ready:
            reason = "all checks passed" + (
                "" if proven else " (bug not reproducible in a unit test: reasoned)"
            )
        else:
            why = "; ".join(f"{g}: {gates[g]['detail'] or gates[g]['status']}" for g in failed)
            reason = f"{timeout_phase}: " + why if timeout_phase else why
        review = gates.get("G5", {})
        rc_file = cfg.scratch / "root_cause.md"
        summary = patch_summary(cfg)
        git(cfg, "add", "-A")
        _, raw = git(cfg, "diff", "--cached", cfg.base_commit, "--text")
        (cfg.out / "patch_raw.diff").write_text(raw)
        first_failed = history[0]["failed"][0] if history and history[0]["failed"] else None
        minutes = round((time.time() - self.start) / 60, 2)
        scorers = {
            "repro_failed_before": gates["G1"].get("failed_before"),
            "repro_passed_after": gates["G1"].get("passed_after"),
            "nearby_tests_run": gates["G2"].get("ran"),
            "nearby_tests_pass": gates["G2"]["status"] == "pass",
            "source_only": gates["G3"]["status"] == "pass",
            "lint_clean": gates["G4"]["status"] == "pass",
            "reviewer_objected": any("G5" in h["failed"] for h in history),
            "repair_rounds": rounds,
            "first_failed_gate": first_failed,
            "credits_spent": round(self.credits_spent(), 2),
        }
        evidence = {
            "run_id": cfg.run_id, "task_id": cfg.task_id, "cluster_id": cfg.cluster_id,
            "kit_version": cfg.kit_version, "problem_statement": self.problem,
            "verdict": {"ready": ready, "reason": reason, "ready_basis": "proven" if proven else "reasoned"},
            "gates": {k: {"status": v["status"], "detail": v["detail"]} for k, v in gates.items()},
            "first_failed_gate": first_failed, "repair_rounds": rounds, "history": history,
            "review": {"approved": bool(review.get("approved")), "reasons": review.get("reasons", [])},
            "root_cause": rc_file.read_text().strip() if rc_file.is_file() else "",
            "test_output_tail": test_tail, "patch_summary": summary,
            "kit_items_loaded": self.kit_items_loaded(), "scorers": scorers,
            "cost": {"minutes": minutes, "credits": round(self.credits_spent(), 2), "calls": len(self.calls)},
            "resolved": None,  # filled by the harness after grading: the only value from the answer key
        }  # fmt: skip
        (cfg.out / "evidence.json").write_text(json.dumps(evidence, indent=2))
        (cfg.out / "verdict.json").write_text(json.dumps(evidence["verdict"], indent=2))
        (cfg.out / "driver_events.json").write_text(json.dumps(self.events, indent=2))
        self.merge_outputs()
        return evidence

    def kit_items_loaded(self) -> list[str]:
        """Kit files named in the agent's transcripts, minus the ones our own prompts mention."""
        prompted: set[str] = set()
        seen: set[str] = set()
        for p in self.cfg.scratch.glob("*.prompt.txt"):
            prompted |= set(KIT_PATH_RE.findall(p.read_text()))
        for p in self.cfg.scratch.glob("*.transcript.txt"):
            seen |= set(KIT_PATH_RE.findall(p.read_text()))
        return sorted(f for f in seen - prompted if (self.cfg.kit / f).is_file())

    def merge_outputs(self) -> None:
        """One transcript, one otel file and one usage.json: the harness reads it like a baseline run."""
        cfg = self.cfg
        transcript, usages = [], []
        for c in self.calls:
            t = cfg.scratch / f"{c['label']}.transcript.txt"
            if t.is_file():
                transcript.append(f"===== {c['label']} =====\n{t.read_text()}")
            u = cfg.scratch / f"usage-{c['label']}.json"
            if u.is_file():
                with contextlib.suppress(ValueError):
                    usages.append(json.loads(u.read_text()))
        (cfg.out / "transcript.txt").write_text("\n".join(transcript))
        with (cfg.out / "otel.jsonl").open("w") as w:
            for o in sorted(cfg.scratch.glob("otel-*.jsonl")):
                w.write(o.read_text())
        if usages:
            (cfg.out / "usage.json").write_text(json.dumps(merge_usage(usages)))


def merge_usage(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Sum the numbers of several usage.json files (credits, tokens, per-model metrics, code changes)."""

    def add(a: Any, b: Any) -> Any:
        if isinstance(a, dict) and isinstance(b, dict):
            return {
                k: add(a.get(k), b.get(k)) if k in a and k in b else a.get(k, b.get(k)) for k in {**a, **b}
            }
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
            return a + b
        return a

    merged = items[0]
    for nxt in items[1:]:
        merged = add(merged, nxt)
    return merged  # type: ignore[no-any-return]


def main() -> int:
    cfg = Config.from_env()
    problem_file = cfg.out / "problem_statement.txt"
    problem = problem_file.read_text() if problem_file.is_file() else ""
    if not problem.strip():
        print("driver: /out/problem_statement.txt is missing", file=sys.stderr)
        return 2
    evidence = Driver(cfg, problem).run()
    print(json.dumps(evidence["verdict"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
