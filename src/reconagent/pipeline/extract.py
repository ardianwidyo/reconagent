"""Read master data and transactions from the source."""

from collections.abc import Iterator

from reconagent.adapters.ports import SourceReader
from reconagent.domain.master import Outlet
from reconagent.domain.transactions import GenerationMeta, SourceTransaction

TRANSACTIONS_SQL = (
    "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, liters, "
    "price_per_liter, amount FROM pos.pos_transactions ORDER BY transaction_id"
)


def fetch_outlets(source: SourceReader) -> list[Outlet]:
    rows = source.query(
        "SELECT outlet_code, legacy_code, name, region FROM pos.outlet ORDER BY outlet_code"
    )
    return [Outlet(**row) for row in rows]


def fetch_meta(source: SourceReader) -> GenerationMeta | None:
    rows = source.query(
        "SELECT seed, start_date, days, row_count, checksum FROM pos.generation_meta"
    )
    return GenerationMeta(**rows[0]) if rows else None


def stream_transactions(source: SourceReader) -> Iterator[SourceTransaction]:
    """Models built one at a time, so a full list of them never exists next to the staging rows."""
    for row in source.query(TRANSACTIONS_SQL):
        yield SourceTransaction(**row)


def fetch_transactions(source: SourceReader) -> list[SourceTransaction]:
    return list(stream_transactions(source))
