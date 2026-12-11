"""Tiny differences spread over most outlet-days."""

from collections import defaultdict
from decimal import Decimal

from reconagent.diff.evidence import cell_evidence
from reconagent.diff.thresholds import (
    AMOUNT_TOLERANCE,
    SMALL_OUTLET_DAY_SHARE,
    SMALL_RELATIVE_LIMIT,
)
from reconagent.domain.findings import Hint, HintEntities, Profile


def detect(profile: Profile, dataset: str) -> list[Hint]:
    source: dict[tuple, Decimal] = defaultdict(Decimal)
    delta: dict[tuple, Decimal] = defaultdict(Decimal)
    for cell in profile.source:
        source[(cell.business_date, cell.outlet_code)] += cell.amount
        delta[(cell.business_date, cell.outlet_code)] -= cell.amount
    for cell in profile.warehouse:
        delta[(cell.business_date, cell.outlet_code)] += cell.amount
    small = [
        key for key, value in delta.items()
        if AMOUNT_TOLERANCE <= abs(value) <= source.get(key, Decimal(0)) * SMALL_RELATIVE_LIMIT
    ]
    if not delta or Decimal(len(small)) / len(delta) < SMALL_OUTLET_DAY_SHARE:
        return []
    days = sorted({day for day, _ in small})
    return [
        Hint(
            hint_type="small_widespread",
            entities=HintEntities(
                outlet_codes=tuple(sorted({outlet for _, outlet in small})),
                business_dates=tuple(days),
            ),
            metrics={
                "outlet_days_affected": len(small),
                "outlet_days_total": len(delta),
                "net_amount": sum((delta[k] for k in small), Decimal(0)),
            },
            evidence=cell_evidence(dataset, days[0], end=days[-1]),
        )
    ]
