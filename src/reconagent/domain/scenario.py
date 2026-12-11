"""Generation config, anomaly specs and ground-truth labels."""

import secrets
from datetime import date
from enum import StrEnum

from pydantic import Field, field_validator, model_validator

from reconagent.domain.base import Amount, Frozen

OUTLET_COUNT = 20
MAX_ANOMALIES = 2
DEFAULT_START = date(2026, 11, 1)


class AnomalyType(StrEnum):
    DUPLICATE = "duplicate"
    TIMEZONE_SHIFT = "timezone_shift"
    LATE_ARRIVAL = "late_arrival"
    FAILED_BATCH = "failed_batch"
    OUTLET_MAPPING = "outlet_mapping"
    ROUNDING = "rounding"


class GenerationConfig(Frozen):
    seed: int
    start_date: date = DEFAULT_START
    days: int = Field(default=30, ge=1, le=90)
    min_txn_per_day: int = Field(default=150, ge=1)
    max_txn_per_day: int = Field(default=400, ge=1)

    @model_validator(mode="after")
    def _ordered(self) -> "GenerationConfig":
        if self.min_txn_per_day > self.max_txn_per_day:
            raise ValueError("min_txn_per_day must be <= max_txn_per_day")
        return self


class AnomalySpec(Frozen):
    anomaly_type: AnomalyType
    anomaly_seed: int


class ScenarioSpec(Frozen):
    seed: int
    anomalies: tuple[AnomalySpec, ...] = ()

    @field_validator("anomalies")
    @classmethod
    def _at_most_two_distinct(cls, value: tuple[AnomalySpec, ...]) -> tuple[AnomalySpec, ...]:
        types = [spec.anomaly_type for spec in value]
        if len(types) > MAX_ANOMALIES or len(set(types)) != len(types):
            raise ValueError("a scenario holds at most two distinct anomaly types")
        return value

    @property
    def label(self) -> str:
        names = "+".join(a.anomaly_type.value for a in self.anomalies) or "clean"
        return f"s{self.seed}-{names}"


class AnomalyLabel(Frozen):
    anomaly_type: AnomalyType
    affected_outlets: tuple[str, ...]
    affected_dates: tuple[date, ...]
    expected_liters_delta: Amount
    expected_amount_delta: Amount
    details: dict[str, str | int] = Field(default_factory=dict)


class ScenarioRecord(Frozen):
    """Ground truth. Only the writer role may read it."""

    scenario_id: str = Field(pattern=r"^scn_[0-9a-f]{8}$")
    label: str
    seed: int
    anomaly_seed: int
    source_checksum: str
    labels: tuple[AnomalyLabel, ...] = ()


def new_scenario_id() -> str:
    """Opaque id: it is stored in the warehouse, so it must not reveal the anomaly."""
    return f"scn_{secrets.token_hex(4)}"
