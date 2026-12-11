from reconagent.anomalies import failed_batch


def test_one_batch_disappears(rows, outlet_map, rng):
    effect = failed_batch.apply(rows, outlet_map, rng)
    missing = {r.batch_id for r in rows} - {r.batch_id for r in effect.rows}
    assert len(missing) == 1
    assert len(rows) - len(effect.rows) == sum(r.batch_id in missing for r in rows)
    assert len(effect.outlets) == len(effect.dates) == 1
