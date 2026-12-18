"""BigQuery adapter: every query is dry-run and byte-capped; writes use load jobs and CTAS."""

import json
import tempfile
import time
from collections.abc import Callable, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import sqlglot
from google.api_core import exceptions as gexc
from google.cloud import bigquery
from sqlglot import exp

from reconagent.adapters.bq_schema import TABLE_SCHEMAS
from reconagent.adapters.ports import Row
from reconagent.adapters.retry import call_with_retry
from reconagent.adapters.sql_guard import validate_select
from reconagent.errors import WarehouseError

_TRANSIENT = (
    gexc.TooManyRequests, gexc.InternalServerError, gexc.BadGateway,
    gexc.ServiceUnavailable, gexc.GatewayTimeout, TimeoutError, ConnectionError,
)


def _is_transient(error: Exception) -> bool:
    return isinstance(error, _TRANSIENT)


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _write_ndjson(destination: Any, rows: Sequence[Row]) -> None:
    for row in rows:
        line = json.dumps({key: _json_value(value) for key, value in row.items()},
                          ensure_ascii=False)
        destination.write(line.encode("utf-8") + b"\n")


def build_client(
    project: str, credentials_path: str | None, credentials_json: str | None = None
) -> bigquery.Client:
    """Key file locally; the document itself on hosts that only offer env secrets."""
    try:
        if credentials_json:
            info = json.loads(credentials_json)
            return bigquery.Client.from_service_account_info(info, project=project)
        return bigquery.Client.from_service_account_json(credentials_path, project=project)
    except (OSError, ValueError) as error:
        kind = type(error).__name__
        raise WarehouseError(f"warehouse side: cannot load credentials ({kind})") from error


class BigQueryReader:
    dialect = "bigquery"

    def __init__(
        self,
        client: Any,
        dataset: str,
        max_scan_bytes: int,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._max_bytes = max_scan_bytes
        self._sleep = sleep
        self.dataset = dataset
        self.scanned_bytes = 0

    def query(self, sql: str) -> list[Row]:
        validate_select(sql, self.dialect, schemas=(self.dataset,))
        return self._guarded(lambda: self._run(sql))

    def dry_run(self, sql: str) -> int:
        validate_select(sql, self.dialect, schemas=(self.dataset,))
        return self._guarded(lambda: self._check_cost(sql))

    def _guarded(self, operation: Callable[[], Any]) -> Any:
        try:
            return call_with_retry(operation, _is_transient, self._sleep)
        except WarehouseError:
            raise
        except Exception as error:
            raise WarehouseError(f"warehouse side: {error}") from error

    def _check_cost(self, sql: str) -> int:
        config = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
        estimate = self._client.query(sql, job_config=config).total_bytes_processed or 0
        if estimate > self._max_bytes:
            raise WarehouseError(
                f"warehouse side: query would scan {estimate} bytes, limit is {self._max_bytes}"
            )
        self.scanned_bytes += estimate
        return int(estimate)

    def _run(self, sql: str, **options: Any) -> list[Row]:
        self._check_cost(sql)
        config = bigquery.QueryJobConfig(maximum_bytes_billed=self._max_bytes, **options)
        return [dict(row) for row in self._client.query(sql, job_config=config).result()]


class BigQueryWriter(BigQueryReader):
    def replace_table(self, table: str, rows: Sequence[Row]) -> None:
        self._load(table, rows, "WRITE_TRUNCATE")

    def append_rows(self, table: str, rows: Sequence[Row]) -> int:
        if rows:
            self._load(table, rows, "WRITE_APPEND")
        return len(rows)

    def _load(self, table: str, rows: Sequence[Row], disposition: str) -> None:
        config = bigquery.LoadJobConfig(
            write_disposition=disposition,
            source_format="NEWLINE_DELIMITED_JSON",
            schema=[bigquery.SchemaField(name, kind) for name, kind in TABLE_SCHEMAS[table]],
        )
        target = f"{self.dataset}.{table}"
        job_id = f"recon-{uuid4().hex}"
        # Rows go to a temporary file one at a time: building the whole payload (a list of
        # dicts plus one large string) used to triple the memory of a staging load.
        with tempfile.TemporaryFile() as ndjson:
            _write_ndjson(ndjson, rows)
            self._guarded(lambda: self._run_load(ndjson, target, config, job_id))

    def _run_load(
        self, ndjson: Any, target: str, config: bigquery.LoadJobConfig, job_id: str
    ) -> None:
        try:
            job = self._client.load_table_from_file(
                ndjson, target, rewind=True, job_config=config, job_id=job_id
            )
        except gexc.Conflict:
            job = self._client.get_job(job_id)
        job.result()

    def execute_ddl(self, statement: str) -> None:
        """Schema setup only (`recon db init`); still dry-run and byte-capped."""
        try:
            self._guarded(lambda: self._run(statement))
        except WarehouseError as error:
            if isinstance(error.__cause__, gexc.NotFound):
                raise WarehouseError(
                    f"warehouse side: dataset '{self.dataset}' not found; "
                    "create it first (see quickstart.md)"
                ) from error
            raise

    def execute_ctas(self, sql: str) -> None:
        """Run `CREATE OR REPLACE TABLE ... AS SELECT`, or use a destination if DDL is refused."""
        try:
            self._guarded(lambda: self._run(sql))
        except WarehouseError as error:
            if not isinstance(error.__cause__, (gexc.BadRequest, gexc.Forbidden)):
                raise
            self._ctas_via_destination(sql)

    def _ctas_via_destination(self, sql: str) -> None:
        statement = sqlglot.parse_one(sql, read=self.dialect)
        if not isinstance(statement, exp.Create):
            raise WarehouseError("warehouse side: only CREATE TABLE AS SELECT is supported")
        target = statement.this.sql(dialect=self.dialect).replace("`", "")
        select = statement.expression.sql(dialect=self.dialect)
        destination = f"{self._client_project()}.{target}"
        self._guarded(
            lambda: self._run(
                select, destination=destination, write_disposition="WRITE_TRUNCATE"
            )
        )

    def _client_project(self) -> str:
        return getattr(self._client, "project", "project")
