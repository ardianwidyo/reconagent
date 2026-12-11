import pytest

from reconagent.domain.scenario import ScenarioSpec
from reconagent.errors import ReconError
from reconagent.pipeline.service import generate_source, load_scenario

SOURCE_TOTALS = """
SELECT CAST(txn_ts + INTERVAL 7 HOUR AS DATE) AS business_date, outlet_code, product_code,
       COUNT(*) AS txn_count, SUM(liters) AS liters, SUM(amount) AS amount
FROM pos.pos_transactions GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
"""
FACT = "SELECT * FROM recon_wh.fact_sales_daily ORDER BY 1, 2, 3"


def test_clean_load_matches_source_exactly(backend, small_config):
    meta = generate_source(small_config, backend, force=False)
    result = load_scenario(ScenarioSpec(seed=42), backend, backend, backend.truth)
    assert backend.query(FACT) == backend.query(SOURCE_TOTALS)
    assert result.row_count == meta.row_count
    assert result.source_checksum == meta.checksum
    stored = backend.query("SELECT scenario_id, source_checksum FROM recon_wh.load_meta")
    assert stored == [{"scenario_id": result.scenario_id, "source_checksum": meta.checksum}]
    assert backend.truth.get(result.scenario_id).label == "s42-clean"


def test_regeneration_is_idempotent_and_guarded(backend, small_config):
    first = generate_source(small_config, backend, force=False)
    assert generate_source(small_config, backend, force=False) == first
    other = small_config.model_copy(update={"seed": 7})
    with pytest.raises(ReconError, match="--force"):
        generate_source(other, backend, force=False)
    assert generate_source(other, backend, force=True).checksum != first.checksum


def test_load_without_source_data_fails_clearly(backend):
    with pytest.raises(ReconError, match="generate"):
        load_scenario(ScenarioSpec(seed=1), backend, backend, backend.truth)
