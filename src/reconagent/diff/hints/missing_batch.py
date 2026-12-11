"""An outlet-date exists in the source but has nothing in the warehouse."""

from collections import defaultdict
from decimal import Decimal

from reconagent.diff.evidence import cell_evidence
from reconagent.domain.findings import Hint, HintEntities, Profile


def detect(profile: Profile, dataset: str) -> list[Hint]:
    loaded = {(c.business_date, c.outlet_code) for c in profile.warehouse}
    missing: dict[tuple, list] = defaultdict(list)
    for cell in profile.source:
        key = (cell.business_date, cell.outlet_code)
        if key not in loaded:
            missing[key].append(cell)
    return [
        Hint(
            hint_type="missing_batch",
            entities=HintEntities(outlet_codes=(outlet,), business_dates=(day,)),
            metrics={
                "source_txn_count": sum(c.txn_count for c in cells),
                "source_amount": sum((c.amount for c in cells), Decimal(0)),
            },
            evidence=cell_evidence(dataset, day, outlet),
        )
        for (day, outlet), cells in sorted(missing.items())
    ]
