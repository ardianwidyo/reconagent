"""Build adapters from settings. Tests monkeypatch these factories."""

from dataclasses import dataclass

import typer

from reconagent.adapters.bigquery import BigQueryReader, BigQueryWriter, build_client
from reconagent.adapters.ports import (
    SourceReader,
    SourceWriter,
    TruthStore,
    WarehouseReader,
    WarehouseWriter,
)
from reconagent.adapters.postgres import PostgresReader, PostgresWriter
from reconagent.config import Settings, load_settings
from reconagent.log import configure_logging
from reconagent.truth.store import SqlTruthStore


@dataclass(frozen=True)
class Options:
    json_output: bool = False
    debug: bool = False


def options(ctx: typer.Context) -> Options:
    return ctx.obj or Options()


def settings() -> Settings:
    loaded = load_settings()
    configure_logging(loaded.secrets())
    return loaded


def source_writer(config: Settings) -> SourceWriter:
    config.require_source_writer()
    return PostgresWriter(config.pg_writer_dsn.get_secret_value())


def source_reader(config: Settings) -> SourceReader:
    config.require_source_reader()
    return PostgresReader(config.pg_reader_dsn.get_secret_value())


def truth_store(config: Settings) -> TruthStore:
    config.require_source_writer()
    writer = PostgresWriter(config.pg_writer_dsn.get_secret_value())
    return SqlTruthStore(writer.execute, "%s")


def warehouse_writer(config: Settings) -> WarehouseWriter:
    config.require_warehouse_writer()
    client = build_client(config.bq_project, config.bq_writer_credentials)
    return BigQueryWriter(client, config.bq_dataset, config.bq_max_scan_bytes)


def warehouse_reader(config: Settings) -> WarehouseReader:
    config.require_warehouse_reader()
    client = build_client(config.bq_project, config.bq_reader_credentials)
    return BigQueryReader(client, config.bq_dataset, config.bq_max_scan_bytes)
