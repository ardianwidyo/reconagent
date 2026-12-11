from reconagent.anomalies import outlet_mapping


def test_one_legacy_code_points_to_another_outlet(rows, outlet_map, rng):
    effect = outlet_mapping.apply(rows, outlet_map, rng)
    changed = {k for k in outlet_map if outlet_map[k] != effect.outlet_map[k]}
    assert len(changed) == 1
    code = changed.pop()
    assert code.startswith("OLD-")
    assert sum(r.amount for r in effect.rows) == sum(r.amount for r in rows)
    origin = outlet_map[code]
    origin_days = {r.business_date for r in effect.rows if r.outlet_code == origin}
    assert origin_days == {r.business_date for r in rows}
