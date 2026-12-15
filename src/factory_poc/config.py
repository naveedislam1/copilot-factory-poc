from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """All tunables. Secrets (tokens) are NOT here: they are read from the process env at run time."""

    model_config = SettingsConfigDict(env_prefix="POC_", env_file=".env", extra="ignore")

    root: Path = PROJECT_ROOT
    dataset_name: str = "SWE-bench-Live/SWE-bench-Live"
    dataset_split: str = "full"
    dataset_revision: str = "babb27e45e072219195db7a744bbf0d3c1a36e56"
    repos: list[str] = ["patroni/patroni", "reata/sqllineage"]
    focus_repo: str = "patroni/patroni"  # the repo the experiment runs, oldest task first

    copilot_model: str = "claude-sonnet-5.5"
    copilot_cli_version: str = "1.0.114"
    claude_model: str = "sonnet"
    agent_timeout_min: int = 30
    max_ai_credits_per_run: int = 400  # soft cap (CLI minimum is 30); about $4 at ~$0.01 per credit
    # Inferred from plan prices ($19 / 1,900 credits); GitHub does not state a per-credit rate. Confirm it.
    usd_per_credit: float = 0.01
    # Total spending cap for the whole experiment (AI credits, all stages). 0 = no cap. About $15 at the
    # inferred rate. A queued or running run without usage yet is reserved at the estimate below.
    budget_credits_total: int = 1500
    budget_estimate_per_run: int = 30
    # After a lesson is approved or rejected in the UI, carry on with the learning run by itself.
    learn_auto_continue: bool = True
    # On by default: a lesson that passes the checks is applied by the learning run itself, marked automatic.
    # The kit before it is kept and the change can be reversed from the Lessons page.
    learn_auto_approve: bool = True
    learn_use_reference: bool = True
    # Which learning track this process works on: "main" (all tasks, oldest to latest) or "clusters" (the
    # separate clustered run, with its own kit copy and its own lessons). Set only by `poc learn-clusters`.
    track: str = "main"
    kit_override: Path | None = None  # set only for a removal check: a clone of the kit without one lesson
    lessons_override: Path | None = (
        None  # a run on another kit: the lessons offered come from here, not the live store
    )
    docker_platform: str = "linux/amd64"
    # Parallel runs, and the per-run container limits from the protocol (4 CPUs, 16 GB). Empty = no limit.
    workers: int = 1
    # Web UI login (HTTP basic). Both must be set to turn it on; empty = open (local use only).
    ui_user: str = ""
    ui_password: str = ""
    # Factory (inner loop) budgets. Time is shared inside agent_timeout_min; credits are capped per call
    # and per run (the CLI refuses a per-call cap below 30).
    factory_min_implement: float = 18
    factory_min_review: float = 4
    factory_min_repair: float = 7
    factory_credits_implement: int = 100
    factory_credits_review: int = 40
    factory_credits_tests: int = 40
    factory_min_tests: float = 4
    factory_credits_repair: int = 40
    factory_credits_total: int = 250
    factory_max_repairs: int = 2
    learn_only: list[str] = []  # practice learning on these tasks only (oldest first); empty = all tasks
    factory_independent_tests: bool = True  # G9: tests written from the issue alone, advisory (protocol 1.4)
    run_cpus: str = ""
    run_memory: str = ""
    repo_path: str = "/testbed"  # where the task's code sits inside the container (set by the harness)
    prompt_wrapper: str = (
        "Resolve the following issue in the repository at {repo_path}. "
        "Make your changes to the source code.\n\n{problem_statement}"
    )

    @property
    def pinned_model(self) -> str:
        """The model pinned in experiment/protocol.yaml. Measured runs use this, never a local override."""
        import yaml

        proto = yaml.safe_load((self.root / "experiment" / "protocol.yaml").read_text())
        return str(proto["model"]["copilot"])

    @property
    def held_out_tasks(self) -> list[str]:
        """Tasks kept apart until the end: never run by the learning run, never shown to the improver."""
        import yaml

        path = self.root / "experiment" / "protocol.yaml"
        proto = yaml.safe_load(path.read_text()) if path.is_file() else {}
        return [str(t) for t in ((proto or {}).get("held_out_tasks") or [])]

    @property
    def validate_lessons(self) -> bool:
        """Replay a lesson's source task on the candidate kit before it is applied (protocol.yaml)."""
        import yaml

        path = self.root / "experiment" / "protocol.yaml"
        proto = yaml.safe_load(path.read_text()) if path.is_file() else {}
        return bool(((proto or {}).get("learning") or {}).get("validate_lessons", False))

    @property
    def tasks_dir(self) -> Path:
        return self.root / "tasks"

    @property
    def answer_key_dir(self) -> Path:
        return self.root / "answer-key"

    @property
    def runs_dir(self) -> Path:
        return self.root / "runs"

    @property
    def reference_dir(self) -> Path:
        """Reference diffs and PR discussions of scored tasks. No run mounts this folder."""
        return self.root / "reference"

    @property
    def jobs_dir(self) -> Path:
        return self.root / "jobs"

    @property
    def kit_dir(self) -> Path:
        """The kit mounted into runs: the live kit, or a clone with one lesson taken out (removal check)."""
        return self.kit_override or self.root / ("kit" if self.track == "main" else "kit-clusters")

    @property
    def lessons_dir(self) -> Path:
        """Lesson files of this track. The clustered run keeps its own, so the two never mix."""
        if self.lessons_override is not None:
            return self.lessons_override
        return self.root / "experiment" / ("lessons" if self.track == "main" else "lessons-clusters")

    def for_track(self, track: str) -> "Settings":
        return self.model_copy(update={"track": track})

    @property
    def driver_dir(self) -> Path:
        return Path(__file__).resolve().parent / "driver"

    @property
    def harness_dir(self) -> Path:
        return self.root / "vendor" / "SWE-bench-Live"


@lru_cache
def get_settings() -> Settings:
    return Settings()
