"""A correction may fix values but never lose rows or columns (security review H1)."""

import pytest
from executor_support import staging
from phase3_support import REQUEST, awaiting_run

from reconagent.agents.verifier import verify_proposal
from reconagent.domain.agents import FixAction
from reconagent.errors import ReconError, SqlGuardError
from reconagent.executor.apply import apply_actions
from reconagent.profiler.profiler import profile as run_profile

TABLE = "recon_wh.stg_pos_transactions"
HEAD = f"CREATE OR REPLACE TABLE {TABLE} AS "


def _ctas(body: str, head: str = HEAD) -> FixAction:
    return FixAction(
        kind="staging_ctas", target_table=TABLE, sql=head + body, dialect="duckdb",
        description="x", estimated_affected_rows=1,
    )


ALL = f"SELECT * FROM {TABLE}"


@pytest.mark.parametrize(
    "actions",
    [
        (_ctas(f"{ALL} WHERE 1 = 0"),),
        (_ctas(f"{ALL} WHERE outlet_code <> 'NF-001'"),),
        (_ctas(f"SELECT transaction_id, outlet_code, amount FROM {TABLE}"),),
        (_ctas(f"SELECT *, 1 AS extra FROM {TABLE}"),),
        (_ctas(f"{ALL} WHERE 1 = 0"), _ctas(ALL)),
        (_ctas(ALL, head=f"CREATE OR REPLACE TABLE {TABLE} PARTITION BY business_date AS "),),
    ],
)
def test_destructive_rewrites_are_refused_before_writing(actions):
    scenario, record = awaiting_run("duplicate")
    proposal = record.fix_proposal.model_copy(update={"actions": actions})
    before = staging(scenario)
    with pytest.raises(ReconError):
        tuple(apply_actions(
            proposal, scenario.db, scenario.db, scenario.db.dataset, record.range
        ))
    assert staging(scenario) == before


def test_rows_that_stay_outside_the_verified_dates_may_not_change():
    scenario, record = awaiting_run("duplicate")
    narrow = record.range.model_copy(update={"end": record.range.start})
    rewrite = _ctas(
        "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, liters, "
        "price_per_liter, amount + 1 AS amount, batch_id, business_date, load_date, scenario_id "
        f"FROM {TABLE}"
    )
    proposal = record.fix_proposal.model_copy(update={"actions": (rewrite,)})
    with pytest.raises(SqlGuardError, match="outside"):
        tuple(apply_actions(proposal, scenario.db, scenario.db, scenario.db.dataset, narrow))


def test_the_verifier_rejects_a_rewrite_that_would_empty_staging():
    scenario, record = awaiting_run("duplicate")
    proposal = record.fix_proposal.model_copy(
        update={"actions": (_ctas(f"{ALL} WHERE 1 = 0"),)}
    )
    before = staging(scenario)
    profile = run_profile(scenario.db, scenario.db, REQUEST)
    verdict = verify_proposal(scenario.db, scenario.db, profile, record.finding, proposal)
    assert verdict.status == "rejected"
    assert any("damage staging" in reason for reason in verdict.reasons)
    assert staging(scenario) == before
