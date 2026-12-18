import json
from decimal import Decimal

import pytest
from google.api_core import exceptions as gexc
from google.cloud import bigquery

from reconagent.adapters.bigquery import BigQueryReader, BigQueryWriter, build_client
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
        self.load_job_ids = []
        self.fetched_jobs = []
        self.total_bytes = total_bytes
        self.failures = list(failures)
        self.load_failures = []

    def query(self, sql, job_config=None):
        self.calls.append((sql, job_config))
        if job_config is not None and not job_config.dry_run and self.failures:
            raise self.failures.pop(0)
        return FakeJob([{"x": 1}], self.total_bytes)

    def load_table_from_file(self, file_obj, table, rewind=False, job_config=None, job_id=None):
        """Parses the uploaded NDJSON, so tests see what the warehouse would receive."""
        if rewind:
            file_obj.seek(0)
        lines = file_obj.read().decode("utf-8").splitlines()
        self.loads.append(([json.loads(line) for line in lines if line], table, job_config))
        self.load_job_ids.append(job_id)
        if self.load_failures:
            raise self.load_failures.pop(0)
        return FakeJob()

    def get_job(self, job_id):
        self.fetched_jobs.append(job_id)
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


class CountingRows:
    """A Sequence that never offers a list: the writer may only iterate it once."""

    def __init__(self, rows):
        self._rows = rows
        self.iterations = 0

    def __len__(self):
        return len(self._rows)

    def __getitem__(self, index):
        return self._rows[index]

    def __iter__(self):
        self.iterations += 1
        return iter(self._rows)


def test_load_streams_rows_through_a_file_and_iterates_them_once():
    client = FakeClient()
    rows = CountingRows([{"transaction_id": f"t{i}", "amount": Decimal("1.00")} for i in range(3)])
    writer(client).replace_table("stg_pos_transactions", rows)
    sent, _, _ = client.loads[0]
    assert [row["transaction_id"] for row in sent] == ["t0", "t1", "t2"]
    assert rows.iterations == 1


def test_transient_load_failure_is_retried_with_the_whole_file():
    client = FakeClient()
    client.load_failures = [gexc.ServiceUnavailable("x")]
    writer(client).replace_table("load_meta", [{"scenario_id": "scn_1", "amount": Decimal("2")}])
    assert [rows for rows, _, _ in client.loads] == [
        [{"scenario_id": "scn_1", "amount": "2"}],
        [{"scenario_id": "scn_1", "amount": "2"}],
    ]


def test_non_ascii_values_survive_the_round_trip():
    client = FakeClient()
    writer(client).replace_table("load_meta", [{"scenario_id": "scn_é", "amount": Decimal("1")}])
    assert client.loads[0][0][0]["scenario_id"] == "scn_é"


def test_ctas_falls_back_to_destination_when_ddl_refused():
    client = FakeClient(failures=[gexc.Forbidden("billingNotEnabled: DDL")])
    writer(client).execute_ctas("CREATE OR REPLACE TABLE recon_wh.t AS SELECT 1 AS a")
    sql, config = client.calls[-1]
    assert sql.strip().upper().startswith("SELECT")
    assert config.destination is not None
    assert config.write_disposition == "WRITE_TRUNCATE"


def test_append_rows_uses_an_appending_load_job():
    client = FakeClient()
    row = {"transaction_id": "t1", "amount": Decimal("10.50")}
    assert writer(client).append_rows("stg_pos_transactions", [row]) == 1
    rows, table, config = client.loads[0]
    assert table == "recon_wh.stg_pos_transactions"
    assert rows == [{"transaction_id": "t1", "amount": "10.50"}]
    assert config.write_disposition == "WRITE_APPEND"


def test_append_rows_with_nothing_to_add_runs_no_job():
    client = FakeClient()
    assert writer(client).append_rows("stg_pos_transactions", []) == 0
    assert client.loads == []


def test_append_rows_retry_reuses_same_job_id():
    client = FakeClient()
    client.load_failures = [gexc.ServiceUnavailable("timeout")]
    row = {"transaction_id": "t1", "amount": Decimal("10.50")}
    assert writer(client).append_rows("stg_pos_transactions", [row]) == 1
    assert len(client.load_job_ids) == 2
    assert client.load_job_ids[0] is not None
    assert client.load_job_ids[0] == client.load_job_ids[1]


def test_append_rows_conflict_on_retry_adopts_existing_job():
    client = FakeClient()
    client.load_failures = [gexc.ServiceUnavailable("dropped"), gexc.Conflict("Already Exists")]
    row = {"transaction_id": "t1", "amount": Decimal("10.50")}
    assert writer(client).append_rows("stg_pos_transactions", [row]) == 1
    assert len(client.load_job_ids) == 2
    assert client.load_job_ids[0] == client.load_job_ids[1]
    assert client.fetched_jobs == [client.load_job_ids[0]]


def test_service_account_json_builds_a_client(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        bigquery.Client, "from_service_account_info",
        classmethod(lambda cls, info, project: seen.update(info=info, project=project) or "c"),
    )
    assert build_client("p", None, '{"type": "service_account"}') == "c"
    assert seen == {"info": {"type": "service_account"}, "project": "p"}
    with pytest.raises(WarehouseError, match="cannot load credentials"):
        build_client("p", None, "not json")
