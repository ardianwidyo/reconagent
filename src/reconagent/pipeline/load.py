"""Write staging, the daily fact table and load metadata (no DML: sandbox rules)."""

from collections.abc import Iterator, Sequence
from datetime import UTC, datetime

from reconagent.adapters.ports import Row, WarehouseWriter
from reconagent.domain.transactions import StagingRow
from reconagent.pipeline.transform import OutletMap

FACT_SQL = (
    "CREATE OR REPLACE TABLE {dataset}.fact_sales_daily AS "
    "SELECT business_date, outlet_code, product_code, COUNT(*) AS txn_count, "
    "SUM(liters) AS liters, SUM(amount) AS amount "
    "FROM {dataset}.stg_pos_transactions GROUP BY business_date, outlet_code, product_code"
)


class _RowsAsDicts(Sequence[Row]):
    """Plain-dict view of staging rows, built one row at a time instead of as a second list."""

    def __init__(self, rows: Sequence[StagingRow]) -> None:
        self._rows = rows

    def __len__(self) -> int:
        return len(self._rows)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [dict(row) for row in self._rows[index]]
        return dict(self._rows[index])

    def __iter__(self) -> Iterator[Row]:
        return (dict(row) for row in self._rows)


def load_warehouse(
    warehouse: WarehouseWriter,
    rows: Sequence[StagingRow],
    outlet_map: OutletMap,
    scenario_id: str,
    source_checksum: str,
) -> None:
    warehouse.replace_table(
        "dim_outlet_map",
        [{"pos_outlet_code": k, "outlet_code": v} for k, v in outlet_map.items()],
    )
    warehouse.replace_table("stg_pos_transactions", _RowsAsDicts(rows))
    warehouse.execute_ctas(FACT_SQL.format(dataset=warehouse.dataset))
    warehouse.replace_table(
        "load_meta",
        [{"scenario_id": scenario_id, "source_checksum": source_checksum,
          "loaded_at": datetime.now(UTC)}],
    )
