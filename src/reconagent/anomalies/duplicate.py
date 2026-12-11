"""Some receipts are loaded twice."""

import random
from collections.abc import Mapping, Sequence

from reconagent.anomalies.effect import AnomalyEffect, dates_of, outlets_of
from reconagent.domain.transactions import StagingRow

OUTLETS_AFFECTED = 3
DUPLICATE_SHARE = 0.02


def apply(
    rows: Sequence[StagingRow], outlet_map: Mapping[str, str], rng: random.Random
) -> AnomalyEffect:
    chosen = rng.sample(outlets_of(rows), min(OUTLETS_AFFECTED, len(outlets_of(rows))))
    copies: list[StagingRow] = []
    for outlet in sorted(chosen):
        own = [row for row in rows if row.outlet_code == outlet]
        copies += rng.sample(own, max(1, round(len(own) * DUPLICATE_SHARE)))
    return AnomalyEffect(
        rows=[*rows, *copies],
        outlet_map=dict(outlet_map),
        outlets=outlets_of(copies),
        dates=dates_of(copies),
        details={"duplicated_rows": len(copies)},
    )
