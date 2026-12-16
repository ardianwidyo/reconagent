"""Negative guardrail unit tests for SQL guard and dry-run byte caps (T028)."""

import pytest

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.sql_guard import extract_fix_select, validate_fix_sql, validate_select
from reconagent.errors import SqlGuardError, WarehouseError


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM pos.pos_transactions",
        "UPDATE pos.pos_transactions SET amount = 0",
        "INSERT INTO recon_wh.stg_pos_transactions VALUES ('x')",
        "MERGE INTO recon_wh.stg_pos_transactions USING recon_wh.fact_sales_daily "
        "ON 1=1 WHEN MATCHED THEN DELETE",
        "DROP TABLE recon_wh.stg_pos_transactions",
        "SELECT * FROM truth.scenario",
        "SELECT * FROM pos.pos_transactions -- comment",
        "SELECT 1; DROP TABLE pos.pos_transactions",
    ],
)
def test_validate_select_rejects_writes_ddl_truth_and_smuggling(sql: str):
    with pytest.raises(SqlGuardError):
        validate_select(sql, "postgres")


def test_validate_select_allows_window_row_number():
    sql = (
        "SELECT transaction_id FROM ("
        "SELECT transaction_id, ROW_NUMBER() OVER ("
        "PARTITION BY transaction_id ORDER BY load_date) AS rn "
        "FROM recon_wh.stg_pos_transactions) WHERE rn = 1"
    )
    assert validate_select(sql, "duckdb", schemas=("recon_wh",)) == sql


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM recon_wh.stg_pos_transactions WHERE 1=1",
        "INSERT INTO recon_wh.stg_pos_transactions SELECT * FROM recon_wh.stg_pos_transactions",
        "MERGE INTO recon_wh.stg_pos_transactions t USING recon_wh.stg_pos_transactions s "
        "ON t.transaction_id = s.transaction_id WHEN MATCHED THEN DELETE",
        "CREATE OR REPLACE TABLE recon_wh.fact_sales_daily AS "
        "SELECT * FROM recon_wh.stg_pos_transactions",
        "CREATE OR REPLACE TABLE pos.pos_transactions AS "
        "SELECT * FROM recon_wh.stg_pos_transactions",
        "CREATE TABLE recon_wh.stg_pos_transactions AS SELECT * FROM recon_wh.stg_pos_transactions",
        "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS SELECT * FROM truth.scenario",
        "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
        "SELECT * FROM recon_wh.stg_pos_transactions; DROP TABLE recon_wh.load_meta",
        "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
        "SELECT * FROM recon_wh.stg_pos_transactions -- sneaky",
    ],
)
def test_validate_fix_sql_rejects_dml_non_staging_and_unsafe_selects(sql: str):
    with pytest.raises(SqlGuardError):
        validate_fix_sql(sql, "duckdb", "recon_wh")


def test_validate_fix_sql_accepts_safe_staging_ctas():
    sql = (
        "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
        "SELECT transaction_id, ROUND(price_per_liter * liters, 2) AS amount "
        "FROM recon_wh.stg_pos_transactions"
    )
    assert validate_fix_sql(sql, "duckdb", "recon_wh") == sql
    inner = extract_fix_select(sql, "duckdb", "recon_wh")
    assert inner.upper().startswith("SELECT ")


def test_dry_run_rejects_oversized_scan():
    db = DuckDbBackend(max_scan_bytes=512, simulated_scan_bytes=2048)
    with pytest.raises(WarehouseError, match="limit is 512"):
        db.dry_run("SELECT COUNT(*) FROM recon_wh.stg_pos_transactions")


@pytest.mark.parametrize(
    "expression",
    [
        "DATETIME(txn_ts)",
        "DATETIME_ADD(txn_ts, INTERVAL 7 HOUR)",
        "TIMESTAMP_ADD(txn_ts, INTERVAL 7 HOUR)",
        "CURRENT_DATE()",
        "DATETIME(business_date, TIME '00:00:00')",
        "DATETIME(sold_at, 'Asia/Jakarta')",
        "DATETIME_SUB(sold_at, INTERVAL 7 HOUR)",
        "TIMESTAMP_SUB(sold_at, INTERVAL 7 HOUR)",
        "DATETIME_TRUNC(sold_at, DAY)",
        "TIME(sold_at)",
    ],
)
def test_pure_date_functions_are_allowed_in_warehouse_sql(expression: str):
    sql = f"SELECT {expression} AS v FROM recon_wh.stg_pos_transactions"

    assert validate_select(sql, "bigquery", schemas=("recon_wh",)) == sql
