"""Anomaly types and their application, with ground-truth labels."""

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from reconagent.anomalies import (
    duplicate,
    failed_batch,
    late_arrival,
    outlet_mapping,
    rounding,
    timezone_shift,
)
from reconagent.anomalies.effect import AnomalyEffect
from reconagent.domain.scenario import AnomalyLabel, AnomalySpec, AnomalyType
from reconagent.domain.transactions import StagingRow

AnomalyFunction = Callable[
    [Sequence[StagingRow], Mapping[str, str], random.Random], AnomalyEffect
]

REGISTRY: dict[AnomalyType, AnomalyFunction] = {
    AnomalyType.DUPLICATE: duplicate.apply,
    AnomalyType.TIMEZONE_SHIFT: timezone_shift.apply,
    AnomalyType.LATE_ARRIVAL: late_arrival.apply,
    AnomalyType.FAILED_BATCH: failed_batch.apply,
    AnomalyType.OUTLET_MAPPING: outlet_mapping.apply,
    AnomalyType.ROUNDING: rounding.apply,
}

DESCRIPTIONS: dict[AnomalyType, str] = {
    AnomalyType.DUPLICATE: "Some receipts are loaded twice",
    AnomalyType.TIMEZONE_SHIFT: "Sales between 00:00 and 07:00 WIB are booked on the UTC date",
    AnomalyType.LATE_ARRIVAL: "One outlet batch arrives a day late",
    AnomalyType.FAILED_BATCH: "One batch file never arrives",
    AnomalyType.OUTLET_MAPPING: "A legacy outlet code is mapped to the wrong outlet",
    AnomalyType.ROUNDING: "Price per liter is rounded before multiplying",
}


@dataclass(frozen=True)
class Outcome:
    rows: list[StagingRow]
    outlet_map: dict[str, str]
    labels: tuple[AnomalyLabel, ...]


def apply_anomalies(
    rows: Sequence[StagingRow], outlet_map: Mapping[str, str], specs: Sequence[AnomalySpec]
) -> Outcome:
    current, mapping, labels = list(rows), dict(outlet_map), []
    for spec in specs:
        rng = random.Random(f"{spec.anomaly_seed}:{spec.anomaly_type.value}")
        effect = REGISTRY[spec.anomaly_type](current, mapping, rng)
        labels.append(_label(spec.anomaly_type, current, effect))
        current, mapping = effect.rows, effect.outlet_map
    return Outcome(rows=current, outlet_map=mapping, labels=tuple(labels))


def _label(
    kind: AnomalyType, before: Sequence[StagingRow], effect: AnomalyEffect
) -> AnomalyLabel:
    def total(rows: Sequence[StagingRow], field: str) -> Decimal:
        return sum((getattr(row, field) for row in rows), Decimal(0))

    return AnomalyLabel(
        anomaly_type=kind,
        affected_outlets=effect.outlets,
        affected_dates=effect.dates,
        expected_liters_delta=total(effect.rows, "liters") - total(before, "liters"),
        expected_amount_delta=total(effect.rows, "amount") - total(before, "amount"),
        details=effect.details,
    )
