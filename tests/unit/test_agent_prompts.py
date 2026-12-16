"""Business rules the agent prompts must state; the LLM cannot infer them from schemas."""

from reconagent.agents.prompts import FIX_PROPOSER_SYSTEM, ROOT_CAUSE_SYSTEM


def test_root_cause_must_compare_the_outlet_master_with_the_etl_map():
    assert "pos.outlet.legacy_code" in ROOT_CAUSE_SYSTEM
    assert "recon_wh.dim_outlet_map" in ROOT_CAUSE_SYSTEM
    assert "system of record" in ROOT_CAUSE_SYSTEM


def test_fix_proposer_must_not_repair_outlets_from_the_etl_map():
    system = FIX_PROPOSER_SYSTEM.format(dataset="wh_test")

    assert "pos.outlet.legacy_code" in system
    assert "never join `wh_test.dim_outlet_map`" in system
    assert "CASE on pos_outlet_code" in system
