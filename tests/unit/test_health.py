"""Health checks used by the keepalive workflow (T072)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from typer.testing import CliRunner

from reconagent import health
from reconagent.adapters.demo_lock import MemoryDemoLock
from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.cli import context
from reconagent.cli.main import app
from reconagent.config import Settings
from reconagent.domain.scenario import GenerationConfig, ScenarioSpec
from reconagent.errors import SourceError
from reconagent.pipeline.service import generate_source, load_scenario

SECRET = "npg-very-secret-password"
CONFIGURED = dict(
    pg_reader_dsn=f"postgresql://recon_reader:{SECRET}@h/db",
    pg_writer_dsn=f"postgresql://recon_writer:{SECRET}@h/db",
    bq_project="p", bq_reader_credentials="r.json", bq_writer_credentials="w.json",
    gemini_api_key="g-key-value",
)
CONFIG = GenerationConfig(seed=42, days=2, min_txn_per_day=10, max_txn_per_day=12)


@pytest.fixture
def backend():
    db = DuckDbBackend()
    generate_source(CONFIG, db, force=True)
    load_scenario(ScenarioSpec(seed=42), db, db, db.truth)
    return db


def _patch(monkeypatch, db, lock=None, settings=None):
    config = settings or Settings(_env_file=None, **CONFIGURED)
    monkeypatch.setattr(context, "settings", lambda: config)
    monkeypatch.setattr(context, "source_reader", lambda _c: db)
    monkeypatch.setattr(context, "warehouse_reader", lambda _c: db)
    monkeypatch.setattr(context, "demo_lock_reader", lambda _c: lock or MemoryDemoLock())
    return config


def _failed(report):
    return {check.name for check in report.checks if not check.ok}


def test_everything_available_is_healthy(monkeypatch, backend):
    config = _patch(monkeypatch, backend)
    report = health.run_health_checks(config)
    assert report.healthy is True
    assert [c.name for c in report.checks] == [
        "config", "postgres", "stg_pos_transactions", "fact_sales_daily", "demo_lock",
    ]


def test_a_missing_or_empty_table_is_named(monkeypatch, backend):
    config = _patch(monkeypatch, backend)
    backend.replace_table("fact_sales_daily", [])
    backend._execute("DROP TABLE recon_wh.stg_pos_transactions")
    report = health.run_health_checks(config)
    assert report.healthy is False
    assert _failed(report) == {"stg_pos_transactions", "fact_sales_daily"}


def test_unreachable_postgres_is_reported_without_secrets(monkeypatch, backend):
    config = _patch(monkeypatch, backend)

    def _down(_config):
        raise SourceError(f"could not connect: postgresql://recon_reader:{SECRET}@h/db")

    monkeypatch.setattr(context, "source_reader", _down)
    report = health.run_health_checks(config)
    assert _failed(report) == {"postgres"}
    assert SECRET not in report.model_dump_json()


def test_missing_configuration_names_the_variables(monkeypatch, backend):
    config = _patch(monkeypatch, backend, settings=Settings(_env_file=None))
    report = health.run_health_checks(config)
    detail = report.checks[0].detail
    assert report.healthy is False and "RECON_BQ_PROJECT" in detail


def test_a_lock_left_past_its_expiry_is_flagged(monkeypatch, backend):
    lock = MemoryDemoLock()
    lock.acquire("run", datetime.now(UTC) - timedelta(hours=1), 60)
    report = health.run_health_checks(_patch(monkeypatch, backend, lock=lock))
    assert _failed(report) == {"demo_lock"}


def test_cli_exit_code_follows_health(monkeypatch, backend):
    _patch(monkeypatch, backend)
    good = CliRunner().invoke(app, ["--json", "health"])
    assert good.exit_code == 0 and json.loads(good.stdout)["healthy"] is True
    backend.replace_table("fact_sales_daily", [])
    bad = CliRunner().invoke(app, ["health"])
    assert bad.exit_code == 1 and "FAIL fact_sales_daily" in bad.stdout


def test_health_needs_no_write_credential_and_no_model_key(monkeypatch, backend):
    readers = {k: CONFIGURED[k] for k in ("pg_reader_dsn", "bq_project", "bq_reader_credentials")}
    config = _patch(monkeypatch, backend, settings=Settings(_env_file=None, **readers))
    assert health.run_health_checks(config).healthy is True
