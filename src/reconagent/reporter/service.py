"""Open exactly one issue for a finished correction. A failure is only ever a warning."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from reconagent.adapters.github_issues import GitHubIssues, IssueRef
from reconagent.adapters.ports import RunStore, Tracer
from reconagent.domain.execution import ReportTicket
from reconagent.domain.runs import RunRecord, StepRecord
from reconagent.errors import ReporterError, RunStateError
from reconagent.log import redact
from reconagent.reporter.render import marker, render_issue

_LOG = logging.getLogger("reconagent.reporter")
REPORTABLE = ("resolved", "unresolved")
PENDING_STALE_AFTER = timedelta(seconds=60)


@dataclass(frozen=True)
class ReporterDependencies:
    store: RunStore
    tracer: Tracer
    issues: GitHubIssues | None
    secrets: tuple[str, ...] = ()


def report_run(deps: ReporterDependencies, run_id: str, *, enabled: bool = True) -> RunRecord:
    stored = deps.store.get_run(run_id)
    if stored is None:
        raise RunStateError(f"run not found: {run_id}")
    record, snapshot = stored
    if record.status not in REPORTABLE:
        raise RunStateError(f"run {run_id} has no correction to report ({record.status})")
    previous = record.report
    if previous is not None and previous.status == "created":
        return record
    _refuse_if_in_progress(previous)
    attempts = previous.attempts if previous else 0
    if not enabled or deps.issues is None:
        skipped = ReportTicket(status="skipped", attempts=attempts, updated_at=datetime.now(UTC))
        return _save(deps, record, snapshot, skipped, attempts)
    # The claim also stops a second caller: it expects the old number of attempts.
    pending = ReportTicket(status="pending", attempts=attempts + 1, updated_at=datetime.now(UTC))
    claimed = _save(deps, record, snapshot, pending, attempts)
    return _publish(deps, claimed, snapshot, pending.attempts)


def _refuse_if_in_progress(ticket: ReportTicket | None) -> None:
    if ticket is None or ticket.status != "pending":
        return
    if datetime.now(UTC) - ticket.updated_at < PENDING_STALE_AFTER:
        raise RunStateError("a report for this run is already in progress")


def _publish(
    deps: ReporterDependencies, record: RunRecord, snapshot: dict, attempts: int
) -> RunRecord:
    began = datetime.now(UTC)
    ref, error = _create_or_adopt(deps, record)
    now = datetime.now(UTC)
    ticket = ReportTicket(
        status="created" if ref else "failed",
        issue_number=ref.number if ref else None,
        issue_url=ref.url if ref else None,
        attempts=attempts,
        error_message=error,
        updated_at=now,
    )
    step = StepRecord(
        run_id=record.run_id, step_name="reporter", attempt=attempts,
        status="completed" if ref else "failed",
        duration_ms=int((now - began).total_seconds() * 1000),
        error_message=error, started_at=began, finished_at=now,
    )
    done = _save(deps, record, snapshot, ticket, attempts, step=step)
    deps.store.save_step(step)
    if record.trace_id:
        deps.tracer.resume_trace(record.trace_id, record.trace_url)
    deps.tracer.log_span("step.reporter", {"status": step.status})
    return done


def _create_or_adopt(
    deps: ReporterDependencies, record: RunRecord
) -> tuple[IssueRef | None, str | None]:
    try:
        existing = deps.issues.find_by_marker(marker(record.run_id))
        if existing is not None:
            return existing, None
        draft = render_issue(record, deps.secrets)
        return deps.issues.create_issue(draft.title, draft.body, draft.labels), None
    except Exception as error:
        # The correction already happened; a tracker problem must not undo or hide it.
        _LOG.warning("report for %s failed: %s", record.run_id, type(error).__name__)
        if isinstance(error, ReporterError):
            return None, redact(str(error), deps.secrets)
        return None, f"unexpected error ({type(error).__name__})"


def _save(
    deps: ReporterDependencies,
    record: RunRecord,
    snapshot: dict,
    ticket: ReportTicket,
    expected_attempts: int,
    *,
    step: StepRecord | None = None,
) -> RunRecord:
    changes: dict = {"report": ticket, "updated_at": ticket.updated_at}
    if step is not None:
        changes["steps"] = (*record.steps, step)
    return deps.store.transition(
        record.run_id, record.status, record.model_copy(update=changes), snapshot,
        expected_report_attempts=expected_attempts,
    )
