"""Storage, LLM, state store, and tracing protocols."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from reconagent.domain.master import Outlet, Product
from reconagent.domain.runs import RunHead, RunRecord, StepRecord
from reconagent.domain.scenario import ScenarioRecord
from reconagent.domain.transactions import GenerationMeta, SourceTransaction

Row = dict[str, Any]


@dataclass(frozen=True)
class LLMResponse:
    """Raw structured response and token accounting returned by an LLMClient."""

    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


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

    def dry_run(self, sql: str) -> int: ...


class WarehouseWriter(WarehouseReader, Protocol):
    def replace_table(self, table: str, rows: Sequence[Row]) -> None: ...

    def execute_ctas(self, sql: str) -> None: ...

    def append_rows(self, table: str, rows: Sequence[Row]) -> int: ...


class TruthStore(Protocol):
    def save(self, record: ScenarioRecord) -> None: ...

    def get(self, scenario_id: str) -> ScenarioRecord | None: ...


class LLMClient(Protocol):
    def generate_json(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[Any],
        timeout_seconds: float,
    ) -> LLMResponse: ...


class RunStore(Protocol):
    def save_run(self, record: RunRecord, snapshot: dict[str, Any]) -> None: ...

    def save_step(self, step: StepRecord) -> None: ...

    def get_run(self, run_id: str) -> tuple[RunRecord, dict[str, Any]] | None: ...

    def list_runs(self, limit: int = 20) -> list[RunRecord]:
        """Full records, several megabytes each: keep `limit` small."""
        ...

    def list_demo_heads(self, limit: int) -> list[RunHead]:
        """The newest demo runs without their snapshots."""
        ...

    def transition(
        self,
        run_id: str,
        expected_status: str,
        new_record: RunRecord,
        snapshot: dict[str, Any],
        *,
        expected_report_attempts: int | None = None,
    ) -> RunRecord: ...

    def count_demo_runs(self, since: datetime) -> tuple[int, datetime | None]: ...


class Tracer(Protocol):
    def start_trace(self, run_id: str, metadata: dict[str, Any]) -> tuple[str, str | None]: ...

    def resume_trace(self, trace_id: str, trace_url: str | None) -> None: ...

    def log_span(self, name: str, metadata: dict[str, Any]) -> None: ...

    def log_generation(self, name: str, metadata: dict[str, Any]) -> None: ...

    def finish_trace(self, status: str, metadata: dict[str, Any]) -> None: ...
