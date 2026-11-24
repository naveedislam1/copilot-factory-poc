from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Arm(StrEnum):
    COPILOT = "copilot"
    CLAUDE_CODE = "claude_code"


class Task(BaseModel):
    """Agent-visible fields only. Nothing from the answer key ever goes in here."""

    instance_id: str
    repo: str
    created_at: str
    base_commit: str
    problem_statement: str
    docker_image: str


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    GRADING = "grading"
    DONE = "done"
    FAILED = "failed"


class RunRequest(BaseModel):
    task_id: str
    arm: Arm = Arm.COPILOT
    run_number: int = Field(default=1, ge=1)


class Usage(BaseModel):
    """What one agent run cost. Tokens: input_total includes cache reads and writes."""

    ai_credits: float
    usd_estimate: float
    input_total: int
    cache_read: int
    cache_write: int
    output: int
    reasoning: int
    model_calls: int
    tool_calls: int
    lines_added: int = 0
    lines_removed: int = 0


class RunRecord(BaseModel):
    run_id: str
    task_id: str
    arm: Arm
    model: str
    run_number: int
    protocol_version: str = "0.2"
    status: RunStatus = RunStatus.QUEUED
    started_at: datetime | None = None
    ended_at: datetime | None = None
    minutes: float | None = None
    timed_out: bool = False
    patch_path: str | None = None
    transcript_path: str | None = None
    eval_log_path: str | None = None
    usage: Usage | None = None
    resolved: bool | None = None
    exclusion_reason: str | None = None
    host_slept_seconds: float = 0.0  # wall-clock time lost to host sleep during the run
    network_audit: list[str] = Field(default_factory=list)  # repo URLs the agent touched
    image_digest: str | None = None
    failed_stage: str | None = None  # agent | usage | grading: where the failure happened
    error: str | None = None


class PreflightResult(BaseModel):
    task_id: str
    kind: Literal["gold", "noop", "gold_repeat"]
    resolved: bool | None
    expected: bool
    ok: bool
    log_path: str
