"""The business date is taken from UTC instead of WIB."""

import random
from collections.abc import Mapping, Sequence
from datetime import UTC

from reconagent.anomalies.effect import AnomalyEffect, dates_of, outlets_of
from reconagent.domain.transactions import StagingRow


def apply(
    rows: Sequence[StagingRow], outlet_map: Mapping[str, str], rng: random.Random
) -> AnomalyEffect:
    shifted, moved = [], []
    for row in rows:
        utc_day = row.txn_ts.astimezone(UTC).date()
        changed = row.model_copy(update={"business_date": utc_day, "load_date": utc_day})
        shifted.append(changed)
        if utc_day != row.business_date:
            moved.append(row)
    return AnomalyEffect(
        rows=shifted,
        outlet_map=dict(outlet_map),
        outlets=outlets_of(moved),
        dates=dates_of(moved),
        details={"moved_rows": len(moved)},
    )
