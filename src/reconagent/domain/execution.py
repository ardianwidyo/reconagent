"""Frozen approval, execution and report-ticket models (data-model.md sections 3-6)."""

import unicodedata
from datetime import datetime
from typing import Literal

from pydantic import Field, HttpUrl, field_validator, model_validator

from reconagent.domain.agents import FixKind
from reconagent.domain.base import Amount, Frozen
from reconagent.domain.findings import DiffResult, Totals

MAX_REASON_LENGTH = 500
SHA256_PATTERN = r"^[a-f0-9]{64}$"
ApprovalSource = Literal["ui", "cli", "bench_auto"]
Decision = Literal["approve", "reject"]
ExecutionStatus = Literal["resolved", "unresolved", "execution_failed"]
ReportStatus = Literal["pending", "created", "failed", "skipped"]


def clean_reason(value: object) -> object:
    """Trim and drop control characters; a blank reason counts as none."""
    if not isinstance(value, str):
        return value
    printable = "".join(c for c in value if not unicodedata.category(c).startswith("C"))
    return printable.strip() or None


class StagingFingerprint(Frozen):
    """Cheap identity of the staged data a correction was verified against."""

    scenario_id: str
    row_count: int = Field(ge=0)
    amount_sum: Amount
    computed_at: datetime

    def matches(self, other: "StagingFingerprint") -> bool:
        return (self.scenario_id, self.row_count, self.amount_sum) == (
            other.scenario_id, other.row_count, other.amount_sum,
        )


class ApprovalDecision(Frozen):
    decision: Decision
    source: ApprovalSource
    proposal_sha256: str = Field(pattern=SHA256_PATTERN)
    reason: str | None = Field(default=None, max_length=MAX_REASON_LENGTH)
    decided_at: datetime

    _clean = field_validator("reason", mode="before")(clean_reason)

    @model_validator(mode="after")
    def _reason_only_for_rejection(self) -> "ApprovalDecision":
        if self.reason is not None and self.decision != "reject":
            raise ValueError("a reason is only recorded for a rejection")
        return self


class AppliedAction(Frozen):
    kind: FixKind
    target_table: str
    sql_sha256: str = Field(pattern=SHA256_PATTERN)
    rows_written: int = Field(ge=0)
    duration_ms: int = Field(ge=0)


class ExecutionRecord(Frozen):
    status: ExecutionStatus
    applied_actions: tuple[AppliedAction, ...] = ()
    before_totals: Totals
    after_diff: DiffResult | None = None
    failure_reason: str | None = None
    started_at: datetime
    finished_at: datetime

    @model_validator(mode="after")
    def _status_matches_outcome(self) -> "ExecutionRecord":
        remaining = None if self.after_diff is None else self.after_diff.totals.discrepancy_count
        if self.status == "resolved" and remaining != 0:
            raise ValueError("resolved requires a re-reconciliation with zero discrepancies")
        if self.status == "unresolved" and not remaining:
            raise ValueError("unresolved requires remaining discrepancies")
        if self.status == "execution_failed" and not self.failure_reason:
            raise ValueError("execution_failed requires a failure_reason")
        return self


class ReportTicket(Frozen):
    status: ReportStatus
    issue_number: int | None = None
    issue_url: HttpUrl | None = None
    attempts: int = Field(default=0, ge=0)
    error_message: str | None = None
    updated_at: datetime

    @model_validator(mode="after")
    def _created_has_link(self) -> "ReportTicket":
        if self.issue_url is not None and self.issue_url.host != "github.com":
            raise ValueError("issue_url must point to github.com")
        if self.status == "created" and (self.issue_number is None or self.issue_url is None):
            raise ValueError("a created ticket needs issue_number and issue_url")
        return self
