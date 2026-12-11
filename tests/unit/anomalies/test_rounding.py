from collections import defaultdict
from decimal import Decimal

from reconagent.anomalies import rounding


def totals(rows):
    result = defaultdict(Decimal)
    for r in rows:
        result[(r.business_date, r.outlet_code)] += r.amount
    return result


def test_amount_uses_rounded_price_and_error_is_small(rows, outlet_map, rng):
    effect = rounding.apply(rows, outlet_map, rng)
    before, after = totals(rows), totals(effect.rows)
    for key, value in before.items():
        assert abs(after[key] - value) <= value * Decimal("0.001")
    differing = [k for k in before if abs(after[k] - before[k]) >= 1]
    assert len(differing) >= 0.9 * len(before)
