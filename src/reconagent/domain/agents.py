"""Frozen domain models for Phase 2 multi-agent contracts (data-model.md)."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from reconagent.domain.base import Amount, Frozen
from reconagent.domain.findings import EvidenceQuery

RootCauseCategory = Literal[
    "duplicate",
    "timezone_shift",
    "late_arrival",
    "failed_batch",
    "outlet_mapping",
    "rounding",
    "unknown",
]
FixKind = Literal["staging_ctas", "backfill_batch"]
SqlDialect = Literal["bigquery", "postgres", "duckdb"]
VerificationStatus = Literal["approved", "rejected"]

STAGING_TABLE_SUFFIX = ".stg_pos_transactions"


class RootCauseHypothesis(Frozen):
    category: RootCauseCategory
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str = Field(min_length=10)
    affected_outlets: tuple[str, ...] = ()
    affected_dates: tuple[date, ...] = ()
    evidence_queries: tuple[EvidenceQuery, ...] = Field(min_length=1)


class RootCauseFinding(Frozen):
    primary_cause: RootCauseCategory
    hypotheses: tuple[RootCauseHypothesis, ...] = Field(min_length=1)
    investigative_queries: tuple[EvidenceQuery, ...] = ()
    evidence_rows: dict[str, int] = Field(default_factory=dict)
    reasoning: str = ""


class FixAction(Frozen):
    kind: FixKind
    target_table: str
    sql: str
    dialect: SqlDialect
    description: str
    estimated_affected_rows: int = Field(ge=0)
    dry_run_scanned_bytes: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _staging_only(self) -> "FixAction":
        if not self.target_table.endswith(STAGING_TABLE_SUFFIX):
            raise ValueError(f"target_table must end with '{STAGING_TABLE_SUFFIX}'")
        return self


class FixProposal(Frozen):
    summary: str
    actions: tuple[FixAction, ...] = Field(min_length=1)
    total_estimated_rows: int = Field(ge=0)
    total_dry_run_bytes: int = Field(default=0, ge=0)
    dry_run_passed: bool


class VerificationVerdict(Frozen):
    status: VerificationStatus
    evidence_verified: bool
    dry_run_verified: bool
    simulated_remaining_discrepancies: int = Field(ge=0)
    simulated_remaining_amount_delta: Amount = Decimal("0")
    reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _rejected_requires_reasons(self) -> "VerificationVerdict":
        if self.status == "rejected" and not self.reasons:
            raise ValueError("rejected verdict must include at least one reason")
        return self


class BudgetConfig(Frozen):
    max_llm_calls: int = Field(default=15, ge=1)
    max_total_tokens: int = Field(default=50_000, ge=100)
    max_duration_seconds: float = Field(default=180.0, gt=0)


class BudgetUsage(Frozen):
    llm_calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    elapsed_seconds: float = Field(default=0.0, ge=0.0)
    retries: int = Field(default=0, ge=0)
    fallback_used: bool = False
