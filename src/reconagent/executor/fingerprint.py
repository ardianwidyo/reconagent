"""Identify the staged data a correction was verified against (read-only)."""

from datetime import UTC, datetime
from decimal import Decimal

from reconagent.adapters.ports import WarehouseReader
from reconagent.domain.execution import StagingFingerprint
from reconagent.errors import WarehouseError


def compute_staging_fingerprint(warehouse: WarehouseReader) -> StagingFingerprint:
    dataset = warehouse.dataset
    loaded = warehouse.query(
        f"SELECT scenario_id FROM {dataset}.load_meta ORDER BY loaded_at DESC LIMIT 1"
    )
    if not loaded:
        raise WarehouseError("warehouse side: no loaded scenario")
    totals = warehouse.query(
        "SELECT COUNT(*) AS row_count, COALESCE(SUM(amount), 0) AS amount_sum "
        f"FROM {dataset}.stg_pos_transactions"
    )[0]
    return StagingFingerprint(
        scenario_id=loaded[0]["scenario_id"],
        row_count=totals["row_count"],
        amount_sum=Decimal(str(totals["amount_sum"])),
        computed_at=datetime.now(UTC),
    )
