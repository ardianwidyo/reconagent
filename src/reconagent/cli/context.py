"""Build adapters from settings. Tests monkeypatch these factories."""

from dataclasses import dataclass

import typer

from reconagent.adapters.bigquery import BigQueryReader, BigQueryWriter, build_client
from reconagent.adapters.gemini import GeminiLLMClient
from reconagent.adapters.langfuse_tracer import build_tracer
from reconagent.adapters.ports import (
    LLMClient,
    RunStore,
    SourceReader,
    SourceWriter,
    Tracer,
    TruthStore,
    WarehouseReader,
    WarehouseWriter,
)
from reconagent.adapters.postgres import PostgresReader, PostgresWriter
from reconagent.adapters.run_store import PostgresRunStore
from reconagent.agents.service import AgentDependencies
from reconagent.config import Settings, load_settings
from reconagent.domain.agents import BudgetConfig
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


def run_store(config: Settings) -> RunStore:
    config.require_source_writer()
    return PostgresRunStore(config.pg_writer_dsn.get_secret_value())


def llm_client(config: Settings) -> LLMClient:
    config.require_agents()
    return GeminiLLMClient(config.gemini_api_key.get_secret_value())


def tracer(config: Settings) -> Tracer:
    secret = config.langfuse_secret_key.get_secret_value() if config.langfuse_secret_key else None
    return build_tracer(config.langfuse_public_key, secret, config.langfuse_host)


def agent_dependencies(config: Settings) -> AgentDependencies:
    config.require_agents()
    return AgentDependencies(
        source=source_reader(config),
        warehouse=warehouse_reader(config),
        llm=llm_client(config),
        store=run_store(config),
        tracer=tracer(config),
        primary_model=config.gemini_model,
        fallback_model=config.gemini_fallback_model,
        budget=BudgetConfig(
            max_llm_calls=config.max_llm_calls,
            max_total_tokens=config.max_tokens_per_run,
            max_duration_seconds=config.max_run_seconds,
        ),
    )
