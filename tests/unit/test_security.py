"""Regression tests for the security review findings."""

import io

import pytest

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.sql_guard import validate_select
from reconagent.cli import db
from reconagent.config import Settings
from reconagent.errors import ConfigError, SqlGuardError
from reconagent.log import configure_logging, redact


@pytest.mark.parametrize(
    ("sql", "dialect"),
    [
        ("SELECT pg_terminate_backend(1)", "postgres"),
        ("SELECT set_config('a.b', 'c', false)", "postgres"),
        ("SELECT pg_sleep(1000000)", "postgres"),
        ("SELECT nextval('s')", "postgres"),
        ("SELECT dblink_exec('x', 'DELETE FROM t')", "postgres"),
        ("SELECT lo_export(1, '/tmp/x')", "postgres"),
        ("SELECT pg_read_file('/etc/passwd')", "postgres"),
        ("SELECT query_to_xml('SELECT 1', true, true, '')", "postgres"),
        ("SELECT * FROM EXTERNAL_QUERY('conn', 'DELETE FROM t')", "bigquery"),
        ("SELECT * FROM `region-us`.INFORMATION_SCHEMA.JOBS", "bigquery"),
        ("SELECT * FROM read_text('.env')", "duckdb"),
        ("SELECT getenv('HOME')", "duckdb"),
        ("SELECT * FROM '.env'", "duckdb"),
        ("SELECT * FROM truth.scenario", "postgres"),
        ("SELECT * FROM pg_catalog.pg_authid", "postgres"),
        ("SELECT * FROM pg_authid", "postgres"),
        ("SELECT * FROM other_project.recon_wh.load_meta", "bigquery"),
        ("SELECT 1 AS `--\\`; DELETE FROM t", "duckdb"),
        ("SELECT 1 /* hidden */", "postgres"),
    ],
)
def test_dangerous_selects_are_rejected(sql, dialect):
    with pytest.raises(SqlGuardError):
        validate_select(sql, dialect)


def test_cte_names_and_the_configured_dataset_are_allowed():
    validate_select("WITH a AS (SELECT 1 AS x) SELECT x FROM a", "postgres")
    validate_select("SELECT * FROM other_ds.load_meta", "bigquery", schemas=("other_ds",))


def test_duckdb_backend_cannot_be_used_to_delete():
    backend = DuckDbBackend()
    backend.replace_table("load_meta", [{"scenario_id": "scn_1", "source_checksum": "x",
                                         "loaded_at": None}])
    with pytest.raises(SqlGuardError):
        backend.query("SELECT 1 AS `--\\`; DELETE FROM recon_wh.load_meta")
    assert len(backend.query("SELECT * FROM recon_wh.load_meta")) == 1


def test_passwords_are_registered_as_secrets():
    config = Settings(_env_file=None, pg_writer_dsn="postgresql://u:s3cret%zz@host/db")
    assert "s3cret%zz" in config.secrets()
    assert "s3cret" not in redact('invalid percent-encoded token: "s3cret%zz"', config.secrets())


def test_quoted_password_with_spaces_and_json_characters_is_redacted():
    assert "two words" not in redact("password='two words' host=x", ())
    stream = io.StringIO()
    configure_logging(('pa"ss\\word',), stream=stream).error('failed: pa"ss\\word')
    assert "word" not in stream.getvalue()


def test_unparseable_dsn_gives_a_fixed_message():
    config = Settings(_env_file=None, pg_writer_dsn="host=x password='unterminated",
                      pg_reader_dsn="postgresql://recon_reader:b@h/db")
    with pytest.raises(ConfigError) as error:
        db.role_credentials(config)
    assert "unterminated" not in str(error.value)


class Result:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


@pytest.mark.parametrize("row", [(True, False, 0), (False, True, 0), (False, False, 1)])
def test_db_init_refuses_an_over_privileged_reader(row):
    class Connection:
        def execute(self, statement, params=None):
            return Result(row)

    with pytest.raises(ConfigError, match="recon_reader"):
        db.verify_reader(Connection())


def test_reader_role_is_read_only_and_time_limited():
    script = db._ddl("postgres.sql")
    assert "ALTER ROLE recon_reader SET default_transaction_read_only = on" in script
    assert "ALTER ROLE recon_reader SET statement_timeout" in script
    assert "REVOKE TEMPORARY ON DATABASE" in script
