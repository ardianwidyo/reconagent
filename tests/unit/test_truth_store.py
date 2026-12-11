from datetime import date
from decimal import Decimal

from reconagent.domain.scenario import AnomalyLabel, ScenarioRecord


def record():
    label = AnomalyLabel(
        anomaly_type="failed_batch",
        affected_outlets=("NF-001",),
        affected_dates=(date(2026, 11, 2),),
        expected_liters_delta=Decimal("-10.000"),
        expected_amount_delta=Decimal("-101507.50"),
        details={"rows": 3},
    )
    return ScenarioRecord(
        scenario_id="scn_0123abcd", label="s1-failed_batch", seed=1, anomaly_seed=1,
        source_checksum="a" * 64, labels=(label,),
    )


def test_round_trip(backend):
    backend.truth.save(record())
    assert backend.truth.get("scn_0123abcd") == record()
    assert backend.truth.get("scn_ffffffff") is None
