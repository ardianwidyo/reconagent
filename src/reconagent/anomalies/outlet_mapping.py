"""A legacy outlet code is mapped to the wrong outlet in the ETL master data."""

import random
from collections.abc import Mapping, Sequence

from reconagent.anomalies.effect import AnomalyEffect, dates_of
from reconagent.domain.transactions import StagingRow


def apply(
    rows: Sequence[StagingRow], outlet_map: Mapping[str, str], rng: random.Random
) -> AnomalyEffect:
    legacy = sorted(code for code, outlet in outlet_map.items() if code != outlet)
    code = rng.choice(legacy)
    origin = outlet_map[code]
    owners_of_legacy = {outlet_map[c] for c in legacy}
    target = rng.choice(sorted(set(outlet_map.values()) - owners_of_legacy))
    result, moved = [], []
    for row in rows:
        if row.pos_outlet_code == code:
            batch = f"{target}-{row.business_date:%Y%m%d}"
            row = row.model_copy(update={"outlet_code": target, "batch_id": batch})
            moved.append(row)
        result.append(row)
    return AnomalyEffect(
        rows=result,
        outlet_map={**outlet_map, code: target},
        outlets=tuple(sorted((origin, target))),
        dates=dates_of(moved),
        details={"legacy_code": code, "from_outlet": origin, "to_outlet": target,
                 "moved_rows": len(moved)},
    )
