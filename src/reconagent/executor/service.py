"""Run one approved correction exactly once, then reconcile again to prove it."""

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from reconagent.adapters.ports import (
    RunStore,
    SourceReader,
    Tracer,
    WarehouseReader,
    WarehouseWriter,
)
from reconagent.diff.diff import run_diff
from reconagent.domain.execution import AppliedAction, ExecutionRecord
from reconagent.domain.findings import DiffResult, ProfileRequest
from reconagent.domain.runs import RunRecord, StepName, StepRecord
from reconagent.errors import ReconError, RunStateError, StaleApprovalError
from reconagent.executor.apply import apply_actions
from reconagent.executor.approval import load_run, proposal_sha256
from reconagent.executor.fingerprint import compute_staging_fingerprint
from reconagent.log import redact
from reconagent.pipeline.load import FACT_SQL
from reconagent.profiler.profiler import profile as run_profile

_LOG = logging.getLogger("reconagent.executor")


@dataclass(frozen=True)
class ExecutorDependencies:
    source: SourceReader
    reader: WarehouseReader
    writer: WarehouseWriter
    store: RunStore
    tracer: Tracer
    secrets: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Outcome:
    applied: tuple[AppliedAction, ...] = ()
    after: DiffResult | None = None
    steps: tuple[StepRecord, ...] = ()
    failure: str | None = None


def execute_run(deps: ExecutorDependencies, run_id: str) -> RunRecord:
    record, snapshot = load_run(deps.store, run_id)
    if record.status != "approved":
        raise RunStateError(f"run {run_id} is not in status 'approved' ({record.status})")
    started = datetime.now(UTC)
    claimed = record.model_copy(update={"status": "executing", "updated_at": started})
    deps.store.transition(run_id, "approved", claimed, snapshot)
    if record.trace_id:
        deps.tracer.resume_trace(record.trace_id, record.trace_url)
    outcome = _execute(deps, claimed)
    finished = _finished_record(claimed, outcome, started)
    deps.store.transition(run_id, "executing", finished, snapshot)
    for step in outcome.steps:
        deps.store.save_step(step)
        deps.tracer.log_span(
            f"step.{step.step_name}",
            {"status": step.status, "duration_ms": step.duration_ms},
        )
    deps.tracer.finish_trace(finished.status, {})
    return finished


def _execute(deps: ExecutorDependencies, record: RunRecord) -> _Outcome:
    """Never raises: after the claim every failure must be recorded on the run."""
    applied: tuple[AppliedAction, ...] = ()
    steps: tuple[StepRecord, ...] = ()
    name: StepName = "executor"
    began = datetime.now(UTC), time.monotonic()
    try:
        _verify_approval(deps, record)
        dataset = deps.writer.dataset
        for done in apply_actions(
            record.fix_proposal, deps.source, deps.writer, dataset, record.range
        ):
            applied = (*applied, done)
        deps.writer.execute_ctas(FACT_SQL.format(dataset=dataset))
        output = {"actions": len(applied), "rows_written": sum(a.rows_written for a in applied)}
        steps = (_step(record.run_id, name, began, output=output),)
        name, began = "rereconcile", (datetime.now(UTC), time.monotonic())
        request = ProfileRequest(start_date=record.range.start, end_date=record.range.end)
        after = run_diff(run_profile(deps.source, deps.reader, request), deps.reader.dataset)
        remaining = {"discrepancy_count": after.totals.discrepancy_count}
        steps = (*steps, _step(record.run_id, name, began, output=remaining))
        return _Outcome(applied=applied, after=after, steps=steps)
    except Exception as error:
        _LOG.error("execution of %s failed", record.run_id, exc_info=error)
        reason = _reason(error, deps.secrets)
        steps = (*steps, _step(record.run_id, name, began, error=reason))
        return _Outcome(applied=applied, steps=steps, failure=reason)


def _verify_approval(deps: ExecutorDependencies, record: RunRecord) -> None:
    approval, proposal = record.approval, record.fix_proposal
    if approval is None or approval.decision != "approve" or proposal is None:
        raise StaleApprovalError("run has no approval for a correction")
    if proposal_sha256(proposal) != approval.proposal_sha256:
        raise StaleApprovalError("koreksi berubah sejak disetujui")
    verified = record.staging_fingerprint
    if verified is None or not verified.matches(compute_staging_fingerprint(deps.reader)):
        raise StaleApprovalError("data berubah sejak verifikasi")


def _reason(error: Exception, secrets: tuple[str, ...]) -> str:
    # Messages of unknown errors may carry anything, so only their type is shown.
    if not isinstance(error, ReconError):
        return f"unexpected error ({type(error).__name__})"
    return redact(str(error), secrets)


def _step(
    run_id: str,
    name: StepName,
    began: tuple[datetime, float],
    *,
    output: dict[str, Any] | None = None,
    error: str | None = None,
) -> StepRecord:
    return StepRecord(
        run_id=run_id,
        step_name=name,
        attempt=1,
        status="failed" if error else "completed",
        duration_ms=int((time.monotonic() - began[1]) * 1000),
        output_json=output,
        error_message=error,
        started_at=began[0],
        finished_at=datetime.now(UTC),
    )


def _finished_record(record: RunRecord, outcome: _Outcome, started: datetime) -> RunRecord:
    if outcome.failure:
        status = "execution_failed"
    else:
        status = "resolved" if outcome.after.totals.discrepancy_count == 0 else "unresolved"
    now = datetime.now(UTC)
    execution = ExecutionRecord(
        status=status,
        applied_actions=outcome.applied,
        before_totals=record.diff_result.totals,
        after_diff=outcome.after,
        failure_reason=outcome.failure,
        started_at=started,
        finished_at=now,
    )
    return record.model_copy(update={
        "status": status,
        "execution": execution,
        "steps": (*record.steps, *outcome.steps),
        "error_message": outcome.failure,
        "updated_at": now,
    })
