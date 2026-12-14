"""In-memory DuckDB stand-in for Postgres and BigQuery, used by tests."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import duckdb

from reconagent.adapters.ports import Row
from reconagent.adapters.sql_guard import validate_select
from reconagent.domain.master import Outlet, Product
from reconagent.domain.transactions import GenerationMeta, SourceTransaction
from reconagent.errors import SqlGuardError, WarehouseError
from reconagent.truth.store import SqlTruthStore

BATCH = 500
_SCHEMA = """
CREATE SCHEMA pos; CREATE SCHEMA truth; CREATE SCHEMA recon_wh;
CREATE TABLE pos.outlet (outlet_code VARCHAR, legacy_code VARCHAR, name VARCHAR, region VARCHAR);
CREATE TABLE pos.product (product_code VARCHAR, name VARCHAR, price_per_liter DECIMAL(12,2));
CREATE TABLE pos.pos_transactions (transaction_id VARCHAR, outlet_code VARCHAR,
    pos_outlet_code VARCHAR, product_code VARCHAR, txn_ts TIMESTAMP, liters DECIMAL(12,3),
    price_per_liter DECIMAL(12,2), amount DECIMAL(16,2));
CREATE TABLE pos.generation_meta (seed INTEGER, start_date DATE, days INTEGER,
    row_count INTEGER, checksum VARCHAR);
CREATE TABLE truth.scenario (scenario_id VARCHAR PRIMARY KEY, label VARCHAR, seed INTEGER,
    anomaly_seed INTEGER, source_checksum VARCHAR);
CREATE TABLE truth.scenario_anomaly (scenario_id VARCHAR, anomaly_type VARCHAR,
    affected_outlets VARCHAR[], affected_dates DATE[], expected_liters_delta DECIMAL(18,3),
    expected_amount_delta DECIMAL(18,2), details VARCHAR, PRIMARY KEY (scenario_id, anomaly_type));
CREATE TABLE recon_wh.dim_outlet_map (pos_outlet_code VARCHAR, outlet_code VARCHAR);
CREATE TABLE recon_wh.stg_pos_transactions (transaction_id VARCHAR, outlet_code VARCHAR,
    pos_outlet_code VARCHAR, product_code VARCHAR, txn_ts TIMESTAMP, liters DECIMAL(12,3),
    price_per_liter DECIMAL(12,2), amount DECIMAL(16,2), batch_id VARCHAR, business_date DATE,
    load_date DATE, scenario_id VARCHAR);
CREATE TABLE recon_wh.load_meta (scenario_id VARCHAR, source_checksum VARCHAR,
    loaded_at TIMESTAMP);
CREATE TABLE recon_wh.fact_sales_daily (business_date DATE, outlet_code VARCHAR,
    product_code VARCHAR, txn_count BIGINT, liters DECIMAL(18,3), amount DECIMAL(18,2));
"""


def _value(value: Any) -> Any:
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


class DuckDbBackend:
    """Implements every storage port plus the truth store on one connection."""

    dialect = "duckdb"
    dataset = "recon_wh"
    scanned_bytes = 0

    def __init__(
        self,
        *,
        max_scan_bytes: int = 100_000_000,
        simulated_scan_bytes: int = 1024,
    ) -> None:
        self._db = duckdb.connect(":memory:", config={"enable_external_access": False})
        self._db.execute(_SCHEMA)
        self.truth = SqlTruthStore(self._execute, "?")
        self.max_scan_bytes = max_scan_bytes
        self.simulated_scan_bytes = simulated_scan_bytes

    def _execute(self, sql: str, params: Sequence[Any] = ()) -> list[tuple]:
        return self._db.execute(sql, list(params)).fetchall()

    def query(self, sql: str) -> list[Row]:
        validate_select(sql, self.dialect)
        self._require_single_select(sql)
        cursor = self._db.execute(sql)
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    def dry_run(self, sql: str) -> int:
        validate_select(sql, self.dialect, schemas=(self.dataset,))
        self._require_single_select(sql)
        try:
            self._db.execute(f"EXPLAIN {sql}").fetchall()
        except Exception as error:
            raise WarehouseError(f"warehouse side: dry-run failed ({error})") from error
        if self.simulated_scan_bytes > self.max_scan_bytes:
            raise WarehouseError(
                f"warehouse side: query would scan {self.simulated_scan_bytes} bytes, "
                f"limit is {self.max_scan_bytes}"
            )
        self.scanned_bytes += self.simulated_scan_bytes
        return self.simulated_scan_bytes

    def _require_single_select(self, sql: str) -> None:
        """Second opinion from DuckDB's own parser (sqlglot may read the text differently)."""
        statements = self._db.extract_statements(sql)
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise SqlGuardError("exactly one SELECT is allowed")

    def _insert(self, table: str, columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> None:
        marks = f"({', '.join('?' * len(columns))})"
        for start in range(0, len(rows), BATCH):
            chunk = rows[start : start + BATCH]
            self._db.execute(
                f"INSERT INTO {table} ({', '.join(columns)}) "
                f"VALUES {', '.join([marks] * len(chunk))}",
                [_value(value) for row in chunk for value in row],
            )

    def replace_source(
        self,
        outlets: Sequence[Outlet],
        products: Sequence[Product],
        transactions: Sequence[SourceTransaction],
        meta: GenerationMeta,
    ) -> None:
        for table, items in (
            ("pos.outlet", outlets),
            ("pos.product", products),
            ("pos.pos_transactions", transactions),
            ("pos.generation_meta", [meta]),
        ):
            self._db.execute(f"DELETE FROM {table}")
            if items:
                columns = tuple(type(items[0]).model_fields)
                self._insert(table, columns,
                             [[getattr(item, c) for c in columns] for item in items])

    def replace_table(self, table: str, rows: Sequence[Row]) -> None:
        self._db.execute(f"DELETE FROM {self.dataset}.{table}")
        if rows:
            columns = tuple(rows[0])
            self._insert(f"{self.dataset}.{table}", columns,
                         [[row[c] for c in columns] for row in rows])

    def append_rows(self, table: str, rows: Sequence[Row]) -> int:
        if rows:
            columns = tuple(rows[0])
            self._insert(f"{self.dataset}.{table}", columns,
                         [[row[c] for c in columns] for row in rows])
        return len(rows)

    def execute_ctas(self, sql: str) -> None:
        self._db.execute(sql)
