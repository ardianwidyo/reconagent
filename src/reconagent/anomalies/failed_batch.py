"""One batch file never arrives."""

import random
from collections.abc import Mapping, Sequence

from reconagent.anomalies.effect import AnomalyEffect, batches
from reconagent.domain.transactions import StagingRow


def apply(
    rows: Sequence[StagingRow], outlet_map: Mapping[str, str], rng: random.Random
) -> AnomalyEffect:
    outlet, day = rng.choice(batches(rows))
    kept = [row for row in rows if (row.outlet_code, row.business_date) != (outlet, day)]
    return AnomalyEffect(
        rows=kept,
        outlet_map=dict(outlet_map),
        outlets=(outlet,),
        dates=(day,),
        details={"missing_rows": len(rows) - len(kept)},
    )
