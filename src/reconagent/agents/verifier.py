"""Deterministic Verifier node: re-runs evidence and simulates zero-delta without mutating data."""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from reconagent.adapters.correction_guard import check_correction
from reconagent.adapters.ports import SourceReader, WarehouseReader
from reconagent.adapters.sql_guard import extract_fix_select, validate_select
from reconagent.diff.compare import compare
from reconagent.domain.agents import (
    FixAction,
    FixProposal,
    RootCauseFinding,
    VerificationVerdict,
)
from reconagent.domain.findings import DateRange, EvidenceQuery, Profile, ProfileCell
from reconagent.errors import ReconError


def verify_proposal(
    source: SourceReader,
    warehouse: WarehouseReader,
    profile: Profile,
    finding: RootCauseFinding,
    proposal: FixProposal,
) -> VerificationVerdict:
    reasons: list[str] = []
    evidence_ok = _check_evidence(source, warehouse, finding, reasons)
    period = DateRange(start=profile.request.start_date, end=profile.request.end_date)
    dry_run_ok = _check_actions(source, warehouse, proposal, period, reasons)
    if not dry_run_ok:
        return VerificationVerdict(
            status="rejected",
            evidence_verified=evidence_ok,
            dry_run_verified=False,
            simulated_remaining_discrepancies=len(compare(profile, warehouse.dataset)),
            simulated_remaining_amount_delta=_total_abs_delta(compare(profile, warehouse.dataset)),
            reasons=tuple(reasons),
        )
    simulated_cells = _simulate_warehouse(source, warehouse, profile, proposal, reasons)
    if simulated_cells is None:
        baseline = compare(profile, warehouse.dataset)
        return VerificationVerdict(
            status="rejected",
            evidence_verified=evidence_ok,
            dry_run_verified=dry_run_ok,
            simulated_remaining_discrepancies=len(baseline),
            simulated_remaining_amount_delta=_total_abs_delta(baseline),
            reasons=tuple(reasons),
        )
    sim_profile = profile.model_copy(update={"warehouse": simulated_cells})
    remaining = compare(sim_profile, warehouse.dataset)
    if remaining:
        reasons.append(
            f"Simulated post-fix still has {len(remaining)} discrepancy cells "
            f"(abs amount delta {_total_abs_delta(remaining)})."
        )
    approved = evidence_ok and dry_run_ok and len(remaining) == 0
    return VerificationVerdict(
        status="approved" if approved else "rejected",
        evidence_verified=evidence_ok,
        dry_run_verified=dry_run_ok,
        simulated_remaining_discrepancies=len(remaining),
        simulated_remaining_amount_delta=_total_abs_delta(remaining),
        reasons=() if approved else tuple(reasons),
    )


def _check_evidence(
    source: SourceReader,
    warehouse: WarehouseReader,
    finding: RootCauseFinding,
    reasons: list[str],
) -> bool:
    queries: list[EvidenceQuery] = [
        q for hyp in finding.hypotheses for q in hyp.evidence_queries
    ]
    if not queries:
        reasons.append("Diagnosis includes no reproducible evidence queries.")
        return False
    ok = True
    non_empty = 0
    for query in queries:
        try:
            if query.dialect == "postgres":
                validate_select(query.sql, source.dialect, schemas=("pos",))
                rows = source.query(query.sql)
            else:
                validate_select(query.sql, warehouse.dialect, schemas=(warehouse.dataset,))
                rows = warehouse.query(query.sql)
            if rows:
                non_empty += 1
        except ReconError as error:
            reasons.append(f"Evidence query rejected/failed: {error}")
            ok = False
    if ok and non_empty == 0:
        reasons.append("All evidence queries returned 0 rows.")
        return False
    return ok


def _check_actions(
    source: SourceReader,
    warehouse: WarehouseReader,
    proposal: FixProposal,
    period: DateRange,
    reasons: list[str],
) -> bool:
    ok = True
    for action in proposal.actions:
        try:
            if action.kind == "staging_ctas":
                inner = extract_fix_select(action.sql, warehouse.dialect, warehouse.dataset)
                warehouse.dry_run(inner)
            else:
                validate_select(action.sql, source.dialect, schemas=("pos",))
        except ReconError as error:
            reasons.append(f"Fix action validation/dry-run failed: {error}")
            ok = False
    if not ok:
        return False
    try:
        check_correction(proposal.actions, warehouse, period)
    except ReconError as error:
        reasons.append(f"Fix would damage staging data: {error}")
        return False
    return True


