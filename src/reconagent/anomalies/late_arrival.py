"""One outlet batch arrives a day late and is booked on day H+1."""

import random
from collections.abc import Mapping, Sequence
from datetime import timedelta

from reconagent.anomalies.effect import AnomalyEffect, batches
from reconagent.domain.transactions import StagingRow


def apply(
    rows: Sequence[StagingRow], outlet_map: Mapping[str, str], rng: random.Random
) -> AnomalyEffect:
    last_day = max(row.business_date for row in rows)
    # Never the last day, so that H+1 stays inside the reconciled range.
    candidates = [b for b in batches(rows) if b[1] < last_day] or batches(rows)
    outlet, day = rng.choice(candidates)
    late = day + timedelta(days=1)
    moved = 0
    result = []
    for row in rows:
        if (row.outlet_code, row.business_date) == (outlet, day):
            row = row.model_copy(update={"business_date": late, "load_date": late})
            moved += 1
        result.append(row)
    return AnomalyEffect(
        rows=result,
        outlet_map=dict(outlet_map),
        outlets=(outlet,),
        dates=(day, late),
        details={"moved_rows": moved},
    )
