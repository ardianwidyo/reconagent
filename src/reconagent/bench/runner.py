"""Run every scenario end to end and record what happened, good or bad.

This is the only place that approves a correction without a person; it only ever does so for
runs it started itself (FR-027).
"""

import logging
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from reconagent.adapters.ports import SourceWriter, TruthStore, WarehouseWriter
from reconagent.agents.service import AgentDependencies, start_run
from reconagent.anomalies.registry import REGISTRY
from reconagent.bench.report import summarize
from reconagent.domain.bench import (
    BenchModels,
    BenchResults,
    BenchScenarioResult,
    BenchTargets,
)
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.runs import ExpectedCause, RunRecord
from reconagent.domain.scenario import AnomalySpec, AnomalyType, GenerationConfig, ScenarioSpec
from reconagent.errors import ReconError
from reconagent.executor.approval import approve, attach_fingerprint
from reconagent.executor.service import ExecutorDependencies, execute_run
from reconagent.log import redact
from reconagent.pipeline.service import generate_source, load_scenario
from reconagent.reporter.service import ReporterDependencies, report_run

_LOG = logging.getLogger("reconagent.bench")


@dataclass(frozen=True)
class BenchDependencies:
    source_writer: SourceWriter
    warehouse_writer: WarehouseWriter
    truth: TruthStore
    agents: Callable[[ExpectedCause, str], AgentDependencies]
    executor: ExecutorDependencies
    secrets: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Attempt:
    scenario_id: str | None = None
    run: RunRecord | None = None
    error: str | None = None


def run_bench(
    deps: BenchDependencies,
    *,
    seeds: Sequence[int],
    out: Path,
    models: BenchModels,
    git_commit: str,
    resume: bool = False,
    reporter: Callable[[str], object] | None = None,
    days: int = 30,
    min_txn_per_day: int = 150,
    max_txn_per_day: int = 400,
) -> BenchResults:
    previous = _load_previous(out) if resume else None
    done = previous.scenarios if previous else ()
    all_seeds = tuple(dict.fromkeys((*(previous.seeds if previous else ()), *seeds)))
    header = dict(models=models, git_commit=git_commit, seeds=all_seeds)
    finished = {item.scenario_key for item in done}
    causes: tuple[ExpectedCause, ...] = ("clean", *(kind.value for kind in REGISTRY))
    for seed in seeds:
        todo = [cause for cause in causes if f"{seed}:{cause}" not in finished]
        if not todo:
            continue
        config = GenerationConfig(
            seed=seed, days=days,
            min_txn_per_day=min_txn_per_day, max_txn_per_day=max_txn_per_day,
        )
        generate_source(config, deps.source_writer, force=True)
        request = ProfileRequest(
            start_date=config.start_date,
            end_date=config.start_date + timedelta(days - 1),
        )
        for cause in todo:
            done = (*done, _run_one(deps, seed, cause, request, reporter))
            _write(out, _results(done, header))
    return _results(done, header)


def _run_one(
    deps: BenchDependencies,
    seed: int,
    cause: ExpectedCause,
    request: ProfileRequest,
    reporter: Callable[[str], object] | None,
) -> BenchScenarioResult:
    started = time.monotonic()
    attempt = _attempt(deps, seed, cause, request, reporter)
    duration = round(time.monotonic() - started, 3)
    _LOG.info("scenario %s:%s finished in %.1fs", seed, cause, duration)
    return _result(seed, cause, attempt, duration)


