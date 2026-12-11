"""Common result type of an anomaly. Anomalies are pure: inputs are never mutated."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from reconagent.domain.transactions import StagingRow


@dataclass(frozen=True)
class AnomalyEffect:
    rows: list[StagingRow]
    outlet_map: dict[str, str]
    outlets: tuple[str, ...]
    dates: tuple[date, ...]
    details: dict[str, str | int] = field(default_factory=dict)


def outlets_of(rows: Sequence[StagingRow]) -> tuple[str, ...]:
    return tuple(sorted({row.outlet_code for row in rows}))


def dates_of(rows: Sequence[StagingRow]) -> tuple[date, ...]:
    return tuple(sorted({row.business_date for row in rows}))


def batches(rows: Sequence[StagingRow]) -> list[tuple[str, date]]:
    return sorted({(row.outlet_code, row.business_date) for row in rows})
