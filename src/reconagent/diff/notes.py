"""Warnings about how the chosen date range can hide or fake differences."""

from reconagent.domain.findings import DiffResult


def range_notes(result: DiffResult) -> list[str]:
    totals = result.totals
    if totals.source.txn_count == 0 and totals.warehouse.txn_count == 0:
        return ["no data in the requested range"]
    notes = []
    days = {d.business_date for d in result.discrepancies if d.delta.amount < 0}
    if result.range.start in days:
        notes.append(
            f"shortfall on the first day {result.range.start}: rows may have moved to an earlier "
            "date, widen the range"
        )
    if result.range.end in days:
        notes.append(
            f"shortfall on the last day {result.range.end}: data may be missing or late, "
            "widen the range"
        )
    return notes
