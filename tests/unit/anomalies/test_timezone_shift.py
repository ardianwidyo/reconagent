from datetime import timedelta

from reconagent.anomalies import timezone_shift
from reconagent.domain.transactions import wib_date, wib_hour


def test_only_early_morning_rows_move_one_day_back(rows, outlet_map, rng):
    effect = timezone_shift.apply(rows, outlet_map, rng)
    assert len(effect.rows) == len(rows)
    for original, shifted in zip(rows, effect.rows, strict=True):
        day = wib_date(original.txn_ts)
        expected = day - timedelta(1) if wib_hour(original.txn_ts) < 7 else day
        assert shifted.business_date == shifted.load_date == expected
