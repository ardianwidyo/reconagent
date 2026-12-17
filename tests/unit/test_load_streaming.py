"""The warehouse load must not keep a second full copy of the staging rows (small hosts)."""

from collections.abc import Sequence

from reconagent.adapters.ports import Row
from reconagent.domain.scenario import GenerationConfig
from reconagent.pipeline import extract, load
from reconagent.pipeline.transform import default_outlet_map, to_staging
from reconagent.synth.generator import generate_transactions, master_outlets


class RecordingWarehouse:
    dataset = "recon_wh"

    def __init__(self) -> None:
        self.tables: dict[str, Sequence[Row]] = {}
        self.statements: list[str] = []

    def replace_table(self, table: str, rows: Sequence[Row]) -> None:
        self.tables[table] = rows

    def execute_ctas(self, sql: str) -> None:
        self.statements.append(sql)


def _staging_rows():
    config = GenerationConfig(seed=7, days=2)
    outlet_map = default_outlet_map(master_outlets())
    return to_staging(generate_transactions(config), outlet_map, "scn_00000000"), outlet_map


def test_staging_rows_reach_the_warehouse_as_a_lazy_view_not_a_copied_list():
    rows, outlet_map = _staging_rows()
    warehouse = RecordingWarehouse()

    load.load_warehouse(warehouse, rows, outlet_map, "scn_00000000", "checksum")

    sent = warehouse.tables["stg_pos_transactions"]
    assert not isinstance(sent, list)
    assert len(sent) == len(rows)


def test_lazy_view_yields_the_same_plain_dicts_a_copy_would():
    rows, outlet_map = _staging_rows()
    warehouse = RecordingWarehouse()

    load.load_warehouse(warehouse, rows, outlet_map, "scn_00000000", "checksum")

    sent = warehouse.tables["stg_pos_transactions"]
    assert list(sent) == [dict(row) for row in rows]
    assert sent[0] == dict(rows[0])
    assert sent[1:3] == [dict(row) for row in rows[1:3]]


def test_fact_table_and_metadata_are_still_written():
    rows, outlet_map = _staging_rows()
    warehouse = RecordingWarehouse()

    load.load_warehouse(warehouse, rows, outlet_map, "scn_00000000", "checksum")

    assert set(warehouse.tables) == {"dim_outlet_map", "stg_pos_transactions", "load_meta"}
    assert warehouse.statements and "fact_sales_daily" in warehouse.statements[0]


class FakeSource:
    def __init__(self, rows):
        self._rows = rows
        self.queries = 0

    def query(self, sql):
        self.queries += 1
        return list(self._rows)


def test_stream_transactions_yields_the_same_models_as_fetch_transactions():
    config = GenerationConfig(seed=7, days=1)
    models = list(generate_transactions(config))[:5]
    source = FakeSource([model.model_dump() for model in models])

    streamed = extract.stream_transactions(source)

    assert not isinstance(streamed, list)
    assert list(streamed) == extract.fetch_transactions(source)
