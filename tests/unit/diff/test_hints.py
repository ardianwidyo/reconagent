from datetime import timedelta

import pytest
from diff_support import DAY, OUTLETS, DuplicateGroup, cell, hourly

from reconagent.diff.diff import build_hints

NEXT = DAY + timedelta(1)


def kinds(profile):
    return {hint.hint_type for hint in build_hints(profile, "recon_wh")}


def test_clean_data_gives_no_hint(make_profile):
    cells = [cell(o) for o in OUTLETS]
    assert kinds(make_profile(cells, cells)) == set()


def test_duplicate_ids(make_profile):
    group = DuplicateGroup(business_date=DAY, outlet_code="NF-001", transaction_id="t1", copies=2)
    hints = build_hints(make_profile(duplicates=[group]), "recon_wh")
    assert [h.hint_type for h in hints] == ["duplicate_ids"]
    assert hints[0].metrics["duplicate_count"] == 1
    assert hints[0].entities.transaction_ids == ("t1",)


@pytest.mark.parametrize(("early", "late", "expected"), [(900, 100, True), (500, 500, False)])
def test_hour_concentration(make_profile, early, late, expected):
    source = [hourly("NF-001", 2, "1000"), hourly("NF-001", 15, "1000")]
    warehouse = [hourly("NF-001", 2, str(1000 - early)), hourly("NF-001", 15, str(1000 - late))]
    found = kinds(make_profile(source_hourly=source, warehouse_hourly=warehouse))
    assert ("hour_concentration" in found) is expected


def test_date_shift_pair_needs_exact_opposite_values(make_profile):
    source = [cell("NF-001"), cell("NF-001", NEXT)]
    moved = [cell("NF-001", NEXT, amount="2000000", liters="200", count=20)]
    assert "date_shift_pair" in kinds(make_profile(source, moved))
    unequal = [cell("NF-001", NEXT, amount="1900000", liters="190", count=19)]
    assert "date_shift_pair" not in kinds(make_profile(source, unequal))


def test_missing_batch(make_profile):
    source = [cell("NF-001"), cell("NF-002")]
    assert "missing_batch" in kinds(make_profile(source, [cell("NF-002")]))


def test_offsetting_outlets(make_profile):
    source = [cell("NF-001"), cell("NF-002")]
    swapped = [
        cell("NF-001", amount="700000", liters="70"),
        cell("NF-002", amount="1300000", liters="130"),
    ]
    assert "offsetting_outlets" in kinds(make_profile(source, swapped))
    one_sided = [cell("NF-001", amount="700000", liters="70"), cell("NF-002")]
    assert "offsetting_outlets" not in kinds(make_profile(source, one_sided))


@pytest.mark.parametrize(("changed", "expected"), [(4, True), (1, False)])
def test_small_widespread(make_profile, changed, expected):
    source = [cell(o) for o in OUTLETS]
    warehouse = [
        cell(o, amount="1000200") if i < changed else cell(o) for i, o in enumerate(OUTLETS)
    ]
    assert ("small_widespread" in kinds(make_profile(source, warehouse))) is expected


def test_large_differences_are_not_small(make_profile):
    source = [cell(o) for o in OUTLETS]
    warehouse = [cell(o, amount="1500000") for o in OUTLETS]
    assert "small_widespread" not in kinds(make_profile(source, warehouse))
