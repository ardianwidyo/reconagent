"""Approve, execute, re-reconcile: the correction must land and leave no difference (T032)."""

import json
from datetime import UTC, datetime

import pytest
from executor_support import approved_run, checksums, executor_deps
from fake_llm import FakeLLMClient
from phase3_support import REQUEST, agent_deps, build_scenario
from test_agent_graph import _fix_sql_for, _scripted_llm

from reconagent.adapters.ports import LLMResponse
from reconagent.agents.service import start_run
from reconagent.executor.approval import approve, attach_fingerprint
from reconagent.executor.service import execute_run

CAUSES = [
    "duplicate", "timezone_shift", "late_arrival", "failed_batch", "outlet_mapping", "rounding",
]


@pytest.mark.parametrize("cause", CAUSES)
def test_every_anomaly_ends_resolved_with_the_source_untouched(cause):
    scenario, record = approved_run(cause)
    before = checksums(scenario)
    done = execute_run(executor_deps(scenario), record.run_id)
    assert done.status == "resolved", done.error_message
    assert done.execution.after_diff.totals.discrepancy_count == 0
    assert done.execution.before_totals == record.diff_result.totals
    assert [s.step_name for s in done.steps][-2:] == ["executor", "rereconcile"]
    assert checksums(scenario) == before
    assert scenario.store.get_run(record.run_id)[0].status == "resolved"
    fact = scenario.db._execute("SELECT SUM(amount) FROM recon_wh.fact_sales_daily")[0][0]
    assert fact == done.execution.after_diff.totals.warehouse.amount


def test_a_partial_correction_ends_unresolved_with_the_rest_listed():
    scenario, record = approved_run("duplicate")
    action = record.fix_proposal.actions[0]
    noop = action.model_copy(update={
        "sql": "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
               "SELECT * FROM recon_wh.stg_pos_transactions",
    })
    _replace_proposal(scenario, record, noop)
    done = execute_run(executor_deps(scenario), record.run_id)
    assert done.status == "unresolved"
    assert done.execution.after_diff.discrepancies


def _replace_proposal(scenario, record, action):
    """Swap the approved SQL and re-sign it, as if this had been approved."""
    from reconagent.executor.approval import proposal_sha256

    proposal = record.fix_proposal.model_copy(update={"actions": (action,)})
    approval = record.approval.model_copy(update={"proposal_sha256": proposal_sha256(proposal)})
    stored, snapshot = scenario.store.get_run(record.run_id)
    scenario.store.save_run(
        stored.model_copy(update={"fix_proposal": proposal, "approval": approval}), snapshot
    )


def test_the_execution_is_traced_on_the_original_trace():
    scenario, record = approved_run("duplicate")
    execute_run(executor_deps(scenario), record.run_id)
    names = [event[0] if isinstance(event, tuple) else event for event in scenario.tracer.events]
    assert "trace_resume" in str(names)
    assert "step.rereconcile" in str(scenario.tracer.events)


def test_a_pair_of_anomalies_is_fixed_by_one_rewrite_and_one_backfill():
    scenario = build_scenario("outlet_mapping", "failed_batch")
    labels = {label.anomaly_type.value: label for label in scenario.truth.labels}
    actions = []
    for cause in ("outlet_mapping", "failed_batch"):
        only = scenario.truth.model_copy(update={"labels": (labels[cause],)})
        kind, sql = _fix_sql_for(cause, only)
        actions.append({
            "kind": kind, "target_table": "recon_wh.stg_pos_transactions", "sql": sql,
            "dialect": "duckdb", "description": cause, "estimated_affected_rows": 1,
            "dry_run_scanned_bytes": 0,
        })
    mapping = scenario.truth.model_copy(update={"labels": (labels["outlet_mapping"],)})
    root = _scripted_llm("outlet_mapping", mapping)._queue[0]
    fix = LLMResponse(
        text=json.dumps({"summary": "both", "actions": actions}), model="gemini-2.5-flash",
        input_tokens=10, output_tokens=10,
    )
    run = start_run(agent_deps(scenario, FakeLLMClient([root, fix])), REQUEST)
    assert run.status == "awaiting_approval", run.verdict
    attach_fingerprint(scenario.store, run, scenario.db)
    approve(scenario.store, run.run_id, "ui", datetime.now(UTC))
    done = execute_run(executor_deps(scenario), run.run_id)
    assert done.status == "resolved", done.error_message
    assert len(done.execution.applied_actions) == 2
