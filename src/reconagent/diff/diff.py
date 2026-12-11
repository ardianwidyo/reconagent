"""Assemble a DiffResult. Reports facts and hints only, never a root cause (FR-021)."""

from datetime import UTC, datetime
from decimal import Decimal

from reconagent.diff.compare import compare, subtract
from reconagent.diff.hints import (
    date_shift_pair,
    duplicate_ids,
    hour_concentration,
    missing_batch,
    offsetting_outlets,
    small_widespread,
)
from reconagent.domain.findings import (
    DateRange,
    DiffResult,
    Hint,
    Measures,
    Profile,
    ProfileCell,
    Totals,
)

DETECTORS = (
    duplicate_ids,
    hour_concentration,
    date_shift_pair,
    missing_batch,
    offsetting_outlets,
    small_widespread,
)


def build_hints(profile: Profile, dataset: str) -> tuple[Hint, ...]:
    return tuple(hint for module in DETECTORS for hint in module.detect(profile, dataset))


def _total(cells: tuple[ProfileCell, ...]) -> Measures:
    return Measures(
        txn_count=sum(c.txn_count for c in cells),
        liters=sum((c.liters for c in cells), Decimal(0)),
        amount=sum((c.amount for c in cells), Decimal(0)),
    )


def run_diff(profile: Profile, dataset: str) -> DiffResult:
    discrepancies = compare(profile, dataset)
    source, warehouse = _total(profile.source), _total(profile.warehouse)
    return DiffResult(
        scenario_id=profile.scenario_id,
        source_checksum=profile.source_checksum,
        range=DateRange(start=profile.request.start_date, end=profile.request.end_date),
        generated_at=datetime.now(UTC),
        totals=Totals(
            source=source, warehouse=warehouse, delta=subtract(warehouse, source),
            discrepancy_count=len(discrepancies), scanned_bytes=profile.scanned_bytes,
        ),
        discrepancies=discrepancies,
        hints=build_hints(profile, dataset),
    )
