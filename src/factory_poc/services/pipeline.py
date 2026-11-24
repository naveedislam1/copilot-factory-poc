"""Background execution: POC_WORKERS runs at once (1 on the emulated-x86 Mac, 2 on the 8 vCPU VPS)."""

import traceback
from concurrent.futures import ThreadPoolExecutor

from factory_poc.config import Settings, get_settings
from factory_poc.schemas.models import Arm, RunRecord, RunRequest, RunStatus
from factory_poc.services import agent_runner, audit, dataset, grader, run_store, usage

_executor = ThreadPoolExecutor(max_workers=get_settings().workers, thread_name_prefix="poc-run")


def create_run(settings: Settings, req: RunRequest) -> RunRecord:
    dataset.get_task(settings, req.task_id)  # raises KeyError if unknown
    model = settings.copilot_model if req.arm is Arm.COPILOT else settings.claude_model
    record = RunRecord(
        run_id=run_store.new_run_id(req.task_id, req.arm.value, req.run_number),
        task_id=req.task_id,
        arm=req.arm,
        model=model,
        run_number=req.run_number,
    )
    run_store.save(settings, record)
    _executor.submit(_execute, settings, record.run_id)
    return record


def _execute(settings: Settings, run_id: str) -> None:
    record = run_store.load(settings, run_id)
    d = run_store.run_dir(settings, run_id)
    stage = "agent"
    try:
        task = dataset.get_task(settings, record.task_id)
        record = agent_runner.run_agent(settings, task, record)
        stage = "audit"
        record.network_audit = audit.audit_run(d, task.repo)
        if record.network_audit:
            record.exclusion_reason = "fetched upstream repo URL: " + ", ".join(record.network_audit[:3])
        elif record.host_slept_seconds:
            record.exclusion_reason = f"host slept {record.host_slept_seconds:.0f}s during the run"
        stage = "usage"
        record.usage = usage.parse_usage(d, settings.usd_per_credit)
        credits = record.usage.ai_credits if record.usage else None
        agent_runner.check_agent_started(d, credits, record.timed_out)
        stage = "grading"
        record.status = RunStatus.GRADING
        run_store.save(settings, record)
        raw = agent_runner.read_raw_patch(settings, run_id)
        record.resolved, record.eval_log_path = grader.grade_agent_patch(settings, record.task_id, d, raw)
        record.patch_path = str(d / "patch.diff")
        record.status = RunStatus.DONE
    except Exception as exc:  # noqa: BLE001 - record the exact failure on the run, never crash the worker
        record.status = RunStatus.FAILED
        record.failed_stage = stage
        record.error = f"[{stage}] {type(exc).__name__}: {exc}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "error.txt").write_text(record.error + "\n\n" + traceback.format_exc())
    run_store.save(settings, record)
