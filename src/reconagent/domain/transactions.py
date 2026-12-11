"""Source transactions and their staged warehouse copies."""

from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from pydantic import Field, field_validator, model_validator

from reconagent.domain.base import Amount, Frozen

WIB_OFFSET = timedelta(hours=7)
MIN_LITERS = Decimal("5.000")
MAX_LITERS = Decimal("60.000")
CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def wib_date(txn_ts: datetime) -> date:
    return (txn_ts.astimezone(UTC) + WIB_OFFSET).date()


def wib_hour(txn_ts: datetime) -> int:
    return (txn_ts.astimezone(UTC) + WIB_OFFSET).hour


class SourceTransaction(Frozen):
    transaction_id: str = Field(min_length=1)
    outlet_code: str
    pos_outlet_code: str
    product_code: str
    txn_ts: datetime
    liters: Amount = Field(ge=MIN_LITERS, le=MAX_LITERS)
    price_per_liter: Amount = Field(gt=Decimal(0))
    amount: Amount

    @field_validator("txn_ts")
    @classmethod
    def _as_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    @model_validator(mode="after")
    def _amount_matches(self) -> "SourceTransaction":
        if self.amount != money(self.liters * self.price_per_liter):
            raise ValueError("amount must equal round(liters * price_per_liter, 2)")
        return self


class StagingRow(Frozen):
    """A source transaction as loaded into the warehouse (may carry injected anomalies)."""

    transaction_id: str
    outlet_code: str
    pos_outlet_code: str
    product_code: str
    txn_ts: datetime
    liters: Amount
    price_per_liter: Amount
    amount: Amount
    batch_id: str
    business_date: date
    load_date: date
    scenario_id: str


class GenerationMeta(Frozen):
    seed: int
    start_date: date
    days: int
    row_count: int
    checksum: str
