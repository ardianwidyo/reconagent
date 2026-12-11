import psycopg
import pytest

from reconagent.adapters.postgres import PostgresReader
from reconagent.errors import SourceError, SqlGuardError


def failing_connect(error, counter):
    def connect(*args, **kwargs):
        counter.append(1)
        raise error

    return connect


def reader(connect):
    return PostgresReader("postgresql://recon_reader:pw@host/db", connect=connect,
                          sleep=lambda _: None)


def test_connection_failure_names_the_source_side_after_three_attempts():
    attempts: list[int] = []
    adapter = reader(failing_connect(psycopg.OperationalError("timeout"), attempts))
    with pytest.raises(SourceError, match="source side"):
        adapter.query("SELECT 1")
    assert len(attempts) == 3


def test_permanent_error_is_not_retried():
    attempts: list[int] = []
    error = psycopg.errors.InsufficientPrivilege("permission denied")
    with pytest.raises(SourceError):
        reader(failing_connect(error, attempts)).query("SELECT 1")
    assert len(attempts) == 1


def test_reader_rejects_writes_before_connecting():
    attempts: list[int] = []
    adapter = reader(failing_connect(AssertionError("must not connect"), attempts))
    with pytest.raises(SqlGuardError):
        adapter.query("DELETE FROM pos.outlet")
    assert attempts == []
