"""Frozen run persistence and Phase 2 gate report models (data-model.md)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from reconagent.domain.agents import (
    BudgetConfig,
    BudgetUsage,
    FixProposal,
    RootCauseFinding,
    VerificationVerdict,
)
from reconagent.domain.base import Frozen
from reconagent.domain.execution import (
    ApprovalDecision,
    ExecutionRecord,
    ReportTicket,
    StagingFingerprint,
)
from reconagent.domain.findings import DateRange, DiffResult

RunStatus = Literal[
    "running",
    "clean",
    "awaiting_approval",
    "needs_manual_investigation",
    "budget_exceeded",
    "failed",
    "rejected",
    "approved",
    "executing",
    "resolved",
    "unresolved",
    "execution_failed",
]
# Statuses the agent graph cannot resume. `awaiting_approval` can still be decided.
TERMINAL_RUN_STATUSES: frozenset[str] = frozenset({
    "clean",
    "awaiting_approval",
    "needs_manual_investigation",
    "budget_exceeded",
    "rejected",
    "approved",
    "executing",
    "resolved",
    "unresolved",
    "execution_failed",
})
# Every legal status change (data-model.md section 1).
ALLOWED_TRANSITIONS: frozenset[tuple[str, str]] = frozenset({
    ("running", "clean"),
    ("running", "needs_manual_investigation"),
    ("running", "budget_exceeded"),
    ("running", "failed"),
    ("running", "awaiting_approval"),
    ("awaiting_approval", "rejected"),
    ("awaiting_approval", "approved"),
    ("approved", "executing"),
    ("executing", "resolved"),
    ("executing", "unresolved"),
    ("executing", "execution_failed"),
})
# The ground-truth label may be shown only once no decision is pending (FR-006).
LABEL_VISIBLE_STATUSES: frozenset[str] = frozenset({
    "clean",
    "needs_manual_investigation",
    "budget_exceeded",
    "failed",
    "rejected",
    "resolved",
    "unresolved",
    "execution_failed",
})
StepName = Literal[
    "profiler_diff",
    "root_cause",
    "fix_proposer",
    "verifier",
    "approval",
    "executor",
    "rereconcile",
    "reporter",
]
RunOrigin = Literal["cli", "demo", "bench"]
StepStatus = Literal["pending", "running", "completed", "failed", "retrying"]
ExpectedCause = Literal[
    "clean",
    "duplicate",
    "timezone_shift",
    "late_arrival",
    "failed_batch",
    "outlet_mapping",
    "rounding",
]

RUN_ID_PATTERN = r"^run_[a-f0-9]{12}$"
MAX_VERIFIER_RETRIES = 2
GATE_PASS_RATIO = 0.8


class StepRecord(Frozen):
    run_id: str = Field(pattern=RUN_ID_PATTERN)
    step_name: StepName
    attempt: int = Field(ge=1)
    status: StepStatus
    model_used: str | None = None
    fallback_used: bool = False
    llm_calls: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    duration_ms: int = Field(default=0, ge=0)
    error_message: str | None = None
    output_json: dict[str, Any] | None = None
    started_at: datetime
    finished_at: datetime | None = None


class RunRecord(Frozen):
    schema_version: Literal["1.0", "1.1"] = "1.1"
    run_id: str = Field(pattern=RUN_ID_PATTERN)
    origin: RunOrigin = "cli"
    range: DateRange
    scenario_id: str | None = None
    status: RunStatus
    verifier_retries: int = Field(default=0, ge=0, le=MAX_VERIFIER_RETRIES)
    budget_config: BudgetConfig
    budget_usage: BudgetUsage = Field(default_factory=BudgetUsage)
    trace_id: str | None = None
    trace_url: str | None = None
    diff_result: DiffResult | None = None
    finding: RootCauseFinding | None = None
    fix_proposal: FixProposal | None = None
    verdict: VerificationVerdict | None = None
    staging_fingerprint: StagingFingerprint | None = None
    approval: ApprovalDecision | None = None
    execution: ExecutionRecord | None = None
    report: ReportTicket | None = None
    steps: tuple[StepRecord, ...] = ()
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class RunHead(Frozen):
    """What a listing needs to know about a run, without its multi-megabyte snapshot."""

    run_id: str
    status: RunStatus
    updated_at: datetime


class AgentGateScenarioResult(Frozen):
    scenario_id: str
    seed: int
    expected_cause: ExpectedCause
    run_id: str
    run_status: RunStatus
    diagnosed_cause: str | None = None
    diagnosis_correct: bool
    verification_passed: bool
    false_alarm: bool
    llm_calls: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    retries: int = Field(default=0, ge=0)
    fallback_used: bool = False
    trace_url: str | None = None
    error_message: str | None = None


class AgentGateReport(Frozen):
    generated_at: datetime
    seeds: tuple[int, ...]
    anomaly_total: int = Field(ge=0)
    diagnosis_correct_count: int = Field(ge=0)
    verification_passed_count: int = Field(ge=0)
    clean_total: int = Field(ge=0)
    false_alarm_count: int = Field(ge=0)
    passed: bool
    scenarios: tuple[AgentGateScenarioResult, ...]

    @classmethod
    def from_scenarios(
        cls,
        *,
        generated_at: datetime,
        seeds: tuple[int, ...],
        scenarios: tuple[AgentGateScenarioResult, ...],
    ) -> "AgentGateReport":
        anomalies = [s for s in scenarios if s.expected_cause != "clean"]
        clean = [s for s in scenarios if s.expected_cause == "clean"]
        diag_ok = sum(1 for s in anomalies if s.diagnosis_correct)
        ver_ok = sum(1 for s in anomalies if s.verification_passed)
        false_alarms = sum(1 for s in clean if s.false_alarm)
        min_ok = GATE_PASS_RATIO * len(anomalies)
        passed = diag_ok >= min_ok and ver_ok >= min_ok and false_alarms == 0
        return cls(
            generated_at=generated_at,
            seeds=seeds,
            anomaly_total=len(anomalies),
            diagnosis_correct_count=diag_ok,
            verification_passed_count=ver_ok,
            clean_total=len(clean),
            false_alarm_count=false_alarms,
            passed=passed,
            scenarios=scenarios,
        )
