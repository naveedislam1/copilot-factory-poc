from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator


class Arm(StrEnum):
    COPILOT = "copilot"
    CLAUDE_CODE = "claude_code"


class Configuration(StrEnum):
    """What the agent runs inside. Baseline: issue text only. Factory: kit v0. Learning: kit grows."""

    BASELINE = "baseline"
    FACTORY = "factory"
    LEARNING_FACTORY = "learning_factory"


class Stage(StrEnum):
    VALIDATION = "validation"
    MAIN = "main"
    ISOLATED = "isolated"
    CONTROL = "control"
    REMOVAL_CHECK = "removal_check"
    LEARNING_DEV = "learning_dev"  # improver reruns while writing a lesson; never counted in a metric
    CLUSTERED = "clustered"  # the separate clustered run: own kit and lessons, not in the main metrics


class Preflight(StrEnum):
    OK = "ok"
    FLAKY = "flaky"
    EXCLUDED = "excluded"


class Task(BaseModel):
    """Agent-visible fields only. Nothing from the answer key ever goes in here.

    Not included on purpose: test_cmds (they come from the answer key's side of the dataset).
    preflight, underspecified and image_digest are filled in at read time from preflight.json, images.json
    and the human review; the task files stay unchanged.
    """

    instance_id: str
    repo: str
    created_at: str
    base_commit: str
    problem_statement: str
    docker_image: str
    image_digest: str | None = None
    preflight: Preflight | None = None
    underspecified: bool = False


class Cluster(BaseModel):
    cluster_id: str
    name: str
    description: str
    order: int = Field(ge=1)
    task_ids: list[str]


class LessonKind(StrEnum):
    COMPANION = "companion"
    KNOWLEDGE = "knowledge"
    CHECK = "check"


class LessonStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    NO_CHANGE = "no_change"  # the improver looked and decided the kit needs no change
    NEEDS_INVESTIGATION = "needs_investigation"  # the evidence is not enough to change the kit
    REVERTED = "reverted"  # applied once, taken out again; the kit before it is kept


class Lesson(BaseModel):
    """One proposed change to the kit. Only companion/, knowledge/ and checks/ may be touched."""

    lesson_id: str
    cluster_id: str | None = None  # set by the clustered learning run (old lesson files have none)
    source_task_ids: list[str]
    source_run_ids: list[str]
    kind: LessonKind
    files: list[str]
    pr_url: str | None = None
    status: LessonStatus = LessonStatus.PROPOSED
    commit_sha: str | None = None
    kit_version_after: str | None = None
    title: str = ""
    summary: str = ""
    branch: str | None = None
    diff: str = ""
    credits: float = 0.0  # what the improver call cost; counted in the experiment budget
    rejected_reason: str | None = None
    created_at: str | None = None
    trigger_task_id: str | None = None  # the failed task that started this lesson (learning orchestrator)
    practice: bool = False  # made from practice runs: never part of the experiment
    auto_approved: bool = False  # approved by the learning run itself, not by a person
    # "task": written after one task failed. "group": written after a whole group was tested (clustered run).
    level: Literal["task", "group"] = "task"
    # The candidate record, in four parts, plus where the idea came from.
    observed: str = ""
    hypothesis: str = ""
    exact_change: str = ""
    expected_behavior: str = ""
    applicability: str = ""  # where it applies; kept with the lesson
    # The structured part: when to use the lesson and exactly what to check, so it can be carried out.
    generality: str = ""  # "general" (any repository) or "repo" (only this repository)
    trigger: str = ""  # when the lesson applies, in the words of an issue
    required_checks: list[str] = Field(default_factory=list)  # the concrete things to inspect, in order
    regression_tests: str = ""  # which tests to add or run for it
    revises: str | None = None  # the rejected lesson this one is a second attempt at
    # Replay validation: the source task is run again on the kit with this lesson, before it is applied.
    validation: str = ""  # "" (not done), "fixed", "no_effect", "regression" or "skipped"
    validation_run_id: str | None = None
    validation_note: str = ""
    outcome_reason: str = ""  # why there was no change, or what more is needed
    reference_used: bool = False  # the reference diff and PR discussion were given to the improver
    source_note: str = ""  # provenance, kept here and never written into the kit
    previous_kit_version: str | None = None  # the kit this change was applied on: the one to go back to
    previous_commit_sha: str | None = None
    reverted_reason: str | None = None
    revert_commit_sha: str | None = None
    revert_after_task_id: str | None = None  # the last task tested before the revert (orders kit changes)

    @model_validator(mode="after")
    def _only_lesson_folders(self) -> "Lesson":
        for f in self.files:
            if f.split("/", 1)[0] not in ("companion", "knowledge", "checks"):
                raise ValueError(f"a lesson may only touch companion/, knowledge/ or checks/, not {f}")
        return self


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    GRADING = "grading"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"  # stopped from the UI; never counted


class RunRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    task_id: str
    arm: Arm = Arm.COPILOT
    configuration: Configuration = Configuration.BASELINE
    stage: Stage = Stage.VALIDATION
    repetition: int = Field(default=1, ge=1, validation_alias=AliasChoices("repetition", "run_number"))
    kit_version: str | None = None
    removed_lesson_id: str | None = None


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
    """One run. Field names follow the design doc (Part 3.2); `arm` is which agent CLI was used."""

    model_config = ConfigDict(populate_by_name=True)

    run_id: str
    task_id: str
    arm: Arm
    model: str
    stage: Stage = Stage.VALIDATION
    configuration: Configuration = Configuration.BASELINE
    repetition: int = Field(default=1, ge=1, validation_alias=AliasChoices("repetition", "run_number"))
    kit_version: str | None = None  # commit sha of the kit mounted for this run; None for the baseline
    removed_lesson_id: str | None = None
    protocol_version: str = "1.7"
    cli_version: str | None = None
    status: RunStatus = RunStatus.QUEUED
    started_at: datetime | None = None
    ended_at: datetime | None = None
    minutes: float | None = None
    tokens: int | None = None  # input_total + output, from usage
    agent_steps: int | None = None  # tool calls, from usage
    files_read_before_first_edit: int | None = None  # filled by the transcript parser (probe D)
    kit_items_loaded: list[str] = Field(default_factory=list)
    lessons_offered: list[str] = Field(default_factory=list)  # lessons the matcher put in front of the agent
    ready: bool | None = None  # the factory's verdict; the baseline has none
    ready_reason: str | None = None
    scorers: dict[str, bool | int | float | str | None] = Field(default_factory=dict)
    timed_out: bool = False
    patch_path: str | None = None
    transcript_path: str | None = None
    eval_log_path: str | None = None
    usage: Usage | None = None
    resolved: bool | None = None
    bug_tests: str = "unknown"  # passed | failed | unknown: the issue's own tests (FAIL_TO_PASS), counts only
    regression_tests: str = "unknown"  # passed | failed | unknown: tests that worked before (PASS_TO_PASS)
    outcome: str | None = None  # passed | regression | failed | no_patch | timeout | infra_error
    excluded: bool = False
    exclusion_reason: str | None = None
    host_slept_seconds: float = 0.0  # wall-clock time lost to host sleep during the run
    network_audit: list[str] = Field(default_factory=list)  # repo URLs the agent touched
    image_digest: str | None = None
    failed_stage: str | None = None  # agent | usage | grading: where the failure happened
    # The manager's task status: passed_after_correction | passed_without_correction | failed_regression |
    # other_failure | setup_error. status_detail, for other_failure: failed_evaluation | timeout | no_patch
    task_status: str | None = None
    status_detail: str | None = None
    stop_reason: str | None = None  # why it ended: patch ready, progress stalled, work limit reached
    evaluation_flags: list[str] = Field(default_factory=list)  # for example: regression tests unknown
    error: str | None = None

    def exclude(self, reason: str) -> None:
        """Mark the run excluded from every metric (assignment is not validated, so set both fields)."""
        self.exclusion_reason = reason
        self.excluded = True

    @model_validator(mode="after")
    def _sync_excluded(self) -> "RunRecord":
        # An exclusion reason always means excluded; metrics count only excluded == False.
        if self.exclusion_reason:
            self.excluded = True
        return self


class PreflightResult(BaseModel):
    task_id: str
    kind: Literal["gold", "noop", "gold_repeat"]
    resolved: bool | None
    expected: bool
    ok: bool
    log_path: str
