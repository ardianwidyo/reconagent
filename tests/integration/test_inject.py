import pytest

from reconagent.domain.scenario import AnomalySpec, AnomalyType, ScenarioSpec
from reconagent.pipeline.service import generate_source, load_scenario

SOURCE = "SELECT * FROM pos.pos_transactions ORDER BY transaction_id"
FACT = "SELECT * FROM recon_wh.fact_sales_daily ORDER BY 1, 2, 3"


@pytest.mark.parametrize("kind", list(AnomalyType))
def test_inject_changes_only_the_warehouse_and_reset_restores(backend, small_config, kind):
    meta = generate_source(small_config, backend, force=False)
    source_before = backend.query(SOURCE)
    load_scenario(ScenarioSpec(seed=42), backend, backend, backend.truth)
    clean_fact = backend.query(FACT)

    spec = ScenarioSpec(seed=42, anomalies=(AnomalySpec(anomaly_type=kind, anomaly_seed=42),))
    result = load_scenario(spec, backend, backend, backend.truth)

    assert backend.query(SOURCE) == source_before
    assert backend.query(FACT) != clean_fact
    assert result.source_checksum == meta.checksum
    record = backend.truth.get(result.scenario_id)
    assert [label.anomaly_type for label in record.labels] == [kind]
    ids = backend.query("SELECT DISTINCT scenario_id FROM recon_wh.stg_pos_transactions")
    assert ids == [{"scenario_id": result.scenario_id}]
    assert kind.value not in result.scenario_id

    load_scenario(ScenarioSpec(seed=42), backend, backend, backend.truth)
    assert backend.query(FACT) == clean_fact
