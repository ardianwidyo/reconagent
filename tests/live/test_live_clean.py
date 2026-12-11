"""Needs real Neon and BigQuery. Run with: uv run pytest -m live --no-cov"""

from decimal import Decimal

import psycopg
import pytest

from reconagent.cli import context
from reconagent.config import load_settings
from reconagent.domain.scenario import GenerationConfig, ScenarioSpec
from reconagent.errors import ConfigError
from reconagent.pipeline.service import generate_source, load_scenario

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def config():
    try:
        return load_settings().require_source_writer().require_warehouse_writer()
    except ConfigError as error:
        pytest.skip(str(error))


def test_clean_load_totals_match(config):
    source, warehouse = context.source_writer(config), context.warehouse_writer(config)
    meta = generate_source(GenerationConfig(seed=42, days=7), source, force=True)
    load_scenario(ScenarioSpec(seed=42), source, warehouse, context.truth_store(config))
    expected = source.query("SELECT SUM(amount) AS total FROM pos.pos_transactions")
    fact = f"{warehouse.dataset}.fact_sales_daily"
    actual = warehouse.query(f"SELECT SUM(amount) AS total FROM {fact}")
    assert Decimal(actual[0]["total"]) == Decimal(expected[0]["total"])
    assert meta.row_count > 0


def test_reader_role_cannot_read_ground_truth(config):
    # Connect directly: the SQL guard would refuse first and hide what the database allows.
    dsn = config.require_source_reader().pg_reader_dsn.get_secret_value()
    with psycopg.connect(dsn) as connection, pytest.raises(psycopg.errors.InsufficientPrivilege):
        connection.execute("SELECT * FROM truth.scenario")
