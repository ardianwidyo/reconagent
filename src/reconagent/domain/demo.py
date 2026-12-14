"""Demo input, the single-operation lock and the hourly quota (data-model.md 7-9)."""

from datetime import datetime, timedelta
from typing import Literal

from pydantic import Field, field_validator

from reconagent.domain.base import Frozen
from reconagent.domain.execution import MAX_REASON_LENGTH, Decision, clean_reason
from reconagent.domain.runs import RUN_ID_PATTERN
from reconagent.domain.scenario import MAX_ANOMALIES, AnomalyType

QUOTA_WINDOW = timedelta(hours=1)
LockOperation = Literal["inject", "run", "execute", "reset"]


class DemoLock(Frozen):
    holder: str
    operation: LockOperation
    run_id: str | None = None
    acquired_at: datetime
    expires_at: datetime


class DemoQuota(Frozen):
    limit: int = Field(ge=1)
    used: int = Field(ge=0)
    retry_after: datetime | None = None
    window_hours: int = Field(default=1, ge=1)

    @property
    def exhausted(self) -> bool:
        return self.used >= self.limit

    @classmethod
    def from_window(
        cls,
        *,
        limit: int,
        used: int,
        oldest: datetime | None,
        window: timedelta = QUOTA_WINDOW,
    ) -> "DemoQuota":
        """`oldest` is the first run still inside the window; it frees the next slot."""
        full = used >= limit and oldest is not None
        return cls(
            limit=limit,
            used=used,
            retry_after=oldest + window if full else None,
            window_hours=window // timedelta(hours=1),
        )


class InjectRequest(Frozen):
    anomalies: tuple[AnomalyType, ...] = Field(min_length=1, max_length=MAX_ANOMALIES)

    @field_validator("anomalies")
    @classmethod
    def _distinct(cls, value: tuple[AnomalyType, ...]) -> tuple[AnomalyType, ...]:
        if len(set(value)) != len(value):
            raise ValueError("anomaly types must be distinct")
        return value


class DecisionRequest(Frozen):
    run_id: str = Field(pattern=RUN_ID_PATTERN)
    decision: Decision
    reason: str | None = Field(default=None, max_length=MAX_REASON_LENGTH)

    _clean = field_validator("reason", mode="before")(clean_reason)
