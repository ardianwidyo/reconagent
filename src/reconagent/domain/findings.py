"""Profiler output and the DiffResult contract (contracts/diff-result.schema.json)."""

from datetime import date, datetime
from typing import Literal

from pydantic import Field, model_validator

from reconagent.domain.base import Amount, Frozen

MAX_RANGE_DAYS = 90
MAX_SAMPLE_IDS = 20
HintType = Literal[
    "duplicate_ids",
    "hour_concentration",
    "date_shift_pair",
    "missing_batch",
    "offsetting_outlets",
    "small_widespread",
]


class ProfileRequest(Frozen):
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _bounded(self) -> "ProfileRequest":
        span = (self.end_date - self.start_date).days
        if span < 0 or span >= MAX_RANGE_DAYS:
            raise ValueError(f"range must be ordered and at most {MAX_RANGE_DAYS} days")
        return self


class ProfileCell(Frozen):
    business_date: date
    outlet_code: str
    product_code: str
    txn_count: int
    liters: Amount
    amount: Amount


class HourlyCell(Frozen):
    business_date: date
    hour_wib: int = Field(ge=0, le=23)
    outlet_code: str
    liters: Amount
    amount: Amount


class DuplicateGroup(Frozen):
    business_date: date
    outlet_code: str
    transaction_id: str
    copies: int = Field(ge=2)


class Profile(Frozen):
    request: ProfileRequest
    scenario_id: str
    source_checksum: str
    source: tuple[ProfileCell, ...]
    warehouse: tuple[ProfileCell, ...]
    source_hourly: tuple[HourlyCell, ...]
    warehouse_hourly: tuple[HourlyCell, ...]
    duplicates: tuple[DuplicateGroup, ...] = ()
    scanned_bytes: int = Field(default=0, ge=0)


class EvidenceQuery(Frozen):
    dialect: Literal["postgres", "bigquery"]
    sql: str


class Measures(Frozen):
    txn_count: int
    liters: Amount
    amount: Amount


class Discrepancy(Frozen):
    """delta = warehouse - source."""

    business_date: date
    outlet_code: str
    product_code: str
    source: Measures
    warehouse: Measures
    delta: Measures
    evidence: tuple[EvidenceQuery, ...]


class HintEntities(Frozen):
    outlet_codes: tuple[str, ...] = ()
    business_dates: tuple[date, ...] = ()
    product_codes: tuple[str, ...] = ()
    transaction_ids: tuple[str, ...] = Field(default=(), max_length=MAX_SAMPLE_IDS)


class Hint(Frozen):
    hint_type: HintType
    entities: HintEntities
    metrics: dict[str, int | Amount]
    evidence: tuple[EvidenceQuery, ...]


class DateRange(Frozen):
    start: date
    end: date


class Totals(Frozen):
    source: Measures
    warehouse: Measures
    delta: Measures
    discrepancy_count: int = Field(ge=0)
    scanned_bytes: int = Field(ge=0)


class DiffResult(Frozen):
    schema_version: Literal["1.0"] = "1.0"
    scenario_id: str
    source_checksum: str
    range: DateRange
    generated_at: datetime
    totals: Totals
    discrepancies: tuple[Discrepancy, ...]
    hints: tuple[Hint, ...]
