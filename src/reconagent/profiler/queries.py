"""Read-only aggregation SQL, rendered per dialect. Inputs are validated before inlining."""

import re
from datetime import date

from reconagent.domain.findings import ProfileRequest

_CODE = re.compile(r"[A-Za-z0-9_-]+")

# Business time is WIB (UTC+7, no daylight saving).
_WIB_DATE = {
    "postgres": "CAST((txn_ts AT TIME ZONE 'UTC') + INTERVAL '7 hours' AS DATE)",
    "bigquery": "DATE(txn_ts, '+07:00')",
    "duckdb": "CAST(txn_ts + INTERVAL 7 HOUR AS DATE)",
}
_WIB_HOUR = {
    "postgres": "CAST(EXTRACT(HOUR FROM (txn_ts AT TIME ZONE 'UTC') + INTERVAL '7 hours') AS INT)",
    "bigquery": "EXTRACT(HOUR FROM txn_ts AT TIME ZONE '+07:00')",
    "duckdb": "CAST(EXTRACT(HOUR FROM txn_ts + INTERVAL 7 HOUR) AS INT)",
}


def _literal(value: str) -> str:
    if not _CODE.fullmatch(value):
        raise ValueError(f"invalid code: {value!r}")
    return f"'{value}'"


def _between(column: str, request: ProfileRequest) -> str:
    start, end = (_date(request.start_date), _date(request.end_date))
    return f"{column} BETWEEN {start} AND {end}"


def _date(value: date) -> str:
    return f"DATE '{value.isoformat()}'"


def _filters(outlet: str | None, product: str | None) -> str:
    parts = []
    if outlet is not None:
        parts.append(f" AND outlet_code = {_literal(outlet)}")
    if product is not None:
        parts.append(f" AND product_code = {_literal(product)}")
    return "".join(parts)


def source_daily(
    dialect: str, request: ProfileRequest, outlet: str | None = None, product: str | None = None
) -> str:
    day = _WIB_DATE[dialect]
    return (
        f"SELECT {day} AS business_date, outlet_code, product_code, COUNT(*) AS txn_count, "
        "SUM(liters) AS liters, SUM(amount) AS amount FROM pos.pos_transactions "
        f"WHERE {_between(day, request)}{_filters(outlet, product)} "
        "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    )


def source_hourly(dialect: str, request: ProfileRequest) -> str:
    day = _WIB_DATE[dialect]
    return (
        f"SELECT {day} AS business_date, {_WIB_HOUR[dialect]} AS hour_wib, outlet_code, "
        "SUM(liters) AS liters, SUM(amount) AS amount FROM pos.pos_transactions "
        f"WHERE {_between(day, request)} GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    )


def warehouse_daily(
    dataset: str, request: ProfileRequest, outlet: str | None = None, product: str | None = None
) -> str:
    return (
        "SELECT business_date, outlet_code, product_code, txn_count, liters, amount "
        f"FROM {dataset}.fact_sales_daily "
        f"WHERE {_between('business_date', request)}{_filters(outlet, product)} ORDER BY 1, 2, 3"
    )


def warehouse_hourly(dialect: str, dataset: str, request: ProfileRequest) -> str:
    return (
        f"SELECT business_date, {_WIB_HOUR[dialect]} AS hour_wib, outlet_code, "
        "SUM(liters) AS liters, SUM(amount) AS amount "
        f"FROM {dataset}.stg_pos_transactions "
        f"WHERE {_between('business_date', request)} GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    )


def warehouse_duplicates(dataset: str, request: ProfileRequest) -> str:
    return (
        "SELECT business_date, outlet_code, transaction_id, COUNT(*) AS copies "
        f"FROM {dataset}.stg_pos_transactions WHERE {_between('business_date', request)} "
        "GROUP BY 1, 2, 3 HAVING COUNT(*) > 1 ORDER BY 1, 2, 3"
    )
