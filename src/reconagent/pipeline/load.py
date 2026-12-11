"""Write staging, the daily fact table and load metadata (no DML: sandbox rules)."""

from collections.abc import Sequence
from datetime import UTC, datetime

from reconagent.adapters.ports import WarehouseWriter
from reconagent.domain.transactions import StagingRow
from reconagent.pipeline.transform import OutletMap

FACT_SQL = (
    "CREATE OR REPLACE TABLE {dataset}.fact_sales_daily AS "
    "SELECT business_date, outlet_code, product_code, COUNT(*) AS txn_count, "
    "SUM(liters) AS liters, SUM(amount) AS amount "
    "FROM {dataset}.stg_pos_transactions GROUP BY business_date, outlet_code, product_code"
)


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
    warehouse.replace_table("stg_pos_transactions", [dict(row) for row in rows])
    warehouse.execute_ctas(FACT_SQL.format(dataset=warehouse.dataset))
    warehouse.replace_table(
        "load_meta",
        [{"scenario_id": scenario_id, "source_checksum": source_checksum,
          "loaded_at": datetime.now(UTC)}],
    )
