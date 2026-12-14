import pytest
from google.api_core import exceptions as gexc

from reconagent.adapters.bigquery import BigQueryWriter
from reconagent.cli import db
from reconagent.config import Settings
from reconagent.errors import ConfigError, WarehouseError


def settings(writer="recon_writer", reader="recon_reader"):
    return Settings(
        _env_file=None,
        pg_writer_dsn=f"postgresql://{writer}:w-secret@host/db",
        pg_reader_dsn=f"postgresql://{reader}:r-secret@host/db",
    )


def test_role_passwords_come_from_the_dsns():
    assert db.role_credentials(settings()) == [
        ("recon_writer", "w-secret"), ("recon_reader", "r-secret")
    ]


def test_wrong_role_name_is_rejected_without_leaking_the_password():
    with pytest.raises(ConfigError, match="recon_reader") as error:
        db.role_credentials(settings(reader="owner"))
    assert "r-secret" not in str(error.value)


class Found:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class Connection:
    def __init__(self, existing):
        self.existing, self.statements = existing, []

    def execute(self, statement, params=None):
        self.statements.append(statement)
        return Found((1,) if params and params[0] in self.existing else None)


def test_only_missing_roles_are_created():
    connection = Connection(existing={"recon_writer"})
    db.init_postgres(connection, [("recon_writer", "a"), ("recon_reader", "b")])
    created = [s for s in connection.statements if not isinstance(s, str)]
    assert len(created) == 1
    assert "CREATE SCHEMA IF NOT EXISTS truth" in connection.statements[-1]
    assert "GRANT USAGE ON SCHEMA truth TO recon_writer;" in connection.statements[-1]
    assert "ON SCHEMA truth TO recon_reader" not in connection.statements[-1]


class Writer:
    dataset = "recon_wh"

    def __init__(self):
        self.statements = []

    def execute_ddl(self, statement):
        self.statements.append(statement)


def test_warehouse_tables_are_created_in_the_configured_dataset():
    writer = Writer()
    db.init_warehouse(writer)
    assert len(writer.statements) == 3
    assert all("`recon_wh." in s for s in writer.statements)


class MissingDatasetClient:
    def query(self, sql, job_config=None):
        raise gexc.NotFound("dataset")


def test_missing_dataset_has_a_helpful_message():
    writer = BigQueryWriter(MissingDatasetClient(), "recon_wh", 1000, sleep=lambda _: None)
    with pytest.raises(WarehouseError, match="create it first"):
        writer.execute_ddl("CREATE TABLE IF NOT EXISTS `recon_wh.x` (a INT64)")


def test_postgres_script_is_safe_to_run_twice():
    script = db._ddl("postgres.sql")
    for line in script.splitlines():
        if line.startswith("CREATE TABLE") or line.startswith("CREATE INDEX"):
            assert "IF NOT EXISTS" in line, line
        if "ADD COLUMN" in line:
            assert "ADD COLUMN IF NOT EXISTS" in line, line
    for name in [w.split()[0] for w in script.split("ADD CONSTRAINT ")[1:]]:
        assert f"DROP CONSTRAINT IF EXISTS {name};" in script, name
    assert "ON CONFLICT (id) DO NOTHING" in script
    assert script.index("recon.demo_lock (") < script.index("ON ALL TABLES IN SCHEMA recon")
