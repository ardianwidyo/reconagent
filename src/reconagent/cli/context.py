"""Build adapters from settings. Tests monkeypatch these factories."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import typer
from pydantic import SecretStr

from reconagent.adapters.bigquery import BigQueryReader, BigQueryWriter, build_client
from reconagent.adapters.demo_lock import DemoLockStore, PostgresDemoLock
from reconagent.adapters.gemini import GeminiLLMClient
from reconagent.adapters.github_issues import GitHubIssues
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
from reconagent.bench.runner import BenchDependencies
from reconagent.config import Settings, load_settings
from reconagent.demo.service import DemoDependencies
from reconagent.domain.agents import BudgetConfig
from reconagent.domain.demo import LockOperation
from reconagent.executor.service import ExecutorDependencies
from reconagent.log import configure_logging
from reconagent.reporter.service import ReporterDependencies
from reconagent.truth.store import SqlTruthStore


@dataclass(frozen=True)
class Options:
    json_output: bool = False
    debug: bool = False


def options(ctx: typer.Context) -> Options:
    return ctx.obj or Options()


def _secret(value: SecretStr | None) -> str | None:
    return value.get_secret_value() if value else None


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
    client = build_client(
        config.bq_project, config.bq_writer_credentials, _secret(config.bq_writer_credentials_json)
    )
    return BigQueryWriter(client, config.bq_dataset, config.bq_max_scan_bytes)


def warehouse_reader(config: Settings) -> WarehouseReader:
    config.require_warehouse_reader()
    client = build_client(
        config.bq_project, config.bq_reader_credentials, _secret(config.bq_reader_credentials_json)
    )
    return BigQueryReader(client, config.bq_dataset, config.bq_max_scan_bytes)


def run_store(config: Settings) -> RunStore:
    config.require_source_writer()
    return PostgresRunStore(config.pg_writer_dsn.get_secret_value())


def llm_client(config: Settings) -> LLMClient:
    config.require_agents()
    return GeminiLLMClient(config.gemini_api_key.get_secret_value())


def tracer(config: Settings) -> Tracer:
    secret = config.langfuse_secret_key.get_secret_value() if config.langfuse_secret_key else None
    return build_tracer(
        config.langfuse_public_key, secret, config.langfuse_host, config.langfuse_project_id
    )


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


def executor_dependencies(config: Settings) -> ExecutorDependencies:
    """Corrections: the only path on which approved SQL gets a warehouse writer."""
    config.require_executor()
    return ExecutorDependencies(
        source=source_reader(config),
        reader=warehouse_reader(config),
        writer=warehouse_writer(config),
        store=run_store(config),
        tracer=tracer(config),
        secrets=config.secrets(),
    )


def github_issues(config: Settings) -> GitHubIssues | None:
    """None when the Reporter is not configured; tickets are then marked skipped."""
    if not (config.github_token and config.github_repo):
        return None
    return GitHubIssues(repo=config.github_repo, token=config.github_token.get_secret_value())


def reporter_dependencies(config: Settings) -> ReporterDependencies:
    return ReporterDependencies(
        store=run_store(config),
        tracer=tracer(config),
        issues=github_issues(config),
        secrets=config.secrets(),
    )


def bench_dependencies(config: Settings) -> BenchDependencies:
    config.require_agents()
    config.require_executor()
    return BenchDependencies(
        source_writer=source_writer(config),
        warehouse_writer=warehouse_writer(config),
        truth=truth_store(config),
        agents=lambda _cause, _scenario_id: agent_dependencies(config),
        executor=executor_dependencies(config),
        secrets=config.secrets(),
    )


def demo_lock(config: Settings) -> DemoLockStore:
    config.require_source_writer()
    return PostgresDemoLock(config.pg_writer_dsn.get_secret_value())


@contextmanager
def hold_demo_lock(
    config: Settings,
    operation: LockOperation,
    *,
    run_id: str | None = None,
) -> Iterator[None]:
    """Acquire the shared demo lock for a mutating CLI command and always release it."""
    lock_store = demo_lock(config)
    held = lock_store.acquire(
        operation, datetime.now(UTC), config.demo_lock_seconds, run_id=run_id
    )
    try:
        yield
    finally:
        lock_store.release(held.holder)


def demo_lock_reader(config: Settings) -> DemoLockStore:
    """The lock seen through the read-only role; only its queries will work."""
    config.require_source_reader()
    return PostgresDemoLock(config.pg_reader_dsn.get_secret_value())


def demo_dependencies(config: Settings) -> DemoDependencies:
    """The demo page loads scenarios, so it holds a warehouse writer besides the agents."""
    config.require_demo()
    return DemoDependencies(
        agents=agent_dependencies(config),
        warehouse_writer=warehouse_writer(config),
        truth=truth_store(config),
        secrets=config.secrets(),
        issues=github_issues(config),
        lock=demo_lock(config),
        runs_per_hour=config.demo_runs_per_hour,
        runs_per_day=config.demo_runs_per_day,
        loads_per_hour=config.demo_loads_per_hour,
        lock_seconds=config.demo_lock_seconds,
    )
