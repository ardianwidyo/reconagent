"""`recon db init`: create schemas, roles and warehouse tables (idempotent)."""

from importlib import resources
from typing import Any

import psycopg
import typer
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from reconagent.adapters.bigquery import BigQueryWriter, build_client
from reconagent.cli.context import settings
from reconagent.cli.output import emit, guarded
from reconagent.config import Settings
from reconagent.errors import ConfigError, SourceError

app = typer.Typer(no_args_is_help=True, help="Database setup.")
_ROLES = (("recon_writer", "pg_writer_dsn"), ("recon_reader", "pg_reader_dsn"))


def _ddl(name: str) -> str:
    return resources.files("reconagent.adapters").joinpath("ddl", name).read_text("utf-8")


def role_credentials(config: Settings) -> list[tuple[str, str]]:
    """Role passwords come from the writer and reader DSNs the operator chose."""
    credentials = []
    for role, field in _ROLES:
        try:
            parts = conninfo_to_dict(getattr(config, field).get_secret_value())
        except psycopg.Error:
            # The parser quotes the offending text, which may be the password.
            raise ConfigError(f"RECON_{field.upper()} is not a valid connection string") from None
        if parts.get("user") != role or not parts.get("password"):
            raise ConfigError(f"RECON_{field.upper()} must use user {role} with a password")
        credentials.append((role, str(parts["password"])))
    return credentials


def init_postgres(connection: Any, credentials: list[tuple[str, str]]) -> None:
    for role, password in credentials:
        found = connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
        if found.fetchone() is None:
            statement = sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}")
            connection.execute(statement.format(sql.Identifier(role), sql.Literal(password)))
    connection.execute(_ddl("postgres.sql"))


def verify_reader(connection: Any) -> None:
    """An existing role may carry more rights than intended (e.g. made in a cloud console)."""
    row = connection.execute(
        "SELECT r.rolsuper, has_schema_privilege(r.oid, 'truth', 'USAGE'), "
        "(SELECT count(*) FROM pg_auth_members m WHERE m.member = r.oid) "
        "FROM pg_roles r WHERE r.rolname = %s",
        ("recon_reader",),
    ).fetchone()
    is_superuser, sees_truth, memberships = row
    if is_superuser or sees_truth or memberships:
        raise ConfigError(
            "role recon_reader has too many rights (superuser, access to schema truth, or "
            "member of another role); drop it and run `recon db init` again"
        )


def init_warehouse(writer: BigQueryWriter) -> None:
    script = _ddl("bigquery.sql").replace("{dataset}", writer.dataset)
    for statement in filter(str.strip, script.split(";")):
        writer.execute_ddl(statement.strip())


@app.command()
@guarded
def init(ctx: typer.Context) -> None:
    """Create Postgres schemas and roles, and BigQuery tables."""
    config = settings().require_db_init()
    credentials = role_credentials(config)
    try:
        with psycopg.connect(config.pg_admin_dsn.get_secret_value()) as connection:
            init_postgres(connection, credentials)
            verify_reader(connection)
    except psycopg.Error as error:
        raise SourceError(f"source side: {error}") from error
    document = config.bq_writer_credentials_json
    client = build_client(
        config.bq_project,
        config.bq_writer_credentials,
        document.get_secret_value() if document else None,
    )
    init_warehouse(BigQueryWriter(client, config.bq_dataset, config.bq_max_scan_bytes))
    emit(ctx, {"initialised": True}, "Database objects are ready.")
