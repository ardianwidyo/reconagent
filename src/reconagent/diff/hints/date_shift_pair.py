"""Day H is short and day H+1 has exactly the same surplus."""

from collections import defaultdict
from datetime import timedelta

from reconagent.diff.compare import deltas, is_discrepancy
from reconagent.diff.evidence import cell_evidence
from reconagent.domain.findings import Hint, HintEntities, Profile


def detect(profile: Profile, dataset: str) -> list[Hint]:
    changed = {k: v[2] for k, v in deltas(profile).items() if is_discrepancy(v[2])}
    pairs: dict[tuple, list] = defaultdict(list)
    for (day, outlet, product), delta in changed.items():
        following = changed.get((day + timedelta(1), outlet, product))
        if delta.amount < 0 and following is not None and (
            following.amount == -delta.amount and following.liters == -delta.liters
        ):
            pairs[(day, outlet)].append((product, following.amount))
    return [_hint(day, outlet, items, dataset) for (day, outlet), items in sorted(pairs.items())]


def _hint(day, outlet: str, items: list, dataset: str) -> Hint:
    nxt = day + timedelta(1)
    return Hint(
        hint_type="date_shift_pair",
        entities=HintEntities(
            outlet_codes=(outlet,), business_dates=(day, nxt),
            product_codes=tuple(sorted(p for p, _ in items)),
        ),
        metrics={"pair_amount": sum(amount for _, amount in items)},
        evidence=cell_evidence(dataset, day, outlet, end=nxt),
    )
