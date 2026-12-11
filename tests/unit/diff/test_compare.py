from datetime import timedelta

from diff_support import DAY, cell

from reconagent.diff.compare import compare


def test_clean_profile_has_no_discrepancy(make_profile):
    cells = [cell("NF-001")]
    assert compare(make_profile(cells, cells), "recon_wh") == ()


def test_delta_is_warehouse_minus_source_with_tolerance(make_profile):
    source = [cell("NF-001"), cell("NF-002")]
    warehouse = [cell("NF-001", amount="999999.50"), cell("NF-002", amount="999990")]
    found = compare(make_profile(source, warehouse), "recon_wh")
    assert [d.outlet_code for d in found] == ["NF-002"]
    assert str(found[0].delta.amount) == "-10"


def test_one_sided_cells_count_as_zero_and_are_ordered_by_size(make_profile):
    source = [cell("NF-001", amount="5000")]
    warehouse = [cell("NF-002", DAY + timedelta(1), amount="90000")]
    found = compare(make_profile(source, warehouse), "recon_wh")
    assert [d.outlet_code for d in found] == ["NF-002", "NF-001"]
    assert found[1].warehouse.amount == 0


def test_each_discrepancy_has_evidence_for_both_sides(make_profile):
    found = compare(make_profile([cell("NF-001")], []), "recon_wh")
    assert [e.dialect for e in found[0].evidence] == ["postgres", "bigquery"]
    assert "recon_wh.fact_sales_daily" in found[0].evidence[1].sql


def test_notes_warn_about_range_edges(make_profile):
    from reconagent.diff.diff import run_diff
    from reconagent.diff.notes import range_notes

    first = DAY - timedelta(1)
    result = run_diff(make_profile([cell("NF-001", first)], []), "recon_wh")
    assert any("widen" in note for note in range_notes(result))
    assert range_notes(run_diff(make_profile(), "recon_wh")) == [
        "no data in the requested range"
    ]
