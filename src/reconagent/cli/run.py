"""CLI commands for Phase 2: `recon run` and `recon gate-agents`."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import typer

from reconagent.agents.service import (
    AgentDependencies,
    get_run,
    list_runs,
    resume_run,
    start_run,
)
from reconagent.cli import context
from reconagent.cli.output import emit, guarded
from reconagent.demo.replay import build_replay
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.runs import RunRecord
from reconagent.errors import ConfigError, GateFailed, ReconError
from reconagent.executor.approval import approve, attach_fingerprint, reject
from reconagent.executor.service import execute_run
from reconagent.gate.agent_runner import run_agent_gate
from reconagent.reporter.service import REPORTABLE, report_run

app = typer.Typer(no_args_is_help=True, help="Autonomous reconciliation runs (Phase 2).")


def _write_json(path: Path | None, payload: dict) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _format_run(record: RunRecord) -> str:
    lines = [
        f"run_id: {record.run_id}",
        f"status: {record.status}",
        f"range: {record.range.start.isoformat()}..{record.range.end.isoformat()}",
        f"budget: calls={record.budget_usage.llm_calls}/{record.budget_config.max_llm_calls}, "
        f"tokens={record.budget_usage.total_tokens}/{record.budget_config.max_total_tokens}, "
        f"elapsed={record.budget_usage.elapsed_seconds:.1f}s",
    ]
    if record.finding is not None:
        lines.append(f"primary_cause: {record.finding.primary_cause}")
    if record.verdict is not None:
        lines.append(
            f"verdict: {record.verdict.status} "
            f"(remaining_discrepancies={record.verdict.simulated_remaining_discrepancies})"
        )
    lines.extend(_format_decision(record))
    if record.trace_url:
        lines.append(f"trace: {record.trace_url}")
    if record.error_message:
        lines.append(f"error: {record.error_message}")
    return "\n".join(lines)


def _format_decision(record: RunRecord) -> list[str]:
    lines = []
    if record.approval is not None:
        reason = f", reason={record.approval.reason}" if record.approval.reason else ""
        lines.append(
            f"approval: {record.approval.decision} (source={record.approval.source}{reason})"
        )
    if record.execution is not None:
        lines.append(f"execution: {record.execution.status}")
        if record.execution.failure_reason:
            lines.append(f"failure: {record.execution.failure_reason}")
    if record.report is not None:
        url = f" {record.report.issue_url}" if record.report.issue_url else ""
        lines.append(f"report: {record.report.status}{url}")
    return lines


def _ready_for_approval(deps: AgentDependencies, record: RunRecord) -> RunRecord:
    if record.status != "awaiting_approval":
        return record
    return attach_fingerprint(deps.store, record, deps.warehouse)


def _parse_date(raw: str, flag: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError as error:
        raise ConfigError(f"invalid {flag} date: {raw!r} (expected YYYY-MM-DD)") from error


@app.command("start")
@guarded
def run_start(
    ctx: typer.Context,
    start: str = typer.Option(..., "--start", help="Start business date (YYYY-MM-DD)."),
    end: str = typer.Option(..., "--end", help="End business date (YYYY-MM-DD)."),
    out: Path | None = typer.Option(None, "--out", help="Write RunRecord JSON to file."),
) -> None:
    request = ProfileRequest(
        start_date=_parse_date(start, "--start"),
        end_date=_parse_date(end, "--end"),
    )
    cfg = context.settings()
    with context.hold_demo_lock(cfg, "run"):
        deps = context.agent_dependencies(cfg)
        record = _ready_for_approval(deps, start_run(deps, request))
    payload = record.model_dump(mode="json")
    _write_json(out, payload)
    emit(ctx, payload, _format_run(record))
    if record.status == "failed":
        raise ReconError(record.error_message or f"run {record.run_id} failed")


@app.command("resume")
@guarded
def run_resume(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Interrupted run_id to resume."),
    out: Path | None = typer.Option(None, "--out", help="Write RunRecord JSON to file."),
) -> None:
    cfg = context.settings()
    with context.hold_demo_lock(cfg, "run", run_id=run_id):
        deps = context.agent_dependencies(cfg)
        record = _ready_for_approval(deps, resume_run(deps, run_id))
    payload = record.model_dump(mode="json")
    _write_json(out, payload)
    emit(ctx, payload, _format_run(record))
    if record.status == "failed":
        raise ReconError(record.error_message or f"run {record.run_id} failed")


@app.command("approve")
@guarded
def run_approve(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Run waiting for approval."),
    no_report: bool = typer.Option(False, "--no-report", help="Do not open an issue."),
) -> None:
    cfg = context.settings()
    with context.hold_demo_lock(cfg, "execute", run_id=run_id):
        # Build first: a missing credential must not leave the run approved but never executed.
        deps = context.executor_dependencies(cfg)
        approve(deps.store, run_id, "cli", datetime.now(UTC))
        record = execute_run(deps, run_id)
        if record.status in REPORTABLE:
            record = report_run(
                context.reporter_dependencies(cfg), run_id, enabled=not no_report
            )
    emit(ctx, record.model_dump(mode="json"), _format_run(record))
    if record.status == "execution_failed":
        raise ReconError(record.error_message or f"execution of {run_id} failed")


@app.command("report")
@guarded
def run_report(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Resolved or unresolved run."),
) -> None:
    """Open the GitHub issue, or retry after a failure. Never opens a second one."""
    cfg = context.settings()
    cfg.require_reporter()
    record = report_run(context.reporter_dependencies(cfg), run_id)
    emit(ctx, record.model_dump(mode="json"), _format_run(record))
    if record.report.status == "failed":
        raise ReconError(record.report.error_message or "the issue could not be created")


@app.command("reject")
@guarded
def run_reject(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Run waiting for approval."),
    reason: str | None = typer.Option(None, "--reason", help="Why (max 500 characters)."),
) -> None:
    cfg = context.settings()
    record = reject(context.run_store(cfg), run_id, "cli", reason, datetime.now(UTC))
    emit(ctx, record.model_dump(mode="json"), _format_run(record))


@app.command("export")
@guarded
def run_export(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Resolved or unresolved run."),
    out: Path = typer.Option(..., "--out", help="Replay file, e.g. app/replay/name.json."),
) -> None:
    cfg = context.settings()
    record = get_run(context.run_store(cfg), run_id)
    replay = build_replay(record, cfg.secrets())
    _write_json(out, replay.model_dump(mode="json"))
    emit(ctx, {"run_id": run_id, "path": str(out)}, f"exported {run_id} to {out}")


@app.command("show")
@guarded
def run_show(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Run ID to inspect."),
) -> None:
    cfg = context.settings()
    record = get_run(context.run_store(cfg), run_id)
    emit(ctx, record.model_dump(mode="json"), _format_run(record))


@app.command("list")
@guarded
def run_list(
    ctx: typer.Context,
    limit: int = typer.Option(20, "--limit", min=1, max=200, help="Max runs to display."),
) -> None:
    cfg = context.settings()
    records = list_runs(context.run_store(cfg), limit=limit)
    payload = {"runs": [r.model_dump(mode="json") for r in records]}
    text = "\n".join(f"{r.run_id}  {r.status:<26}  {r.range.start}..{r.range.end}" for r in records)
    emit(ctx, payload, text or "(no runs)")


@guarded
def gate_agents(
    ctx: typer.Context,
    seeds: str = typer.Option("42", "--seeds", help="Comma-separated seeds."),
    out: Path | None = typer.Option(None, "--out", help="Write AgentGateReport JSON to file."),
) -> None:
    try:
        seed_list = tuple(int(part.strip()) for part in seeds.split(",") if part.strip())
    except ValueError as error:
        raise ConfigError(f"invalid --seeds: {seeds!r}") from error
    if not seed_list:
        raise ConfigError("--seeds must include at least one integer")
    cfg = context.settings()
    report = run_agent_gate(
        seeds=seed_list,
        source_writer=context.source_writer(cfg),
        warehouse_writer=context.warehouse_writer(cfg),
        truth_store=context.truth_store(cfg),
        deps_factory=lambda _cause, _scn: context.agent_dependencies(cfg),
    )
    payload = report.model_dump(mode="json")
    _write_json(out, payload)
    summary = (
        f"gate-agents: {'PASS' if report.passed else 'FAIL'} | "
        f"diagnosis={report.diagnosis_correct_count}/{report.anomaly_total}, "
        f"verified={report.verification_passed_count}/{report.anomaly_total}, "
        f"false_alarms={report.false_alarm_count}/{report.clean_total}"
    )
    emit(ctx, payload, summary)
    if not report.passed:
        raise GateFailed(summary)
