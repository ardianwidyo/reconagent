"""Check what a staging rewrite would do to the data, before anyone runs it.

`sql_guard` proves a statement only targets staging. That is not enough: a legal
`CREATE OR REPLACE TABLE` can still empty the table or drop columns. These read-only checks
require that a correction keeps every transaction, the same columns, and does not rewrite rows
that are outside the verified dates both before and after.
The Verifier and the Executor both apply them.
"""

from collections.abc import Sequence

from reconagent.adapters.bq_schema import TABLE_SCHEMAS
from reconagent.adapters.ports import WarehouseReader
from reconagent.adapters.sql_guard import STAGING_TABLE_NAME, extract_fix_select
from reconagent.domain.agents import FixAction
from reconagent.domain.findings import DateRange
from reconagent.errors import SqlGuardError

COLUMNS = frozenset(name for name, _ in TABLE_SCHEMAS[STAGING_TABLE_NAME])


def check_correction(
    actions: Sequence[FixAction], warehouse: WarehouseReader, period: DateRange
) -> None:
    rewrites = [a for a in actions if a.kind == "staging_ctas"]
    if not rewrites:
        return
    # A second rewrite, or one after a backfill, would not be what the simulation checked.
    if len(rewrites) > 1 or actions[0].kind != "staging_ctas":
        raise SqlGuardError("only one staging_ctas is allowed, and it must be the first action")
    candidate = extract_fix_select(rewrites[0].sql, warehouse.dialect, warehouse.dataset)
    table = f"{warehouse.dataset}.{STAGING_TABLE_NAME}"
    _same_transactions(warehouse, table, candidate)
    _same_columns(warehouse, candidate)
    _same_outside(warehouse, table, candidate, period)


def _same_transactions(warehouse: WarehouseReader, table: str, candidate: str) -> None:
    for left, right, verb in (
        (table, f"({candidate})", "remove"),
        (f"({candidate})", table, "invent"),
    ):
        missing = warehouse.query(
            f"SELECT COUNT(*) AS n FROM {left} AS kept LEFT JOIN {right} AS other "
            "ON kept.transaction_id = other.transaction_id WHERE other.transaction_id IS NULL"
        )[0]["n"]
        if missing:
            raise SqlGuardError(f"correction would {verb} {missing} transaction row(s)")


def _same_columns(warehouse: WarehouseReader, candidate: str) -> None:
    rows = warehouse.query(f"SELECT * FROM ({candidate}) AS candidate LIMIT 1")
    if rows and set(rows[0]) != COLUMNS:
        raise SqlGuardError("correction must keep exactly the staging columns")


def _same_outside(
    warehouse: WarehouseReader, table: str, candidate: str, period: DateRange
) -> None:
    """A row that is outside the verified dates and stays outside must not change.

    Rows may cross the boundary (a timezone fix does that): the simulation and the post-check
    compare everything inside the range with the source, so those are covered there.
    """
    outside = (
        f"business_date < DATE '{period.start.isoformat()}' "
        f"OR business_date > DATE '{period.end.isoformat()}'"
    )
    columns = ", ".join(name for name, _ in TABLE_SCHEMAS[STAGING_TABLE_NAME])
    changed = warehouse.query(
        "SELECT COUNT(*) AS n FROM ("
        f"SELECT {columns} FROM ({candidate}) AS candidate WHERE {outside} "
        f"EXCEPT DISTINCT SELECT {columns} FROM {table}"
        ") AS changed WHERE changed.transaction_id NOT IN "
        f"(SELECT transaction_id FROM {table} WHERE NOT ({outside}))"
    )[0]["n"]
    if changed:
        raise SqlGuardError(f"correction would change {changed} row(s) outside the verified dates")
