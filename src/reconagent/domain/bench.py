"""The official benchmark file (bench-results.schema.json, data-model.md section 10)."""

from datetime import datetime
from typing import Literal

from pydantic import Field

from reconagent.domain.base import Amount, Frozen
from reconagent.domain.runs import ExpectedCause, RunStatus

BenchExecutionStatus = Literal["resolved", "unresolved", "execution_failed", "not_executed"]
GIT_COMMIT_PATTERN = r"^([a-f0-9]{7,40}|unknown)$"


class BenchScenarioResult(Frozen):
    """One scenario. Ids and status are empty when it failed before a run existed."""

    scenario_key: str = Field(pattern=r"^-?[0-9]+:[a-z_]+$")
    scenario_id: str | None
    seed: int
    expected_cause: ExpectedCause
    run_id: str | None
    run_status: RunStatus | None
    diagnosed_cause: str | None
    detected: bool
    diagnosis_correct: bool
    verification_passed: bool
    execution_status: BenchExecutionStatus
    remaining_discrepancies: int | None = Field(ge=0)
    remaining_amount_delta: Amount | None
    resolved: bool
    false_alarm: bool
    llm_calls: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    duration_seconds: float = Field(ge=0)
    retries: int = Field(ge=0)
    fallback_used: bool
    recovered_from_error: bool
    trace_url: str | None
    error_message: str | None


class BenchSummary(Frozen):
    anomaly_total: int = Field(ge=0)
    detected: int = Field(ge=0)
    diagnosis_correct: int = Field(ge=0)
    resolved: int = Field(ge=0)
    clean_total: int = Field(ge=0)
    false_alarms: int = Field(ge=0)
    avg_llm_calls: float = Field(ge=0)
    avg_tokens: float = Field(ge=0)
    median_duration_seconds: float = Field(ge=0)
    error_runs: int = Field(ge=0)
    recovered_runs: int = Field(ge=0)
    failed_or_errored: tuple[str, ...]


class BenchModels(Frozen):
    primary: str
    fallback: str


class BenchTargets(Frozen):
    """Development targets (SC-002). They are goals, never results."""

    detected: str = "100%"
    diagnosis_correct: str = "at least 80%"
    false_alarms: str = "0"
    resolved: str = "at least 80%"


class BenchResults(Frozen):
    schema_version: Literal["1.0"] = "1.0"
    generated_at: datetime
    git_commit: str = Field(pattern=GIT_COMMIT_PATTERN)
    models: BenchModels
    seeds: tuple[int, ...] = Field(min_length=1)
    targets: BenchTargets
    summary: BenchSummary
    scenarios: tuple[BenchScenarioResult, ...]