def _attempt(
    deps: BenchDependencies,
    seed: int,
    cause: ExpectedCause,
    request: ProfileRequest,
    reporter: Callable[[str], object] | None,
) -> _Attempt:
    scenario_id, run = None, None
    try:
        anomalies = (
            () if cause == "clean"
            else (AnomalySpec(anomaly_type=AnomalyType(cause), anomaly_seed=seed),)
        )
        scenario_id = load_scenario(
            ScenarioSpec(seed=seed, anomalies=anomalies),
            deps.source_writer, deps.warehouse_writer, deps.truth,
        ).scenario_id
        agents = deps.agents(cause, scenario_id)
        run = start_run(agents, request, origin="bench")
        if run.status == "awaiting_approval":
            attach_fingerprint(agents.store, run, agents.warehouse)
            approve(agents.store, run.run_id, "bench_auto", datetime.now(UTC))
            run = execute_run(deps.executor, run.run_id)
            _report(deps, run, reporter)
    except Exception as error:
        # One broken scenario must not hide the others; it is recorded and counted.
        _LOG.error("scenario %s:%s failed", seed, cause, exc_info=error)
        known = isinstance(error, ReconError)
        message = str(error) if known else f"unexpected error ({type(error).__name__})"
        return _Attempt(scenario_id, run, redact(message, deps.secrets))
    return _Attempt(scenario_id, run, redact(run.error_message or "", deps.secrets) or None)


def _report(
    deps: BenchDependencies, run: RunRecord, reporter: Callable[[str], object] | None
) -> None:
    """Off by default, so a benchmark does not open thirty issues."""
    if run.status not in ("resolved", "unresolved"):
        return
    if reporter is not None:
        reporter(run.run_id)
        return
    quiet = ReporterDependencies(
        store=deps.executor.store, tracer=deps.executor.tracer, issues=None
    )
    report_run(quiet, run.run_id)


def _result(
    seed: int, cause: ExpectedCause, attempt: _Attempt, duration: float
) -> BenchScenarioResult:
    run = attempt.run
    clean = cause == "clean"
    diff = run.diff_result if run else None
    differs = diff is not None and diff.totals.discrepancy_count > 0
    execution = run.execution if run else None
    after = execution.after_diff if execution else None
    diagnosed = run.finding.primary_cause if run and run.finding else None
    verified = run is not None and run.verdict is not None and run.verdict.status == "approved"
    matched = run is not None and run.status == "clean"
    usage = run.budget_usage if run else None
    return BenchScenarioResult(
        scenario_key=f"{seed}:{cause}",
        scenario_id=attempt.scenario_id,
        seed=seed,
        expected_cause=cause,
        run_id=run.run_id if run else None,
        run_status=run.status if run else None,
        diagnosed_cause=diagnosed,
        detected=not clean and differs,
        diagnosis_correct=matched if clean else diagnosed == cause,
        verification_passed=matched if clean else verified,
        execution_status=execution.status if execution else "not_executed",
        remaining_discrepancies=after.totals.discrepancy_count if after else None,
        remaining_amount_delta=after.totals.delta.amount if after else None,
        resolved=execution is not None and execution.status == "resolved",
        false_alarm=clean and differs,
        llm_calls=usage.llm_calls if usage else 0,
        total_tokens=usage.total_tokens if usage else 0,
        duration_seconds=duration,
        retries=usage.retries if usage else 0,
        fallback_used=usage.fallback_used if usage else False,
        recovered_from_error=(
            usage is not None
            and (usage.retries > 0 or usage.fallback_used)
            and run.status != "failed"
        ),
        trace_url=run.trace_url if run else None,
        error_message=attempt.error,
    )


def _results(scenarios: tuple[BenchScenarioResult, ...], header: dict) -> BenchResults:
    return BenchResults(
        generated_at=datetime.now(UTC),
        targets=BenchTargets(),
        summary=summarize(scenarios),
        scenarios=scenarios,
        **header,
    )


def _load_previous(out: Path) -> BenchResults | None:
    if not out.exists():
        return None
    try:
        return BenchResults.model_validate_json(out.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ReconError(f"cannot resume from {out.name}: {type(error).__name__}") from error


def _write(out: Path, results: BenchResults) -> None:
    """Replace the file in one step, so an interrupted benchmark never leaves half a file."""
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_name(f"{out.name}.tmp")
    partial.write_text(results.model_dump_json(indent=2) + "\n", encoding="utf-8")
    os.replace(partial, out)
