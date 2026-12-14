"""Approval rules: who may decide, from which status, and on which proposal (T019)."""

from datetime import UTC, datetime

import pytest
from phase3_support import awaiting_run

from reconagent.errors import RunStateError
from reconagent.executor.approval import approve, attach_fingerprint, proposal_sha256, reject

NOW = datetime(2026, 12, 14, tzinfo=UTC)


def _ready(cause: str = "duplicate"):
    scenario, record = awaiting_run(cause)
    return scenario, attach_fingerprint(scenario.store, record, scenario.db)


def test_proposal_hash_is_stable_and_follows_the_sql():
    _, record = awaiting_run("duplicate")
    proposal = record.fix_proposal
    assert proposal_sha256(proposal) == proposal_sha256(proposal.model_copy())
    action = proposal.actions[0].model_copy(update={"sql": proposal.actions[0].sql + " "})
    changed = proposal.model_copy(update={"actions": (action,)})
    assert proposal_sha256(changed) != proposal_sha256(proposal)


def test_fingerprint_is_attached_without_changing_status():
    scenario, record = _ready()
    assert record.status == "awaiting_approval"
    assert record.staging_fingerprint.row_count > 0
    assert scenario.store.get_run(record.run_id)[0].staging_fingerprint is not None


def test_approve_records_source_hash_and_step():
    scenario, record = _ready()
    approved = approve(scenario.store, record.run_id, "cli", NOW)
    assert approved.status == "approved"
    assert approved.approval.source == "cli"
    assert approved.approval.proposal_sha256 == proposal_sha256(record.fix_proposal)
    stored = scenario.store.get_run(record.run_id)[0]
    assert stored.steps[-1].step_name == "approval"


def test_approve_needs_a_staging_fingerprint():
    scenario, record = awaiting_run("duplicate")
    with pytest.raises(RunStateError, match="fingerprint"):
        approve(scenario.store, record.run_id, "cli", NOW)


@pytest.mark.parametrize("decide", ["approve", "reject"])
def test_a_run_can_only_be_decided_once(decide: str):
    scenario, record = _ready()
    reject(scenario.store, record.run_id, "ui", None, NOW)
    with pytest.raises(RunStateError, match="awaiting_approval"):
        if decide == "approve":
            approve(scenario.store, record.run_id, "ui", NOW)
        else:
            reject(scenario.store, record.run_id, "ui", None, NOW)


def test_reason_is_cleaned_and_bounded():
    scenario, record = _ready()
    with pytest.raises(ValueError):
        reject(scenario.store, record.run_id, "ui", "x" * 501, NOW)
    rejected = reject(scenario.store, record.run_id, "ui", "  salah\x00 sumber\x1b \n", NOW)
    assert rejected.status == "rejected"
    assert rejected.approval.reason == "salah sumber"


def test_unknown_run_is_refused():
    scenario, _ = _ready()
    with pytest.raises(RunStateError, match="not found"):
        approve(scenario.store, "run_000000000000", "ui", NOW)


def test_automatic_approval_is_refused_outside_the_benchmark():
    scenario, record = _ready()
    with pytest.raises(RunStateError, match="benchmark"):
        approve(scenario.store, record.run_id, "bench_auto", NOW)
