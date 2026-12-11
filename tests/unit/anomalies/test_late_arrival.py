from datetime import timedelta

from reconagent.anomalies import late_arrival


def test_exactly_one_batch_moves_to_next_day(rows, outlet_map, rng):
    effect = late_arrival.apply(rows, outlet_map, rng)
    moved = [
        (a, b) for a, b in zip(rows, effect.rows, strict=True) if a.business_date != b.business_date
    ]
    assert len({a.batch_id for a, _ in moved}) == 1
    batch = moved[0][0].batch_id
    assert len(moved) == sum(r.batch_id == batch for r in rows)
    assert all(b.business_date == b.load_date == a.business_date + timedelta(1) for a, b in moved)
    assert moved[0][0].business_date < max(r.business_date for r in rows)
