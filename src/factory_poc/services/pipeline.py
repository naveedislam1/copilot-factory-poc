"""Background execution: POC_WORKERS runs at once (1 on the emulated-x86 Mac, 2 on the 8 vCPU VPS)."""

import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from factory_poc.config import Settings, get_settings
from factory_poc.schemas.models import Arm, Configuration, RunRecord, RunRequest, RunStatus
from factory_poc.services import (
    agent_runner,
    audit,
    budget,
    dataset,
    factory_run,
    grader,
    handoff,
    kitstore,
    outcome,
    probes,
    run_store,
    snapshots,
    usage,
)

_executor = ThreadPoolExecutor(max_workers=get_settings().workers, thread_name_prefix="poc-run")
futures: dict[str, Future[None]] = {}  # run_id -> future, so a queued run can be cancelled


def create_run(settings: Settings, req: RunRequest, learning: bool = False) -> RunRecord:
    dataset.get_task(settings, req.task_id)  # raises KeyError if unknown
    if req.configuration is Configuration.LEARNING_FACTORY and not learning:
        # Only the learning orchestrator may start these: it is what keeps the order and the approvals.
        raise ValueError("configuration learning_factory is started only by the learning orchestrator")
    if req.arm is not Arm.COPILOT and req.configuration is not Configuration.BASELINE:
        raise ValueError("the factory driver only supports the copilot arm")
    budget.check_can_queue(settings)
    model = settings.copilot_model if req.arm is Arm.COPILOT else settings.claude_model
    kit = (
        "nokit"
        if req.configuration is Configuration.BASELINE
        else kitstore.version_label(settings, req.kit_version)
    )
    record = RunRecord(
        run_id=run_store.new_run_id(
            req.task_id, req.repetition, req.configuration.value, req.stage.value, kit
        ),
        task_id=req.task_id,
        arm=req.arm,
        model=model,
        stage=req.stage,
        configuration=req.configuration,
        repetition=req.repetition,
        kit_version=req.kit_version,
        removed_lesson_id=req.removed_lesson_id,
        cli_version=settings.copilot_cli_version if req.arm is Arm.COPILOT else None,
    )
    run_store.save(settings, record)
    futures[record.run_id] = _executor.submit(_execute, settings, record.run_id)
    return record


def next_repetition(settings: Settings, task_id: str) -> int:
    """The next free repetition number for a task, across every run ever made."""
    return max([r.repetition for r in run_store.list_runs(settings) if r.task_id == task_id] + [0]) + 1


def record_reading(record: RunRecord, run_dir: Path) -> None:
    """Probe D signal: how many distinct files the agent opened before its first edit, from the transcript."""
    p = run_dir / "transcript.txt"
    if p.is_file():
        record.files_read_before_first_edit = probes.files_read_before_first_edit(
            p.read_text(errors="replace")
        )


def _execute(settings: Settings, run_id: str) -> None:
    record = run_store.load(settings, run_id)
    d = run_store.run_dir(settings, run_id)
    stage = "agent"
    try:
        stage = "budget"
        budget.check_can_start(settings)
        stage = "agent"
        if (d / "stop.requested").exists():  # stopped in the instant between queue and start
            raise RuntimeError("stopped by user before it started")
        task = dataset.get_task(settings, record.task_id)
        record = agent_runner.run_agent(settings, task, record)
        record_reading(record, d)
        if record.configuration is not Configuration.BASELINE:
            factory_run.apply_evidence(record, d)
            snapshots.write(d)
            if record.files_read_before_first_edit is not None:
                record.scorers["files_read_before_first_edit"] = record.files_read_before_first_edit
        stage = "audit"
        record.network_audit = audit.audit_run(d, task.repo)
        if record.network_audit:
            record.exclude("fetched upstream repo URL: " + ", ".join(record.network_audit[:3]))
        elif record.host_slept_seconds:
            record.exclude(f"host slept {record.host_slept_seconds:.0f}s during the run")
        stage = "usage"
        record.usage = usage.parse_usage(d, settings.usd_per_credit)
        if record.usage:
            record.tokens = record.usage.input_total + record.usage.output
            record.agent_steps = record.usage.tool_calls
        credits = record.usage.ai_credits if record.usage else None
        agent_runner.check_agent_started(d, credits, record.timed_out)
        stage = "grading"
        record.status = RunStatus.GRADING
        run_store.save(settings, record)
        raw = agent_runner.read_raw_patch(settings, run_id)
        record.resolved, record.eval_log_path = grader.grade_agent_patch(settings, record.task_id, d, raw)
        record.patch_path = str(d / "patch.diff")
        record.bug_tests, record.regression_tests = outcome.test_status(d / "eval", record.task_id)
        patch_empty = not (d / "patch.diff").read_text().strip()
        if record.configuration is not Configuration.BASELINE:
            snapshots.write(d)  # again: the final patch exists only now, written by the grader
        record.outcome = outcome.categorize(record.model_copy(update={"status": RunStatus.DONE}), patch_empty)
        if record.configuration is not Configuration.BASELINE:
            factory_run.record_grade(record, d)
        record.status = RunStatus.DONE
        handoff.write(settings, record, d)
    except Exception as exc:  # noqa: BLE001 - record the exact failure on the run, never crash the worker
        record.status = RunStatus.CANCELLED if (d / "stop.requested").exists() else RunStatus.FAILED
        record.outcome = outcome.categorize(record, False)
        record.failed_stage = stage
        record.error = f"[{stage}] {type(exc).__name__}: {exc}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "error.txt").write_text(record.error + "\n\n" + traceback.format_exc())
        handoff.write(settings, record, d)  # a setup error gets its status and record too
    run_store.save(settings, record)
