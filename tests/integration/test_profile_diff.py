from datetime import date, timedelta

import pytest

from reconagent.diff.diff import run_diff
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.scenario import (
    AnomalySpec,
    AnomalyType,
    GenerationConfig,
    ScenarioSpec,
)
from reconagent.errors import ReconError
from reconagent.pipeline.service import generate_source, load_scenario
from reconagent.profiler.profiler import profile

CONFIG = GenerationConfig(seed=42, days=4, min_txn_per_day=40, max_txn_per_day=60)
FULL = ProfileRequest(start_date=CONFIG.start_date, end_date=CONFIG.start_date + timedelta(3))

REQUIRED = {
    "duplicate": "duplicate_ids",
    "timezone_shift": "hour_concentration",
    "late_arrival": "date_shift_pair",
    "failed_batch": "missing_batch",
    "outlet_mapping": "offsetting_outlets",
    "rounding": "small_widespread",
}
ALL_HINTS = set(REQUIRED.values())
FORBIDDEN = {
    "duplicate": {"missing_batch", "date_shift_pair", "offsetting_outlets", "small_widespread"},
    "timezone_shift": {"duplicate_ids", "missing_batch", "offsetting_outlets"},
    "late_arrival": {"duplicate_ids", "hour_concentration", "small_widespread"},
    "failed_batch": {"duplicate_ids", "date_shift_pair", "offsetting_outlets",
                     "small_widespread"},
    "outlet_mapping": {"duplicate_ids", "missing_batch", "date_shift_pair"},
    "rounding": {"duplicate_ids", "missing_batch", "date_shift_pair", "offsetting_outlets"},
}


def run(backend, *types, request=FULL):
    anomalies = tuple(AnomalySpec(anomaly_type=t, anomaly_seed=42) for t in types)
    load_scenario(ScenarioSpec(seed=42, anomalies=anomalies), backend, backend, backend.truth)
    return run_diff(profile(backend, backend, request), backend.dataset)


@pytest.fixture
def seeded(backend):
    generate_source(CONFIG, backend, force=False)
    return backend


def test_clean_data_has_no_discrepancy_and_no_hint(seeded):
    result = run(seeded)
    assert result.discrepancies == () and result.hints == ()
    assert result.totals.discrepancy_count == 0


@pytest.mark.parametrize("kind", [t.value for t in AnomalyType])
def test_each_anomaly_gives_its_hint_and_no_forbidden_hint(seeded, kind):
    result = run(seeded, kind)
    found = {hint.hint_type for hint in result.hints}
    assert result.discrepancies
    assert REQUIRED[kind] in found
    assert not found & FORBIDDEN[kind]


def test_outlet_mapping_keeps_network_total(seeded):
    result = run(seeded, "outlet_mapping")
    assert result.totals.delta.amount == 0
    assert len({d.outlet_code for d in result.discrepancies}) == 2


def test_two_anomalies_show_both_hints_without_double_counting(seeded):
    result = run(seeded, "duplicate", "rounding")
    assert {"duplicate_ids", "small_widespread"} <= {h.hint_type for h in result.hints}
    keys = [(d.business_date, d.outlet_code, d.product_code) for d in result.discrepancies]
    assert len(keys) == len(set(keys))


def test_evidence_queries_reproduce_the_numbers(seeded):
    top = run(seeded, "failed_batch").discrepancies[0]
    assert top.evidence[0].dialect == "postgres"
    assert top.outlet_code in top.evidence[0].sql


def test_range_outside_data_is_empty(seeded):
    request = ProfileRequest(start_date=date(2027, 3, 1), end_date=date(2027, 3, 2))
    result = run(seeded, request=request)
    assert result.discrepancies == () and result.totals.source.txn_count == 0


def test_profiler_refuses_stale_warehouse(seeded):
    run(seeded)
    generate_source(CONFIG.model_copy(update={"seed": 7}), seeded, force=True)
    with pytest.raises(ReconError, match="load"):
        profile(seeded, seeded, FULL)


def test_profiler_refuses_empty_warehouse(backend):
    generate_source(CONFIG, backend, force=False)
    with pytest.raises(ReconError, match="load"):
        profile(backend, backend, FULL)
