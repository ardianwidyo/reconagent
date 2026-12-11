"""Storage protocols. Real adapters and the DuckDB test backend implement these."""

from collections.abc import Sequence
from typing import Any, Protocol

from reconagent.domain.master import Outlet, Product
from reconagent.domain.scenario import ScenarioRecord
from reconagent.domain.transactions import GenerationMeta, SourceTransaction

Row = dict[str, Any]


class SourceReader(Protocol):
    dialect: str

    def query(self, sql: str) -> list[Row]: ...


class SourceWriter(SourceReader, Protocol):
    def replace_source(
        self,
        outlets: Sequence[Outlet],
        products: Sequence[Product],
        transactions: Sequence[SourceTransaction],
        meta: GenerationMeta,
    ) -> None: ...


class WarehouseReader(Protocol):
    dialect: str
    dataset: str
    scanned_bytes: int

    def query(self, sql: str) -> list[Row]: ...


class WarehouseWriter(WarehouseReader, Protocol):
    def replace_table(self, table: str, rows: Sequence[Row]) -> None: ...

    def execute_ctas(self, sql: str) -> None: ...


class TruthStore(Protocol):
    def save(self, record: ScenarioRecord) -> None: ...

    def get(self, scenario_id: str) -> ScenarioRecord | None: ...
