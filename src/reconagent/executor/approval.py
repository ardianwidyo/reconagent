"""The human gate: record a decision on a run that is waiting for one."""

import hashlib
import json
from datetime import datetime

from reconagent.adapters.ports import RunStore, WarehouseReader
from reconagent.domain.agents import FixProposal
from reconagent.domain.execution import ApprovalDecision, ApprovalSource, Decision
from reconagent.domain.runs import RunRecord, StepRecord
from reconagent.errors import RunStateError
from reconagent.executor.fingerprint import compute_staging_fingerprint

# Any other source is automatic and only valid for runs the benchmark itself started.
HUMAN_SOURCES: frozenset[str] = frozenset({"ui", "cli"})
AWAITING = "awaiting_approval"


def proposal_sha256(proposal: FixProposal) -> str:
    canonical = json.dumps(
        proposal.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_run(store: RunStore, run_id: str) -> tuple[RunRecord, dict]:
    stored = store.get_run(run_id)
    if stored is None:
        raise RunStateError(f"run not found: {run_id}")
    return stored


def _awaiting(store: RunStore, run_id: str) -> tuple[RunRecord, dict]:
    record, snapshot = load_run(store, run_id)
    if record.status != AWAITING or record.fix_proposal is None:
        raise RunStateError(f"run {run_id} is not in status '{AWAITING}' ({record.status})")
    return record, snapshot


def attach_fingerprint(
    store: RunStore, record: RunRecord, warehouse: WarehouseReader
) -> RunRecord:
    """Remember what staging looked like when the correction was verified."""
    _, snapshot = _awaiting(store, record.run_id)
    updated = record.model_copy(
        update={"staging_fingerprint": compute_staging_fingerprint(warehouse)}
    )
    return store.transition(record.run_id, AWAITING, updated, snapshot)


def approve(store: RunStore, run_id: str, source: ApprovalSource, now: datetime) -> RunRecord:
    record, snapshot = _awaiting(store, run_id)
    if source not in HUMAN_SOURCES and record.origin != "bench":
        raise RunStateError("automatic approval is only allowed for benchmark runs")
    if record.staging_fingerprint is None:
        raise RunStateError(f"run {run_id} has no staging fingerprint; start a new run")
    return _decide(store, record, snapshot, "approve", "approved", source, None, now)


def reject(
    store: RunStore,
    run_id: str,
    source: ApprovalSource,
    reason: str | None,
    now: datetime,
) -> RunRecord:
    record, snapshot = _awaiting(store, run_id)
    return _decide(store, record, snapshot, "reject", "rejected", source, reason, now)


def _decide(
    store: RunStore,
    record: RunRecord,
    snapshot: dict,
    decision: Decision,
    status: str,
    source: ApprovalSource,
    reason: str | None,
    now: datetime,
) -> RunRecord:
    approval = ApprovalDecision(
        decision=decision,
        source=source,
        proposal_sha256=proposal_sha256(record.fix_proposal),
        reason=reason,
        decided_at=now,
    )
    step = StepRecord(
        run_id=record.run_id, step_name="approval", attempt=1, status="completed",
        output_json={"decision": decision, "source": source},
        started_at=now, finished_at=now,
    )
    updated = record.model_copy(update={
        "status": status, "approval": approval,
        "steps": (*record.steps, step), "updated_at": now,
    })
    store.transition(record.run_id, AWAITING, updated, snapshot)
    store.save_step(step)
    return updated
