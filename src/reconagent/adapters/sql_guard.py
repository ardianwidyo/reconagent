"""Allow exactly one read-only SELECT or staging-only CTAS. Phase 2 agents reuse this guard.

Everything is allowlisted: functions (many SELECT functions have side effects or read
files) and schemas (ground truth and system catalogs stay out of reach).
"""

from collections.abc import Collection

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from reconagent.errors import SqlGuardError

DEFAULT_SCHEMAS = ("pos", "recon_wh")
STAGING_TABLE_NAME = "stg_pos_transactions"
_FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
    exp.Into, exp.Command, exp.TruncateTable, exp.Grant, exp.Lock,
)
_ALLOWED_FUNCTIONS = (
    exp.And, exp.Or, exp.Case, exp.If, exp.Cast, exp.TryCast, exp.Coalesce,
    exp.Count, exp.Sum, exp.Min, exp.Max, exp.Avg, exp.Abs, exp.Round,
    exp.Date, exp.Extract, exp.RowNumber, exp.AtTimeZone, exp.DateAdd, exp.DateSub,
    exp.Timestamp, exp.StrToDate, exp.Concat,
    # Pure date arithmetic and the current date: no file, network or write side effects.
    exp.TsOrDsToDatetime, exp.DatetimeAdd, exp.TimestampAdd, exp.CurrentDate,
    exp.Datetime, exp.DatetimeSub, exp.TimestampSub, exp.DatetimeTrunc, exp.TsOrDsToTime,
)
# Comments and backticks are where parsers disagree about where a statement ends.
_COMMENT_MARKS = ("--", "/*")


def validate_select(sql: str, dialect: str, schemas: Collection[str] = DEFAULT_SCHEMAS) -> str:
    """Return `sql` unchanged if it is a safe single SELECT, otherwise raise SqlGuardError."""
    statement = _parse_single(sql, dialect)
    if not isinstance(statement, exp.Select):
        raise SqlGuardError(f"only SELECT is allowed, got {statement.key.upper()}")
    _check_nodes(statement)
    _check_tables(statement, schemas)
    return sql


def validate_fix_sql(sql: str, dialect: str, dataset: str) -> str:
    """Allow only `CREATE OR REPLACE TABLE <dataset>.stg_pos_transactions AS <safe SELECT>`."""
    statement = _parse_single(sql, dialect)
    if not isinstance(statement, exp.Create):
        raise SqlGuardError(
            f"only CREATE OR REPLACE TABLE AS SELECT is allowed, got {statement.key.upper()}"
        )
    is_replace_table = (
        str(statement.args.get("kind") or "").upper() == "TABLE"
        and bool(statement.args.get("replace"))
    )
    if not is_replace_table:
        raise SqlGuardError("remediation must be CREATE OR REPLACE TABLE ... AS SELECT")
    target = statement.this
    valid_target = (
        isinstance(target, exp.Table)
        and not target.catalog
        and target.db == dataset
        and target.name == STAGING_TABLE_NAME
    )
    if not valid_target:
        raise SqlGuardError(f"fix target must be {dataset}.{STAGING_TABLE_NAME}")
    # OPTIONS, PARTITION BY and the like are never dry-run or simulated, so none may pass.
    if statement.args.get("properties"):
        raise SqlGuardError("table options and partitioning are not allowed")
    select = statement.expression
    if not isinstance(select, exp.Select):
        raise SqlGuardError("CREATE OR REPLACE TABLE must wrap a SELECT query")
    _check_nodes(select)
    _check_tables(select, schemas=(dataset,))
    return sql


def extract_fix_select(sql: str, dialect: str, dataset: str) -> str:
    """Validate staging CTAS and return its inner SELECT SQL for read-only dry-run/simulation."""
    validate_fix_sql(sql, dialect, dataset)
    statement = _parse_single(sql, dialect)
    assert isinstance(statement, exp.Create) and isinstance(statement.expression, exp.Select)
    return statement.expression.sql(dialect=dialect)


def _parse_single(sql: str, dialect: str) -> exp.Expression:
    _check_text(sql, dialect)
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except SqlglotError as error:
        raise SqlGuardError(f"SQL could not be parsed: {error}") from error
    if len(statements) != 1:
        raise SqlGuardError("exactly one SQL statement is allowed")
    return statements[0]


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


def _check_tables(
    node: exp.Expression,
    schemas: Collection[str],
    in_scope_ctes: frozenset[str] = frozenset(),
) -> None:
    if isinstance(node, exp.Table):
        if not node.db and not node.catalog and node.name.lower() in in_scope_ctes:
            return
        if node.catalog or node.db not in schemas:
            raise SqlGuardError(f"table is not allowed: {node.sql()}")
        return
    scope = _apply_with_clause(node, schemas, in_scope_ctes)
    for key, value in node.args.items():
        if key == "with_":
            continue
        for child in value if isinstance(value, list) else (value,):
            if isinstance(child, exp.Expression):
                _check_tables(child, schemas, scope)


def _apply_with_clause(
    node: exp.Expression,
    schemas: Collection[str],
    in_scope_ctes: frozenset[str],
) -> frozenset[str]:
    with_clause = node.args.get("with_")
    if not isinstance(with_clause, exp.With):
        return in_scope_ctes
    is_recursive = bool(with_clause.args.get("recursive"))
    scope = in_scope_ctes
    for cte in with_clause.expressions:
        name = cte.alias_or_name.lower()
        body_scope = scope | {name} if is_recursive else scope
        if isinstance(cte.this, exp.Expression):
            _check_tables(cte.this, schemas, body_scope)
        scope = scope | {name}
    return scope
