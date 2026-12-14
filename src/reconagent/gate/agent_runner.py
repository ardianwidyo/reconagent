"""Phase 2 agent gate evaluation: 6 anomalies x N seeds + N clean scenarios."""

import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta

from reconagent.adapters.ports import SourceWriter, TruthStore, WarehouseWriter
from reconagent.agents.service import AgentDependencies, start_run
from reconagent.anomalies.registry import REGISTRY
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.runs import AgentGateReport, AgentGateScenarioResult, ExpectedCause
from reconagent.domain.scenario import AnomalySpec, AnomalyType, GenerationConfig, ScenarioSpec
from reconagent.pipeline.service import generate_source, load_scenario


def run_agent_gate(
    *,
    seeds: Sequence[int],
    source_writer: SourceWriter,
    warehouse_writer: WarehouseWriter,
    truth_store: TruthStore,
    deps_factory: Callable[[ExpectedCause, str], AgentDependencies],
    days: int = 30,
    min_txn_per_day: int = 150,
    max_txn_per_day: int = 400,
) -> AgentGateReport:
    results: list[AgentGateScenarioResult] = []
    for seed in seeds:
        gen_cfg = GenerationConfig(
            seed=seed, days=days, min_txn_per_day=min_txn_per_day, max_txn_per_day=max_txn_per_day
        )
        generate_source(gen_cfg, source_writer, force=True)
        request = ProfileRequest(
            start_date=gen_cfg.start_date,
            end_date=gen_cfg.start_date + timedelta(days - 1),
        )
        results.append(
            _eval_one(
                seed=seed,
                expected="clean",
                request=request,
                source_writer=source_writer,
                warehouse_writer=warehouse_writer,
                truth_store=truth_store,
                deps_factory=deps_factory,
            )
        )
        for anomaly in REGISTRY:
            results.append(
                _eval_one(
                    seed=seed,
                    expected=anomaly.value,
                    request=request,
                    source_writer=source_writer,
                    warehouse_writer=warehouse_writer,
                    truth_store=truth_store,
                    deps_factory=deps_factory,
                )
            )
    return AgentGateReport.from_scenarios(
        generated_at=datetime.now(UTC),
        seeds=tuple(seeds),
        scenarios=tuple(results),
    )


def _eval_one(
    *,
    seed: int,
    expected: ExpectedCause,
    request: ProfileRequest,
    source_writer: SourceWriter,
    warehouse_writer: WarehouseWriter,
    truth_store: TruthStore,
    deps_factory: Callable[[ExpectedCause, str], AgentDependencies],
) -> AgentGateScenarioResult:
    anomalies = (
        () if expected == "clean"
        else (AnomalySpec(anomaly_type=AnomalyType(expected), anomaly_seed=seed),)
    )
    loaded = load_scenario(
        ScenarioSpec(seed=seed, anomalies=anomalies),
        source_writer,
        warehouse_writer,
        truth_store,
    )
    t0 = time.monotonic()
    deps = deps_factory(expected, loaded.scenario_id)
    run = start_run(deps, request)
    duration = round(time.monotonic() - t0, 3)
    diagnosed = run.finding.primary_cause if run.finding else None
    is_clean = expected == "clean"
    return AgentGateScenarioResult(
        scenario_id=loaded.scenario_id,
        seed=seed,
        expected_cause=expected,
        run_id=run.run_id,
        run_status=run.status,
        diagnosed_cause=diagnosed,
        diagnosis_correct=(run.status == "clean") if is_clean else (diagnosed == expected),
        verification_passed=(run.status == "clean") if is_clean else (
            run.verdict is not None and run.verdict.status == "approved"
        ),
        false_alarm=is_clean and run.status != "clean",
        llm_calls=run.budget_usage.llm_calls,
        total_tokens=run.budget_usage.total_tokens,
        duration_seconds=duration,
        retries=run.budget_usage.retries,
        fallback_used=run.budget_usage.fallback_used,
        trace_url=run.trace_url,
        error_message=run.error_message,
    )
