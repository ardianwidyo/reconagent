import pytest

from reconagent.adapters.bigquery import BigQueryReader, BigQueryWriter
from reconagent.adapters.postgres import PostgresReader, PostgresWriter
from reconagent.cli import context
from reconagent.config import Settings, load_settings
from reconagent.errors import ConfigError, WarehouseError

FULL = dict(
    pg_writer_dsn="postgresql://recon_writer:a@h/db",
    pg_reader_dsn="postgresql://recon_reader:b@h/db",
    bq_project="demo",
    bq_writer_credentials="w.json",
    bq_reader_credentials="r.json",
)


def test_factories_build_the_matching_adapters(monkeypatch):
    monkeypatch.setattr(context, "build_client", lambda project, path, json: object())
    config = Settings(_env_file=None, **FULL)
    assert isinstance(context.source_writer(config), PostgresWriter)
    assert type(context.source_reader(config)) is PostgresReader
    assert isinstance(context.warehouse_writer(config), BigQueryWriter)
    assert type(context.warehouse_reader(config)) is BigQueryReader
    assert context.truth_store(config) is not None


def test_unreadable_key_file_is_reported_without_its_path():
    with pytest.raises(WarehouseError) as error:
        context.build_client("demo", "/nowhere/loader.service-account.json")
    assert "nowhere" not in str(error.value)


def test_invalid_environment_value_is_a_config_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RECON_BQ_DATASET", "x; DROP TABLE y")
    with pytest.raises(ConfigError, match="RECON_BQ_DATASET"):
        load_settings()
