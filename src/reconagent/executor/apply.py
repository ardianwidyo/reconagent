"""Apply an approved proposal to the staging table, and nowhere else.

Every action is validated again before the first write. SQL written by a model is only used
as a `staging_ctas` the guard accepts, or as a read-only SELECT that names the rows to
backfill; the rows themselves are rebuilt by the normal ETL transformation.
"""

import hashlib
import time
from collections.abc import Iterator

from reconagent.adapters.correction_guard import check_correction
from reconagent.adapters.ports import Row, SourceReader, WarehouseWriter
from reconagent.adapters.sql_guard import STAGING_TABLE_NAME, validate_fix_sql, validate_select
from reconagent.domain.agents import FixAction, FixProposal
from reconagent.domain.execution import AppliedAction
from reconagent.domain.findings import DateRange
from reconagent.errors import ExecutionError
from reconagent.pipeline import extract, transform

ID_COLUMN = "transaction_id"


def apply_actions(
    proposal: FixProposal,
    source: SourceReader,
    warehouse: WarehouseWriter,
    dataset: str,
    period: DateRange,
) -> Iterator[AppliedAction]:
    """Yield each action as it lands, so a later failure still shows what was written."""
    # Check everything (including what the backfill queries return) before writing anything.
    wanted = [_validate(action, source, warehouse, dataset) for action in proposal.actions]
    check_correction(proposal.actions, warehouse, period)
    for action, ids in zip(proposal.actions, wanted, strict=True):
        started = time.monotonic()
        rows = _apply(action, ids, source, warehouse, dataset)
        yield AppliedAction(
            kind=action.kind,
            target_table=action.target_table,
            sql_sha256=hashlib.sha256(action.sql.encode("utf-8")).hexdigest(),
            rows_written=rows,
            duration_ms=int((time.monotonic() - started) * 1000),
        )


def _validate(
    action: FixAction, source: SourceReader, warehouse: WarehouseWriter, dataset: str
) -> frozenset[str]:
    """Reject anything off-limits; return the ids a backfill asks for."""
    if action.target_table != f"{dataset}.{STAGING_TABLE_NAME}":
        raise ExecutionError(f"target must be {dataset}.{STAGING_TABLE_NAME}")
    if action.kind == "staging_ctas":
        validate_fix_sql(action.sql, warehouse.dialect, dataset)
        return frozenset()
    validate_select(action.sql, source.dialect, schemas=("pos",))
    selected = source.query(action.sql)
    if any(ID_COLUMN not in row for row in selected):
        raise ExecutionError(f"backfill query must return a {ID_COLUMN} column")
    return frozenset(row[ID_COLUMN] for row in selected)


def _apply(
    action: FixAction,
    ids: frozenset[str],
    source: SourceReader,
    warehouse: WarehouseWriter,
    dataset: str,
) -> int:
    if action.kind == "staging_ctas":
        warehouse.execute_ctas(action.sql)
        sql = f"SELECT COUNT(*) AS n FROM {dataset}.{STAGING_TABLE_NAME}"
        return int(warehouse.query(sql)[0]["n"])
    return warehouse.append_rows(STAGING_TABLE_NAME, _backfill_rows(ids, source, warehouse))


def _backfill_rows(
    ids: frozenset[str], source: SourceReader, warehouse: WarehouseWriter
) -> list[Row]:
    table = f"{warehouse.dataset}.{STAGING_TABLE_NAME}"
    staged = {row[ID_COLUMN] for row in warehouse.query(f"SELECT {ID_COLUMN} FROM {table}")}
    missing = ids - staged
    if not missing:
        return []
    wanted = [t for t in extract.fetch_transactions(source) if t.transaction_id in missing]
    outlet_map = transform.default_outlet_map(extract.fetch_outlets(source))
    scenario_id = _loaded_scenario_id(warehouse)
    return [dict(row) for row in transform.to_staging(wanted, outlet_map, scenario_id)]


def _loaded_scenario_id(warehouse: WarehouseWriter) -> str:
    rows = warehouse.query(
        f"SELECT scenario_id FROM {warehouse.dataset}.load_meta ORDER BY loaded_at DESC LIMIT 1"
    )
    if not rows:
        raise ExecutionError("warehouse has no loaded scenario")
    return rows[0]["scenario_id"]
