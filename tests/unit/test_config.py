import pytest

from reconagent.config import Settings
from reconagent.errors import ConfigError


def make(**kwargs) -> Settings:
    return Settings(_env_file=None, **kwargs)


def test_reads_recon_variables_from_env(monkeypatch):
    monkeypatch.setenv("RECON_BQ_PROJECT", "demo-project")
    assert make().bq_project == "demo-project"


def test_defaults_for_dataset_and_scan_limit(monkeypatch):
    monkeypatch.delenv("RECON_BQ_DATASET", raising=False)
    monkeypatch.delenv("RECON_BQ_MAX_SCAN_BYTES", raising=False)
    settings = make()
    assert settings.bq_dataset == "recon_wh"
    assert settings.bq_max_scan_bytes == 100_000_000


@pytest.mark.parametrize(
    ("method", "variable"),
    [
        ("require_source_writer", "RECON_PG_WRITER_DSN"),
        ("require_source_reader", "RECON_PG_READER_DSN"),
        ("require_warehouse_writer", "RECON_BQ_WRITER_CREDENTIALS"),
        ("require_warehouse_reader", "RECON_BQ_READER_CREDENTIALS"),
        ("require_db_init", "RECON_PG_ADMIN_DSN"),
    ],
)
def test_missing_variable_is_named_in_error(monkeypatch, method, variable):
    for key in ("PG_ADMIN_DSN", "PG_WRITER_DSN", "PG_READER_DSN", "BQ_PROJECT",
                "BQ_WRITER_CREDENTIALS", "BQ_READER_CREDENTIALS"):
        monkeypatch.delenv(f"RECON_{key}", raising=False)
    with pytest.raises(ConfigError, match=variable):
        getattr(make(), method)()


def test_secrets_are_not_shown_in_repr():
    settings = make(pg_writer_dsn="postgresql://recon_writer:hunter2@host/db")
    assert "hunter2" not in repr(settings)
