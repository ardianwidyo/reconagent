"""Differences concentrated in the early-morning WIB hours."""

from collections import defaultdict
from decimal import Decimal

from reconagent.diff.evidence import hourly_evidence
from reconagent.diff.thresholds import EARLY_HOUR_SHARE, EARLY_HOURS
from reconagent.domain.findings import Hint, HintEntities, Profile


def detect(profile: Profile, dataset: str) -> list[Hint]:
    delta: dict[tuple, Decimal] = defaultdict(Decimal)
    for cell in profile.warehouse_hourly:
        delta[(cell.business_date, cell.hour_wib, cell.outlet_code)] += cell.amount
    for cell in profile.source_hourly:
        delta[(cell.business_date, cell.hour_wib, cell.outlet_code)] -= cell.amount
    total = sum((abs(v) for v in delta.values()), Decimal(0))
    early = sum((abs(v) for k, v in delta.items() if k[1] in EARLY_HOURS), Decimal(0))
    if total == 0 or early / total < EARLY_HOUR_SHARE:
        return []
    touched = [k for k, v in delta.items() if v != 0]
    return [
        Hint(
            hint_type="hour_concentration",
            entities=HintEntities(
                outlet_codes=tuple(sorted({k[2] for k in touched})),
                business_dates=tuple(sorted({k[0] for k in touched})),
            ),
            metrics={"share_hours_0_6": (early / total).quantize(Decimal("0.001"))},
            evidence=hourly_evidence(dataset, profile.request),
        )
    ]
