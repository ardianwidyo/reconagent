"""Cell-by-cell comparison: delta = warehouse - source."""

from datetime import date
from decimal import Decimal

from reconagent.diff.evidence import cell_evidence
from reconagent.diff.thresholds import AMOUNT_TOLERANCE, LITER_TOLERANCE
from reconagent.domain.findings import Discrepancy, Measures, Profile, ProfileCell

Key = tuple[date, str, str]
ZERO = Measures(txn_count=0, liters=Decimal(0), amount=Decimal(0))


def index(cells: tuple[ProfileCell, ...]) -> dict[Key, Measures]:
    return {
        (c.business_date, c.outlet_code, c.product_code): Measures(
            txn_count=c.txn_count, liters=c.liters, amount=c.amount
        )
        for c in cells
    }


def subtract(warehouse: Measures, source: Measures) -> Measures:
    return Measures(
        txn_count=warehouse.txn_count - source.txn_count,
        liters=warehouse.liters - source.liters,
        amount=warehouse.amount - source.amount,
    )


def deltas(profile: Profile) -> dict[Key, tuple[Measures, Measures, Measures]]:
    """All keys of either side mapped to (source, warehouse, delta)."""
    source, warehouse = index(profile.source), index(profile.warehouse)
    result = {}
    for key in sorted(source.keys() | warehouse.keys()):
        before, after = source.get(key, ZERO), warehouse.get(key, ZERO)
        result[key] = (before, after, subtract(after, before))
    return result


def is_discrepancy(delta: Measures) -> bool:
    return abs(delta.amount) >= AMOUNT_TOLERANCE or abs(delta.liters) >= LITER_TOLERANCE


def compare(profile: Profile, dataset: str) -> tuple[Discrepancy, ...]:
    found = [
        Discrepancy(
            business_date=day, outlet_code=outlet, product_code=product,
            source=before, warehouse=after, delta=delta,
            evidence=cell_evidence(dataset, day, outlet, product),
        )
        for (day, outlet, product), (before, after, delta) in deltas(profile).items()
        if is_discrepancy(delta)
    ]
    return tuple(sorted(found, key=lambda d: -abs(d.delta.amount)))
