"""Contract tests validating RunRecord against run-result.schema.json (T016)."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from jsonschema import Draft202012Validator

from reconagent.domain.agents import (
    BudgetConfig,
    BudgetUsage,
    FixAction,
    FixProposal,
    RootCauseFinding,
    RootCauseHypothesis,
    VerificationVerdict,
)
from reconagent.domain.execution import (
    ApprovalDecision,
    ExecutionRecord,
    ReportTicket,
    StagingFingerprint,
)
from reconagent.domain.findings import DateRange, EvidenceQuery, Measures, Totals
from reconagent.domain.runs import RunRecord, StepRecord

SCHEMA = json.loads(
    (Path(__file__).parents[2] / "specs/002-agents-and-guardrails/contracts/run-result.schema.json")
    .read_text(encoding="utf-8")
)
NOW = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)


def _validate(record: RunRecord) -> None:
    Draft202012Validator(SCHEMA).validate(record.model_dump(mode="json"))


def test_clean_run_record_matches_schema():
    record = RunRecord(
        run_id="run_a1b2c3d4e5f6",
        range=DateRange(start=date(2026, 11, 1), end=date(2026, 11, 5)),
        scenario_id="scn_00000001",
        status="clean",
        verifier_retries=0,
        budget_config=BudgetConfig(),
        budget_usage=BudgetUsage(),
        trace_id="trace_1",
        trace_url="https://cloud.langfuse.com/trace/trace_1",
        steps=(
            StepRecord(
                run_id="run_a1b2c3d4e5f6",
                step_name="profiler_diff",
                attempt=1,
                status="completed",
                duration_ms=120,
                started_at=NOW,
                finished_at=NOW,
            ),
        ),
        created_at=NOW,
        updated_at=NOW,
    )
    _validate(record)


def test_awaiting_approval_run_record_matches_schema():
    ev = EvidenceQuery(dialect="bigquery", sql="SELECT COUNT(*) FROM recon_wh.stg_pos_transactions")
    record = RunRecord(
        run_id="run_112233445566",
        range=DateRange(start=date(2026, 11, 1), end=date(2026, 11, 5)),
        scenario_id="scn_00000002",
        status="awaiting_approval",
        verifier_retries=1,
        budget_config=BudgetConfig(),
        budget_usage=BudgetUsage(
            llm_calls=2, input_tokens=500, output_tokens=200, total_tokens=700, elapsed_seconds=3.5
        ),
        trace_id="trace_2",
        trace_url="https://cloud.langfuse.com/trace/trace_2",
        finding=RootCauseFinding(
            primary_cause="duplicate",
            hypotheses=(
                RootCauseHypothesis(
                    category="duplicate",
                    confidence=0.95,
                    summary="Duplicate transaction_id rows detected in staging.",
                    evidence_queries=(ev,),
                ),
            ),
            investigative_queries=(ev,),
            evidence_rows={ev.sql: 1},
            reasoning="Duplicates confirmed.",
        ),
        fix_proposal=FixProposal(
            summary="Deduplicate staging by transaction_id.",
            actions=(
                FixAction(
                    kind="staging_ctas",
                    target_table="recon_wh.stg_pos_transactions",
                    sql=(
                        "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
                        "SELECT * FROM recon_wh.stg_pos_transactions"
                    ),
                    dialect="bigquery",
                    description="Dedup staging.",
                    estimated_affected_rows=10,
                    dry_run_scanned_bytes=4096,
                ),
            ),
            total_estimated_rows=10,
            total_dry_run_bytes=4096,
            dry_run_passed=True,
        ),
        verdict=VerificationVerdict(
            status="approved",
            evidence_verified=True,
            dry_run_verified=True,
            simulated_remaining_discrepancies=0,
            simulated_remaining_amount_delta=Decimal("0"),
            reasons=(),
        ),
        created_at=NOW,
        updated_at=NOW,
    )
    _validate(record)


def test_executed_run_record_matches_schema_1_1():
    record = RunRecord(
        run_id="run_a1b2c3d4e5f6",
        origin="demo",
        range=DateRange(start=date(2026, 11, 1), end=date(2026, 11, 5)),
        status="execution_failed",
        budget_config=BudgetConfig(),
        staging_fingerprint=StagingFingerprint(
            scenario_id="scn_00000001", row_count=3, amount_sum=Decimal("10.00"), computed_at=NOW
        ),
        approval=ApprovalDecision(
            decision="approve", source="ui", proposal_sha256="a" * 64, decided_at=NOW
        ),
        execution=ExecutionRecord(
            status="execution_failed", before_totals=_totals(), failure_reason="stale",
            started_at=NOW, finished_at=NOW,
        ),
        report=ReportTicket(
            status="created", issue_number=1, issue_url="https://github.com/o/r/issues/1",
            attempts=1, updated_at=NOW,
        ),
        steps=(
            StepRecord(
                run_id="run_a1b2c3d4e5f6", step_name="executor", attempt=1, status="failed",
                started_at=NOW,
            ),
        ),
        created_at=NOW,
        updated_at=NOW,
    )
    _validate(record)


def _totals() -> Totals:
    zero = Measures(txn_count=0, liters=Decimal(0), amount=Decimal(0))
    return Totals(source=zero, warehouse=zero, delta=zero, discrepancy_count=1, scanned_bytes=0)
