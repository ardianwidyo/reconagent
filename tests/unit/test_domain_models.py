from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from reconagent.domain.findings import EvidenceQuery, Hint, HintEntities, HourlyCell, ProfileRequest
from reconagent.domain.scenario import (
    AnomalySpec,
    GenerationConfig,
    ScenarioSpec,
    new_scenario_id,
)
from reconagent.domain.transactions import SourceTransaction


def transaction(**overrides):
    data = dict(
        transaction_id="NF-001-20261101-00001",
        outlet_code="NF-001",
        pos_outlet_code="NF-001",
        product_code="N90",
        txn_ts=datetime(2026, 10, 31, 20, 0, tzinfo=UTC),
        liters=Decimal("10.000"),
        price_per_liter=Decimal("10150.75"),
        amount=Decimal("101507.50"),
    )
    return SourceTransaction(**{**data, **overrides})


def test_valid_transaction_is_frozen():
    txn = transaction()
    with pytest.raises(ValidationError):
        txn.amount = Decimal("1")


def test_amount_must_match_liters_times_price():
    with pytest.raises(ValidationError):
        transaction(amount=Decimal("101508.00"))


@pytest.mark.parametrize("liters", ["4.999", "60.001"])
def test_liters_range(liters):
    with pytest.raises(ValidationError):
        transaction(liters=Decimal(liters), amount=Decimal("0"))


def test_naive_timestamp_is_treated_as_utc():
    txn = transaction(txn_ts=datetime(2026, 10, 31, 20, 0))
    assert txn.txn_ts.tzinfo is not None


@pytest.mark.parametrize("days", [0, 91])
def test_generation_days_bounds(days):
    with pytest.raises(ValidationError):
        GenerationConfig(seed=1, days=days)


def test_generation_min_max_order():
    with pytest.raises(ValidationError):
        GenerationConfig(seed=1, min_txn_per_day=10, max_txn_per_day=9)


def test_scenario_allows_at_most_two_unique_anomalies():
    spec = lambda t: AnomalySpec(anomaly_type=t, anomaly_seed=1)  # noqa: E731
    with pytest.raises(ValidationError):
        ScenarioSpec(seed=1, anomalies=(spec("duplicate"), spec("duplicate")))
    with pytest.raises(ValidationError):
        ScenarioSpec(seed=1, anomalies=(spec("duplicate"), spec("rounding"), spec("late_arrival")))


def test_unknown_anomaly_type_rejected():
    with pytest.raises(ValidationError):
        AnomalySpec(anomaly_type="solar_flare", anomaly_seed=1)


def test_profile_request_bounds():
    with pytest.raises(ValidationError):
        ProfileRequest(start_date=date(2026, 11, 2), end_date=date(2026, 11, 1))
    with pytest.raises(ValidationError):
        ProfileRequest(start_date=date(2026, 1, 1), end_date=date(2026, 6, 1))


def test_hour_and_hint_type_bounds():
    with pytest.raises(ValidationError):
        HourlyCell(business_date=date(2026, 11, 1), hour_wib=24, outlet_code="NF-001",
                   liters=Decimal(0), amount=Decimal(0))
    with pytest.raises(ValidationError):
        Hint(hint_type="mystery", entities=HintEntities(), metrics={},
             evidence=(EvidenceQuery(dialect="postgres", sql="SELECT 1"),))


def test_scenario_id_is_opaque():
    first, second = new_scenario_id(), new_scenario_id()
    assert first != second
    assert first.startswith("scn_") and len(first) == 12
