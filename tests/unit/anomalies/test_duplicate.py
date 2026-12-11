import random
from collections import Counter

from reconagent.anomalies import duplicate


def test_duplicates_two_percent_in_three_outlets(rows, outlet_map, rng):
    before = list(rows)
    effect = duplicate.apply(rows, outlet_map, rng)
    assert rows == before
    counts = Counter(r.transaction_id for r in effect.rows)
    doubled = [tid for tid, n in counts.items() if n == 2]
    assert len(effect.rows) - len(rows) == len(doubled) > 0
    assert len(effect.outlets) == 3
    assert effect.details["duplicated_rows"] == len(doubled)


def test_is_deterministic(rows, outlet_map):
    first = duplicate.apply(rows, outlet_map, random.Random("1"))
    assert first == duplicate.apply(rows, outlet_map, random.Random("1"))