def _simulate_warehouse(
    source: SourceReader,
    warehouse: WarehouseReader,
    profile: Profile,
    proposal: FixProposal,
    reasons: list[str],
) -> tuple[ProfileCell, ...] | None:
    cells: list[ProfileCell] = list(profile.warehouse)
    for action in proposal.actions:
        try:
            if action.kind == "staging_ctas":
                cells = _simulate_ctas(warehouse, profile, action)
            else:
                cells = _simulate_backfill(source, cells, action, profile)
        except Exception as error:
            reasons.append(f"Simulation failed for {action.kind}: {error}")
            return None
    return tuple(cells)


def _simulate_ctas(
    warehouse: WarehouseReader, profile: Profile, action: FixAction
) -> list[ProfileCell]:
    inner = extract_fix_select(action.sql, warehouse.dialect, warehouse.dataset)
    start = profile.request.start_date.isoformat()
    end = profile.request.end_date.isoformat()
    sim_sql = (
        f"WITH fixed_stg AS ({inner}) "
        "SELECT business_date, outlet_code, product_code, "
        "COUNT(*) AS txn_count, SUM(liters) AS liters, SUM(amount) AS amount "
        "FROM fixed_stg "
        f"WHERE business_date BETWEEN DATE '{start}' AND DATE '{end}' "
        "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    )
    rows = warehouse.query(sim_sql)
    return [_row_to_cell(row) for row in rows]


def _simulate_backfill(
    source: SourceReader,
    current_cells: list[ProfileCell],
    action: FixAction,
    profile: Profile,
) -> list[ProfileCell]:
    rows = source.query(action.sql)
    totals: dict[tuple[date, str, str], list[Decimal | int]] = defaultdict(
        lambda: [0, Decimal(0), Decimal(0)]
    )
    for cell in current_cells:
        key = (cell.business_date, cell.outlet_code, cell.product_code)
        totals[key][0] = int(totals[key][0]) + cell.txn_count
        totals[key][1] = Decimal(totals[key][1]) + cell.liters
        totals[key][2] = Decimal(totals[key][2]) + cell.amount
    start, end = profile.request.start_date, profile.request.end_date
    for row in rows:
        day = _extract_business_date(row)
        if start <= day <= end:
            key = (day, str(row["outlet_code"]), str(row["product_code"]))
            totals[key][0] = int(totals[key][0]) + 1
            totals[key][1] = Decimal(totals[key][1]) + Decimal(str(row["liters"]))
            totals[key][2] = Decimal(totals[key][2]) + Decimal(str(row["amount"]))
    return [
        ProfileCell(
            business_date=k[0],
            outlet_code=k[1],
            product_code=k[2],
            txn_count=int(v[0]),
            liters=Decimal(v[1]),
            amount=Decimal(v[2]),
        )
        for k, v in sorted(totals.items())
    ]


def _row_to_cell(row: dict) -> ProfileCell:
    return ProfileCell(
        business_date=_to_date(row["business_date"]),
        outlet_code=str(row["outlet_code"]),
        product_code=str(row["product_code"]),
        txn_count=int(row["txn_count"]),
        liters=Decimal(str(row["liters"])),
        amount=Decimal(str(row["amount"])),
    )


def _extract_business_date(row: dict) -> date:
    if "business_date" in row and row["business_date"] is not None:
        return _to_date(row["business_date"])
    ts = row["txn_ts"]
    if isinstance(ts, datetime):
        utc_ts = ts.astimezone(UTC) if ts.tzinfo is not None else ts.replace(tzinfo=UTC)
        return (utc_ts + timedelta(hours=7)).date()
    parsed = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    utc_ts = parsed.astimezone(UTC) if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    return (utc_ts + timedelta(hours=7)).date()


def _to_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _total_abs_delta(discrepancies: tuple) -> Decimal:
    return sum((abs(d.delta.amount) for d in discrepancies), Decimal("0"))
