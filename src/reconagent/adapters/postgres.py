"""Postgres (Neon) source adapter. Reader and writer use separate DSNs."""

import time
from collections.abc import Callable, Sequence
from typing import Any

import psycopg
from psycopg.rows import dict_row

from reconagent.adapters.ports import Row
from reconagent.adapters.retry import call_with_retry
from reconagent.adapters.sql_guard import validate_select
from reconagent.domain.master import Outlet, Product
from reconagent.domain.transactions import GenerationMeta, SourceTransaction
from reconagent.errors import SourceError

_PERMANENT_SQLSTATE_CLASSES = ("28", "3D", "42")
TRANSACTION_COLUMNS = (
    "transaction_id", "outlet_code", "pos_outlet_code", "product_code",
    "txn_ts", "liters", "price_per_liter", "amount",
)


def _is_transient(error: Exception) -> bool:
    if not isinstance(error, psycopg.OperationalError):
        return False
    return not (error.sqlstate or "").startswith(_PERMANENT_SQLSTATE_CLASSES)


class PostgresReader:
    dialect = "postgres"

    def __init__(
        self,
        dsn: str,
        connect: Callable[..., Any] = psycopg.connect,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._dsn = dsn
        self._connect = connect
        self._sleep = sleep

    def _run(self, work: Callable[[Any], Any]) -> Any:
        def attempt() -> Any:
            # One transaction per operation: committed on success, rolled back on error.
            with self._connect(self._dsn) as connection:
                return work(connection)

        try:
            return call_with_retry(attempt, _is_transient, self._sleep)
        except psycopg.Error as error:
            raise SourceError(f"source side: {error}") from error

    def query(self, sql: str) -> list[Row]:
        validate_select(sql, self.dialect, schemas=("pos",))

        def work(connection: Any) -> list[Row]:
            connection.read_only = True
            with connection.cursor(row_factory=dict_row) as cursor:
                return cursor.execute(sql, prepare=True).fetchall()

        return self._run(work)


class PostgresWriter(PostgresReader):
    def execute(self, sql: str, params: Sequence[Any] = ()) -> list[tuple]:
        """Parameterised statement used by the truth store."""

        def work(connection: Any) -> list[tuple]:
            cursor = connection.execute(sql, params)
            return cursor.fetchall() if cursor.description else []

        return self._run(work)

    def replace_source(
        self,
        outlets: Sequence[Outlet],
        products: Sequence[Product],
        transactions: Sequence[SourceTransaction],
        meta: GenerationMeta,
    ) -> None:
        def work(connection: Any) -> None:
            with connection.cursor() as cursor:
                cursor.execute(
                    "TRUNCATE pos.pos_transactions, pos.outlet, pos.product, pos.generation_meta"
                )
                _copy(cursor, "pos.outlet", ("outlet_code", "legacy_code", "name", "region"),
                      outlets)
                _copy(cursor, "pos.product", ("product_code", "name", "price_per_liter"),
                      products)
                _copy(cursor, "pos.pos_transactions", TRANSACTION_COLUMNS, transactions)
                _copy(cursor, "pos.generation_meta",
                      ("seed", "start_date", "days", "row_count", "checksum"), [meta])

        self._run(work)


def _copy(cursor: Any, table: str, columns: tuple[str, ...], items: Sequence[Any]) -> None:
    # Table and column names are module constants, never user input.
    with cursor.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as copy:
        for item in items:
            copy.write_row([getattr(item, column) for column in columns])
