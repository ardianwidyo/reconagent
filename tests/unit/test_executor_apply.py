"""Only validated, staging-only writes ever reach the warehouse (T031)."""

import pytest
from executor_support import checksums, staging
from phase3_support import REQUEST, awaiting_run

from reconagent.domain.agents import FixAction, FixProposal
from reconagent.domain.findings import DateRange
from reconagent.errors import ReconError
from reconagent.executor.apply import apply_actions

STAGING = "recon_wh.stg_pos_transactions"
REQUEST_RANGE = DateRange(start=REQUEST.start_date, end=REQUEST.end_date)


def _proposal(*actions: FixAction) -> FixProposal:
    return FixProposal(
        summary="test", actions=actions, total_estimated_rows=1, dry_run_passed=True
    )


def _action(kind: str, sql: str, target: str = STAGING) -> FixAction:
    return FixAction(
        kind=kind, target_table=target, sql=sql, dialect="duckdb", description="x",
        estimated_affected_rows=1,
    )


def _apply(scenario, proposal, period=None):
    period = period or REQUEST_RANGE
    return tuple(
        apply_actions(proposal, scenario.db, scenario.db, scenario.db.dataset, period)
    )


def test_staging_ctas_rewrites_staging_and_reports_rows():
    scenario, record = awaiting_run("duplicate")
    before = staging(scenario)
    (applied,) = _apply(scenario, record.fix_proposal)
    assert applied.kind == "staging_ctas"
    assert applied.rows_written == staging(scenario)[0] < before[0]
    assert len(applied.sql_sha256) == 64


def test_backfill_appends_only_the_missing_rows():
    scenario, record = awaiting_run("failed_batch")
    before = staging(scenario)
    (applied,) = _apply(scenario, record.fix_proposal)
    assert applied.kind == "backfill_batch"
    assert applied.rows_written > 0
    assert staging(scenario)[0] == before[0] + applied.rows_written
    (again,) = _apply(scenario, record.fix_proposal)
    assert again.rows_written == 0


@pytest.mark.parametrize(
    "action",
    [
        _action("staging_ctas", "DROP TABLE recon_wh.stg_pos_transactions"),
        _action("staging_ctas", "CREATE OR REPLACE TABLE pos.outlet AS SELECT 1 AS a"),
        _action(
            "staging_ctas",
            "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS SELECT * FROM truth.scenario",
        ),
        _action("backfill_batch", "DELETE FROM pos.pos_transactions"),
        _action("backfill_batch", "SELECT scenario_id AS transaction_id FROM truth.scenario"),
        _action("backfill_batch", "SELECT outlet_code FROM pos.pos_transactions"),
        _action(
            "backfill_batch",
            "SELECT transaction_id FROM pos.pos_transactions",
            target="other.recon_wh.stg_pos_transactions",
        ),
    ],
)
def test_a_bad_action_is_refused_before_anything_is_written(action):
    scenario, record = awaiting_run("duplicate")
    good = record.fix_proposal.actions[0]
    before = (staging(scenario), checksums(scenario))
    with pytest.raises(ReconError):
        _apply(scenario, _proposal(good, action))
    assert (staging(scenario), checksums(scenario)) == before
