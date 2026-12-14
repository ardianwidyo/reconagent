"""Validation rules of the Phase 3 domain models (data-model.md sections 3-6)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from reconagent.domain.agents import BudgetConfig
from reconagent.domain.execution import (
    ApprovalDecision,
    ExecutionRecord,
    ReportTicket,
    StagingFingerprint,
)
from reconagent.domain.findings import DateRange, DiffResult, Measures, Totals
from reconagent.domain.runs import RunRecord

NOW = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)
SHA = "a" * 64


def _totals(count: int) -> Totals:
    zero = Measures(txn_count=0, liters=Decimal(0), amount=Decimal(0))
    return Totals(source=zero, warehouse=zero, delta=zero, discrepancy_count=count,
                  scanned_bytes=0)


def _diff(count: int) -> DiffResult:
    return DiffResult(
        scenario_id="scn_00000000", source_checksum="x",
        range=DateRange(start=date(2026, 11, 1), end=date(2026, 11, 2)), generated_at=NOW,
        totals=_totals(count), discrepancies=(), hints=(),
    )


def _execution(status: str, after: DiffResult | None, reason: str | None = None):
    return ExecutionRecord(
        status=status, before_totals=_totals(3), after_diff=after, failure_reason=reason,
        started_at=NOW, finished_at=NOW,
    )


def test_resolved_means_zero_discrepancies_and_nothing_else_does():
    assert _execution("resolved", _diff(0)).status == "resolved"
    for status, after in (("resolved", _diff(1)), ("resolved", None), ("unresolved", _diff(0))):
        with pytest.raises(ValidationError):
            _execution(status, after)


def test_execution_failed_needs_a_reason():
    with pytest.raises(ValidationError):
        _execution("execution_failed", None)
    assert _execution("execution_failed", None, "boom").failure_reason == "boom"


def test_created_ticket_needs_number_and_github_url():
    with pytest.raises(ValidationError):
        ReportTicket(status="created", updated_at=NOW)
    with pytest.raises(ValidationError):
        ReportTicket(status="created", issue_number=1, issue_url="https://evil.example/1",
                     updated_at=NOW)
    ticket = ReportTicket(status="created", issue_number=1,
                          issue_url="https://github.com/o/r/issues/1", updated_at=NOW)
    assert ticket.issue_number == 1


def test_approval_decision_rules():
    ok = ApprovalDecision(decision="reject", source="cli", proposal_sha256=SHA,
                          reason="no", decided_at=NOW)
    assert ok.reason == "no"
    for bad in (
        {"proposal_sha256": "xyz"},
        {"reason": "y" * 501, "decision": "reject"},
        {"reason": "why", "decision": "approve"},
        {"source": "robot"},
    ):
        values = {"decision": "approve", "source": "ui", "proposal_sha256": SHA,
                  "decided_at": NOW, **bad}
        with pytest.raises(ValidationError):
            ApprovalDecision(**values)


def test_fingerprints_compare_data_not_time():
    a = StagingFingerprint(scenario_id="s", row_count=2, amount_sum=Decimal("10.00"),
                           computed_at=NOW)
    later = a.model_copy(update={"computed_at": datetime(2027, 1, 1, tzinfo=UTC)})
    assert a.matches(later)
    assert not a.matches(a.model_copy(update={"row_count": 3}))


def test_phase2_snapshots_still_validate():
    record = RunRecord.model_validate({
        "schema_version": "1.0", "run_id": "run_aaaaaaaaaaaa",
        "range": {"start": "2026-11-01", "end": "2026-11-02"}, "status": "awaiting_approval",
        "budget_config": BudgetConfig().model_dump(), "created_at": NOW, "updated_at": NOW,
    })
    assert record.origin == "cli" and record.approval is None and record.execution is None
