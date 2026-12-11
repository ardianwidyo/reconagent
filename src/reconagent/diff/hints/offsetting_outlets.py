"""Network total matches while two outlets differ by the same amount with opposite signs."""

from collections import defaultdict
from decimal import Decimal

from reconagent.diff.compare import deltas, is_discrepancy
from reconagent.diff.evidence import cell_evidence
from reconagent.domain.findings import Hint, HintEntities, Profile


def detect(profile: Profile, dataset: str) -> list[Hint]:
    by_cell: dict[tuple, dict[str, Decimal]] = defaultdict(dict)
    for (day, outlet, product), (_, _, delta) in deltas(profile).items():
        if is_discrepancy(delta):
            by_cell[(day, product)][outlet] = delta.amount
    pairs: dict[tuple, list] = defaultdict(list)
    for (day, product), outlets in by_cell.items():
        if sum(outlets.values()) != 0:
            continue
        for outlet, amount in outlets.items():
            if amount >= 0:
                continue
            partner = next((o for o, v in sorted(outlets.items()) if v == -amount), None)
            if partner:
                pairs[tuple(sorted((outlet, partner)))].append((day, product, -amount))
    return [_hint(pair, items, dataset) for pair, items in sorted(pairs.items())]


def _hint(pair: tuple[str, ...], items: list, dataset: str) -> Hint:
    days = sorted({day for day, _, _ in items})
    return Hint(
        hint_type="offsetting_outlets",
        entities=HintEntities(
            outlet_codes=pair, business_dates=tuple(days),
            product_codes=tuple(sorted({p for _, p, _ in items})),
        ),
        metrics={"offset_amount": sum(amount for _, _, amount in items)},
        evidence=cell_evidence(dataset, days[0], end=days[-1]),
    )
