from contextlib import contextmanager

from reconagent.adapters.postgres import PostgresReader, PostgresWriter
from reconagent.domain.transactions import GenerationMeta
from reconagent.synth.generator import generate_transactions, master_outlets, master_products


class FakeCursor:
    def __init__(self, log, rows=()):
        self.log, self.rows, self.description = log, list(rows), [("x",)] if rows else None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None, prepare=None):
        self.log.append(sql)
        return self

    def fetchall(self):
        return self.rows

    @contextmanager
    def copy(self, sql):
        self.log.append(sql)
        written = self.log

        class Copy:
            def write_row(self, row):
                written.append(tuple(row))

        yield Copy()


class FakeConnection:
    def __init__(self, rows=()):
        self.log, self.rows, self.read_only = [], rows, False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self, row_factory=None):
        return FakeCursor(self.log, self.rows)

    def execute(self, sql, params=()):
        self.log.append(sql)
        return FakeCursor(self.log, self.rows)


def adapter(cls, connection):
    return cls("postgresql://u:p@h/db", connect=lambda dsn: connection)


def test_reader_uses_a_read_only_transaction():
    connection = FakeConnection(rows=[{"x": 1}])
    assert adapter(PostgresReader, connection).query("SELECT 1") == [{"x": 1}]
    assert connection.read_only is True


def test_replace_source_truncates_then_copies_everything(small_config):
    connection = FakeConnection()
    transactions = generate_transactions(small_config)
    meta = GenerationMeta(seed=1, start_date=small_config.start_date, days=3,
                          row_count=len(transactions), checksum="a" * 64)
    adapter(PostgresWriter, connection).replace_source(
        master_outlets(), master_products(), transactions, meta
    )
    statements = [s for s in connection.log if isinstance(s, str)]
    assert statements[0].startswith("TRUNCATE")
    assert [s.split()[1] for s in statements[1:]] == [
        "pos.outlet", "pos.product", "pos.pos_transactions", "pos.generation_meta"
    ]
    rows = [r for r in connection.log if isinstance(r, tuple)]
    assert len(rows) == 20 + 3 + len(transactions) + 1


def test_execute_returns_rows_only_when_there_are_any():
    assert adapter(PostgresWriter, FakeConnection()).execute("INSERT INTO t VALUES (1)") == []
    assert adapter(PostgresWriter, FakeConnection(rows=[(1,)])).execute("SELECT 1") == [(1,)]
