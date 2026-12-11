import pytest

from reconagent.anomalies.registry import REGISTRY, apply_anomalies
from reconagent.domain.scenario import AnomalySpec, AnomalyType, ScenarioSpec


def specs(*types):
    return tuple(AnomalySpec(anomaly_type=t, anomaly_seed=3) for t in types)


def test_all_six_types_are_registered():
    assert set(REGISTRY) == set(AnomalyType)


def test_duplicate_types_are_rejected():
    with pytest.raises(ValueError, match="distinct"):
        ScenarioSpec(seed=1, anomalies=specs("rounding", "rounding"))


def test_two_anomalies_apply_in_order_and_label_both(rows, outlet_map):
    outcome = apply_anomalies(rows, outlet_map, specs("duplicate", "rounding"))
    assert [label.anomaly_type for label in outcome.labels] == ["duplicate", "rounding"]
    assert outcome.labels[0].expected_amount_delta > 0
    assert outcome.labels[0].expected_liters_delta > 0
    assert len(outcome.rows) > len(rows)


def test_no_anomalies_is_a_no_op(rows, outlet_map):
    outcome = apply_anomalies(rows, outlet_map, ())
    assert outcome.rows == rows and outcome.labels == ()
