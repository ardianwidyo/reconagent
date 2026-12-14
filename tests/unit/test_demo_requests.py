"""Input validation for the public demo page (T020)."""

import pytest
from pydantic import ValidationError

from reconagent.domain.demo import DecisionRequest, InjectRequest


@pytest.mark.parametrize("anomalies", [("duplicate",), ("duplicate", "rounding")])
def test_one_or_two_distinct_anomalies_are_accepted(anomalies):
    assert len(InjectRequest(anomalies=anomalies).anomalies) == len(anomalies)


@pytest.mark.parametrize(
    "anomalies",
    [(), ("duplicate", "duplicate"), ("duplicate", "rounding", "failed_batch"), ("drop_table",)],
)
def test_other_anomaly_selections_are_rejected(anomalies):
    with pytest.raises(ValidationError):
        InjectRequest(anomalies=anomalies)


def test_decision_request_accepts_a_well_formed_run_id():
    request = DecisionRequest(run_id="run_0123456789ab", decision="reject", reason="  no ")
    assert request.reason == "no"


@pytest.mark.parametrize(
    "fields",
    [
        {"run_id": "run_x", "decision": "approve"},
        {"run_id": "run_0123456789ab", "decision": "delete"},
        {"run_id": "run_0123456789ab", "decision": "reject", "reason": "x" * 501},
    ],
)
def test_malformed_decisions_are_rejected(fields):
    with pytest.raises(ValidationError):
        DecisionRequest(**fields)
