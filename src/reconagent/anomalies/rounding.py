"""The price per liter is rounded before it is multiplied by the volume."""

import random
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal

from reconagent.anomalies.effect import AnomalyEffect, dates_of, outlets_of
from reconagent.domain.transactions import StagingRow, money


def apply(
    rows: Sequence[StagingRow], outlet_map: Mapping[str, str], rng: random.Random
) -> AnomalyEffect:
    result = [
        row.model_copy(
            update={"amount": money(
                row.price_per_liter.quantize(Decimal(1), rounding=ROUND_HALF_UP) * row.liters
            )}
        )
        for row in rows
    ]
    return AnomalyEffect(
        rows=result,
        outlet_map=dict(outlet_map),
        outlets=outlets_of(rows),
        dates=dates_of(rows),
        details={"affected_rows": len(rows)},
    )
