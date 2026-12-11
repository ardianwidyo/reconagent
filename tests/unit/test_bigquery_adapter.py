from decimal import Decimal

import pytest
from google.api_core import exceptions as gexc

from reconagent.adapters.bigquery import BigQueryReader, BigQueryWriter
from reconagent.errors import SqlGuardError, WarehouseError


class FakeJob:
    def __init__(self, rows=(), total_bytes=1000):
        self.rows = list(rows)
        self.total_bytes_processed = total_bytes

    def result(self):
        return self.rows


class FakeClient:
    def __init__(self, total_bytes=1000, failures=()):
        self.calls = []
        self.loads = []
        self.total_bytes = total_bytes
        self.failures = list(failures)

    def query(self, sql, job_config=None):
        self.calls.append((sql, job_config))
        if job_config is not None and not job_config.dry_run and self.failures:
            raise self.failures.pop(0)
        return FakeJob([{"x": 1}], self.total_bytes)

    def load_table_from_json(self, rows, table, job_config=None):
        self.loads.append((list(rows), table, job_config))
        return FakeJob()


def reader(client, **kwargs):
    return BigQueryReader(client, "recon_wh", 10_000, sleep=lambda _: None, **kwargs)


def writer(client):
    return BigQueryWriter(client, "recon_wh", 10_000, sleep=lambda _: None)


def test_dry_run_precedes_every_query_and_limit_is_set():
    client = FakeClient()
    assert reader(client).query("SELECT 1") == [{"x": 1}]
    dry, real = (config for _, config in client.calls)
    assert dry.dry_run and not real.dry_run
    assert real.maximum_bytes_billed == 10_000


def test_scanned_bytes_accumulate():
    warehouse = reader(FakeClient(total_bytes=700))
    warehouse.query("SELECT 1")
    warehouse.query("SELECT 1")
    assert warehouse.scanned_bytes == 1400


@pytest.mark.parametrize("run", [
    lambda c: reader(c).query("SELECT 1"),
    lambda c: writer(c).execute_ctas("CREATE OR REPLACE TABLE recon_wh.t AS SELECT 1 AS a"),
])
def test_over_limit_query_is_never_executed(run):
    client = FakeClient(total_bytes=10_001)
    with pytest.raises(WarehouseError, match="bytes"):
        run(client)
    assert all(config.dry_run for _, config in client.calls)


def test_writer_ctas_is_dry_run_and_capped():
    client = FakeClient()
    writer(client).execute_ctas("CREATE OR REPLACE TABLE recon_wh.t AS SELECT 1 AS a")
    assert client.calls[0][1].dry_run
    assert client.calls[1][1].maximum_bytes_billed == 10_000


def test_reader_rejects_non_select():
    client = FakeClient()
    with pytest.raises(SqlGuardError):
        reader(client).query("DELETE FROM recon_wh.t WHERE TRUE")
    assert client.calls == []


def test_transient_error_is_retried_then_succeeds():
    client = FakeClient(failures=[gexc.TooManyRequests("slow"), gexc.ServiceUnavailable("x")])
    assert reader(client).query("SELECT 1") == [{"x": 1}]


def test_transient_error_gives_up_after_three_attempts():
    client = FakeClient(failures=[gexc.ServiceUnavailable("x")] * 5)
    with pytest.raises(WarehouseError, match="warehouse"):
        reader(client).query("SELECT 1")
    assert sum(not config.dry_run for _, config in client.calls) == 3


def test_permanent_error_is_not_retried():
    client = FakeClient(failures=[gexc.Forbidden("no")])
    with pytest.raises(WarehouseError):
        reader(client).query("SELECT 1")
    assert sum(not config.dry_run for _, config in client.calls) == 1


def test_load_truncates_and_sends_decimals_as_strings():
    client = FakeClient()
    writer(client).replace_table("load_meta", [{"scenario_id": "scn_1", "amount": Decimal("1.50")}])
    rows, table, config = client.loads[0]
    assert rows[0]["amount"] == "1.50"
    assert table == "recon_wh.load_meta"
    assert config.write_disposition == "WRITE_TRUNCATE"


def test_empty_replacement_still_truncates():
    client = FakeClient()
    writer(client).replace_table("load_meta", [])
    assert client.loads[0][0] == []


def test_ctas_falls_back_to_destination_when_ddl_refused():
    client = FakeClient(failures=[gexc.Forbidden("billingNotEnabled: DDL")])
    writer(client).execute_ctas("CREATE OR REPLACE TABLE recon_wh.t AS SELECT 1 AS a")
    sql, config = client.calls[-1]
    assert sql.strip().upper().startswith("SELECT")
    assert config.destination is not None
    assert config.write_disposition == "WRITE_TRUNCATE"
