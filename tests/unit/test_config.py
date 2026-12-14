import pytest
from pydantic import ValidationError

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


def test_credentials_json_and_path_for_one_role_are_exclusive():
    with pytest.raises(ValidationError, match="not both"):
        Settings(_env_file=None, bq_reader_credentials="/k.json", bq_reader_credentials_json="{}")


def test_phase3_secrets_are_redactable():
    cfg = Settings(
        _env_file=None,
        github_token="github_pat_secret_value",
        bq_writer_credentials_json='{"private_key": "PEMSECRET"}',
        bq_reader_credentials_json='{"private_key": "OTHERSECRET"}',
    )
    secrets = cfg.secrets()
    assert "github_pat_secret_value" in secrets
    assert '{"private_key": "PEMSECRET"}' in secrets
    assert "PEMSECRET" in secrets and "OTHERSECRET" in secrets


@pytest.mark.parametrize(
    "method,variable",
    [
        ("require_executor", "RECON_BQ_WRITER_CREDENTIALS"),
        ("require_reporter", "RECON_GITHUB_TOKEN"),
        ("require_demo", "RECON_GEMINI_API_KEY"),
    ],
)
def test_phase3_requirements_name_only_missing_variables(method, variable):
    cfg = Settings(_env_file=None, pg_writer_dsn="postgresql://recon_writer:pw-value@h/db")
    with pytest.raises(ConfigError) as error:
        getattr(cfg, method)()
    assert variable in str(error.value)
    assert "pw-value" not in str(error.value)


def test_service_account_json_satisfies_the_warehouse_requirement():
    cfg = Settings(_env_file=None, bq_project="p", bq_reader_credentials_json="{}")
    assert cfg.require_warehouse_reader() is cfg


def test_github_repo_must_be_owner_slash_name():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, github_repo="not-a-repo")
