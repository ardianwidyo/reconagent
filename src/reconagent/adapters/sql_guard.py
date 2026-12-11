"""Allow exactly one read-only SELECT over known tables. Phase 2 agents reuse this guard.

Everything is allowlisted: functions (many SELECT functions have side effects or read
files) and schemas (ground truth and system catalogs stay out of reach).
"""

from collections.abc import Collection

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from reconagent.errors import SqlGuardError

DEFAULT_SCHEMAS = ("pos", "recon_wh")
_FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
    exp.Into, exp.Command, exp.TruncateTable, exp.Grant, exp.Lock,
)
_ALLOWED_FUNCTIONS = (
    exp.And, exp.Or, exp.Case, exp.If, exp.Cast, exp.TryCast, exp.Coalesce,
    exp.Count, exp.Sum, exp.Min, exp.Max, exp.Avg, exp.Abs, exp.Round,
    exp.Date, exp.Extract,
)
# Comments and backticks are where parsers disagree about where a statement ends.
_COMMENT_MARKS = ("--", "/*")


def validate_select(sql: str, dialect: str, schemas: Collection[str] = DEFAULT_SCHEMAS) -> str:
    """Return `sql` unchanged if it is a safe single SELECT, otherwise raise SqlGuardError."""
    _check_text(sql, dialect)
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except SqlglotError as error:
        raise SqlGuardError(f"SQL could not be parsed: {error}") from error
    if len(statements) != 1:
        raise SqlGuardError("exactly one SQL statement is allowed")
    statement = statements[0]
    if not isinstance(statement, exp.Select):
        raise SqlGuardError(f"only SELECT is allowed, got {statement.key.upper()}")
    _check_nodes(statement)
    _check_tables(statement, schemas)
    return sql


def _check_text(sql: str, dialect: str) -> None:
    if any(mark in sql for mark in _COMMENT_MARKS):
        raise SqlGuardError("SQL comments are not allowed")
    if "`" in sql and dialect != "bigquery":
        raise SqlGuardError("backticks are not allowed")


def _check_nodes(statement: exp.Expression) -> None:
    for node in statement.walk():
        if isinstance(node, _FORBIDDEN):
            raise SqlGuardError("statement contains a write or DDL operation")
        if isinstance(node, exp.Func) and not isinstance(node, _ALLOWED_FUNCTIONS):
            name = node.name if isinstance(node, exp.Anonymous) else node.key
            raise SqlGuardError(f"function is not allowed: {name}")


def _check_tables(statement: exp.Expression, schemas: Collection[str]) -> None:
    ctes = {cte.alias_or_name for cte in statement.find_all(exp.CTE)}
    for table in statement.find_all(exp.Table):
        if not table.db and not table.catalog and table.name in ctes:
            continue
        if table.catalog or table.db not in schemas:
            raise SqlGuardError(f"table is not allowed: {table.sql()}")
