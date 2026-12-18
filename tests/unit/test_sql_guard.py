import pytest

from reconagent.adapters.sql_guard import validate_select
from reconagent.errors import SqlGuardError


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "WITH a AS (SELECT 1 AS x) SELECT x FROM a",
        "WITH a AS (SELECT * FROM pos.outlet), b AS (SELECT * FROM a) SELECT * FROM b",
        "WITH a AS (SELECT * FROM pos.outlet) SELECT * FROM (SELECT * FROM a) sub",
        "SELECT * FROM pos.outlet;",
    ],
)
def test_select_is_allowed(sql):
    assert validate_select(sql, "postgres") == sql


@pytest.mark.parametrize(
    "sql",
    [
        (
            "SELECT * FROM pg_class WHERE oid IN "
            "(WITH pg_class AS (SELECT 1 AS oid) SELECT oid FROM pg_class)"
        ),
        "WITH pg_class AS (SELECT * FROM pg_class) SELECT * FROM pg_class",
        "WITH a AS (SELECT * FROM pg_tables), pg_tables AS (SELECT 1) SELECT * FROM a",
        "SELECT * FROM (WITH pg_user AS (SELECT 1) SELECT * FROM pg_user) s JOIN pg_user ON TRUE",
    ],
)
def test_cte_cannot_shadow_out_of_scope_system_catalogs(sql):
    with pytest.raises(SqlGuardError, match="table is not allowed"):
        validate_select(sql, "postgres")


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO t VALUES (1)",
        "UPDATE t SET a = 1",
        "DELETE FROM t",
        "MERGE INTO t USING s ON t.a = s.a WHEN MATCHED THEN DELETE",
        "DROP TABLE t",
        "CREATE TABLE t (a int)",
        "SELECT 1; DELETE FROM t",
        "WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d",
        "SELECT * INTO backup FROM t",
        "TRUNCATE TABLE t",
        "GRANT SELECT ON t TO bob",
        "this is not sql (",
        "",
    ],
)
def test_everything_else_is_rejected(sql):
    with pytest.raises(SqlGuardError):
        validate_select(sql, "postgres")
