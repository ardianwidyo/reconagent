"""LangGraph multi-agent orchestration with bounded Verifier loop, checkpointing, and resume."""

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from reconagent.adapters.ports import LLMClient, RunStore, SourceReader, Tracer, WarehouseReader
from reconagent.agents.budget import RunBudget
from reconagent.agents.fix_proposer import run_fix_proposer
from reconagent.agents.llm import ResilientLLMRunner
from reconagent.agents.root_cause import run_root_cause
from reconagent.agents.verifier import verify_proposal
from reconagent.diff.diff import run_diff
from reconagent.domain.agents import (
    BudgetConfig,
    FixProposal,
    RootCauseFinding,
    VerificationVerdict,
)
from reconagent.domain.findings import DateRange, DiffResult, Profile, ProfileRequest
from reconagent.domain.runs import (
    MAX_VERIFIER_RETRIES,
    RunOrigin,
    RunRecord,
    RunStatus,
    StepName,
    StepRecord,
)
from reconagent.errors import BudgetExceededError, ReconError
from reconagent.profiler.profiler import profile as run_profile


@dataclass(frozen=True)
class GraphContext:
    source: SourceReader
    warehouse: WarehouseReader
    llm: LLMClient
    store: RunStore
    tracer: Tracer
    primary_model: str
    fallback_model: str
    budget_config: BudgetConfig
    sleep: Any = time.sleep


class ReconState(TypedDict, total=False):
    run_id: str
    origin: RunOrigin
    request: ProfileRequest
    next_step: StepName
    status: RunStatus
    verifier_retries: int
    verifier_feedback: tuple[str, ...]
    trace_id: str | None
    trace_url: str | None
    profile: Profile | None
    diff_result: DiffResult | None
    finding: RootCauseFinding | None
    evidence_samples: dict[str, list[dict[str, Any]]]
    fix_proposal: FixProposal | None
    verdict: VerificationVerdict | None
    steps: list[StepRecord]
    error_message: str | None
    created_at: datetime


def run_reconciliation_graph(
    ctx: GraphContext,
    initial_state: ReconState,
    budget: RunBudget,
) -> RunRecord:
    runner = ResilientLLMRunner(
        client=ctx.llm,
        primary_model=ctx.primary_model,
        fallback_model=ctx.fallback_model,
        budget=budget,
        tracer=ctx.tracer,
        sleep=ctx.sleep,
    )
    graph = _build_graph(ctx, runner, budget)
    # Visible before the first step finishes, so a UI can follow the run by its id.
    ctx.store.save_run(
        _state_to_record(initial_state, ctx.budget_config, budget), _snapshot(initial_state)
    )
    final_state: ReconState = graph.invoke(initial_state)
    record = _state_to_record(final_state, ctx.budget_config, budget)
    ctx.store.save_run(record, _snapshot(final_state))
    ctx.tracer.finish_trace(
        record.status,
        {
            "run_id": record.run_id,
            "llm_calls": record.budget_usage.llm_calls,
            "total_tokens": record.budget_usage.total_tokens,
            "verifier_retries": record.verifier_retries,
            "fallback_used": record.budget_usage.fallback_used,
        },
    )
    return record


def _build_graph(ctx: GraphContext, runner: ResilientLLMRunner, budget: RunBudget) -> Any:
    builder: StateGraph = StateGraph(ReconState)
    builder.add_node("profiler_diff", lambda s: _node_profiler_diff(s, ctx, budget))
    builder.add_node("root_cause", lambda s: _node_root_cause(s, ctx, runner, budget))
    builder.add_node("fix_proposer", lambda s: _node_fix_proposer(s, ctx, runner, budget))
    builder.add_node("verifier", lambda s: _node_verifier(s, ctx, budget))

    builder.add_conditional_edges(START, lambda s: s.get("next_step", "profiler_diff"))
    builder.add_conditional_edges("profiler_diff", _after_profiler_diff)
    builder.add_conditional_edges("root_cause", _after_root_cause)
    builder.add_conditional_edges("fix_proposer", _after_fix_proposer)
    builder.add_conditional_edges("verifier", _after_verifier)
    return builder.compile()


def _after_profiler_diff(state: ReconState) -> str:
    if state.get("status") != "running":
        return END
    return "root_cause"


def _after_root_cause(state: ReconState) -> str:
    if state.get("status") != "running":
        return END
    return "fix_proposer"


def _after_fix_proposer(state: ReconState) -> str:
    if state.get("status") != "running":
        return END
    return "verifier"


def _after_verifier(state: ReconState) -> str:
    if state.get("status") != "running":
        return END
    return "root_cause"


def _node_profiler_diff(state: ReconState, ctx: GraphContext, budget: RunBudget) -> ReconState:
    started = datetime.now(UTC)
    t0 = time.monotonic()
    attempt = _next_attempt(state, "profiler_diff")
    try:
        profile = run_profile(ctx.source, ctx.warehouse, state["request"])
        diff = run_diff(profile, ctx.warehouse.dataset)
    except ReconError as error:
        return _record_failure(state, ctx, budget, "profiler_diff", attempt, started, t0, error)
    step = _done_step(
        state["run_id"], "profiler_diff", attempt, started, t0,
        output={"discrepancy_count": diff.totals.discrepancy_count, "hints": len(diff.hints)},
    )
    status: RunStatus = "clean" if diff.totals.discrepancy_count == 0 else "running"
    updated: ReconState = {
        **state,
        "profile": profile,
        "diff_result": diff,
        "status": status,
        "next_step": "root_cause",
        "steps": [*state.get("steps", []), step],
    }
    _checkpoint(updated, step, ctx, budget)
    return updated


def _node_root_cause(
    state: ReconState, ctx: GraphContext, runner: ResilientLLMRunner, budget: RunBudget
) -> ReconState:
    started = datetime.now(UTC)
    t0 = time.monotonic()
    attempt = _next_attempt(state, "root_cause")
    diff = state["diff_result"]
    assert diff is not None
    try:
        result = run_root_cause(
            diff=diff,
            source=ctx.source,
            warehouse=ctx.warehouse,
            llm_runner=runner,
            tracer=ctx.tracer,
            verifier_feedback=state.get("verifier_feedback", ()),
        )
    except (BudgetExceededError, ReconError) as error:
        return _record_failure(state, ctx, budget, "root_cause", attempt, started, t0, error)
    step = _done_step(
        state["run_id"], "root_cause", attempt, started, t0,
        model_used=result.model_used,
        fallback_used=result.fallback_used,
        llm_calls=result.llm_calls,
        total_tokens=result.total_tokens,
        output={"primary_cause": result.finding.primary_cause},
    )
    updated: ReconState = {
        **state,
        "finding": result.finding,
        "evidence_samples": result.evidence_samples,
        "next_step": "fix_proposer",
        "steps": [*state.get("steps", []), step],
    }
    _checkpoint(updated, step, ctx, budget)
    return updated


def _node_fix_proposer(
    state: ReconState, ctx: GraphContext, runner: ResilientLLMRunner, budget: RunBudget
) -> ReconState:
    started = datetime.now(UTC)
    t0 = time.monotonic()
    attempt = _next_attempt(state, "fix_proposer")
    diff, finding = state["diff_result"], state["finding"]
    assert diff is not None and finding is not None
    try:
        result = run_fix_proposer(
            diff=diff,
            finding=finding,
            source=ctx.source,
            warehouse=ctx.warehouse,
            llm_runner=runner,
            tracer=ctx.tracer,
            verifier_feedback=state.get("verifier_feedback", ()),
            evidence_samples=state.get("evidence_samples"),
        )
    except (BudgetExceededError, ReconError) as error:
        return _record_failure(state, ctx, budget, "fix_proposer", attempt, started, t0, error)
    step = _done_step(
        state["run_id"], "fix_proposer", attempt, started, t0,
        model_used=result.model_used,
        fallback_used=result.fallback_used,
        llm_calls=result.llm_calls,
        total_tokens=result.total_tokens,
        output={
            "actions": len(result.proposal.actions),
            "dry_run_passed": result.proposal.dry_run_passed,
        },
    )
    updated: ReconState = {
        **state,
        "fix_proposal": result.proposal,
        "next_step": "verifier",
        "steps": [*state.get("steps", []), step],
    }
    _checkpoint(updated, step, ctx, budget)
    return updated


def _node_verifier(state: ReconState, ctx: GraphContext, budget: RunBudget) -> ReconState:
    started = datetime.now(UTC)
    t0 = time.monotonic()
    attempt = _next_attempt(state, "verifier")
    profile, finding, proposal = state["profile"], state["finding"], state["fix_proposal"]
    assert profile is not None and finding is not None and proposal is not None
    verdict = verify_proposal(ctx.source, ctx.warehouse, profile, finding, proposal)
    retries = state.get("verifier_retries", 0)
    if verdict.status == "approved":
        status: RunStatus = "awaiting_approval"
        next_retries = retries
        feedback: tuple[str, ...] = ()
    elif retries < MAX_VERIFIER_RETRIES:
        status = "running"
        next_retries = retries + 1
        feedback = verdict.reasons
    else:
        status = "needs_manual_investigation"
        next_retries = retries
        feedback = verdict.reasons
    step = _done_step(
        state["run_id"], "verifier", attempt, started, t0,
        output={
            "status": verdict.status,
            "remaining_discrepancies": verdict.simulated_remaining_discrepancies,
            "reasons": list(verdict.reasons),
        },
    )
    updated: ReconState = {
        **state,
        "verdict": verdict,
        "status": status,
        "verifier_retries": next_retries,
        "verifier_feedback": feedback,
        "next_step": "root_cause",
        "steps": [*state.get("steps", []), step],
    }
    _checkpoint(updated, step, ctx, budget)
    return updated


def _record_failure(
    state: ReconState,
    ctx: GraphContext,
    budget: RunBudget,
    step_name: StepName,
    attempt: int,
    started: datetime,
    t0: float,
    error: Exception,
) -> ReconState:
    status: RunStatus = "budget_exceeded" if isinstance(error, BudgetExceededError) else "failed"
    step = StepRecord(
        run_id=state["run_id"],
        step_name=step_name,
        attempt=attempt,
        status="failed",
        duration_ms=int((time.monotonic() - t0) * 1000),
        error_message=str(error),
        started_at=started,
        finished_at=datetime.now(UTC),
    )
    updated: ReconState = {
        **state,
        "status": status,
        "next_step": step_name,
        "error_message": str(error),
        "steps": [*state.get("steps", []), step],
    }
    _checkpoint(updated, step, ctx, budget)
    return updated


def _checkpoint(state: ReconState, step: StepRecord, ctx: GraphContext, budget: RunBudget) -> None:
    record = _state_to_record(state, ctx.budget_config, budget)
    ctx.store.save_run(record, _snapshot(state))
    ctx.store.save_step(step)
    ctx.tracer.log_span(
        f"step.{step.step_name}",
        {"attempt": step.attempt, "status": step.status, "duration_ms": step.duration_ms},
    )


def _done_step(
    run_id: str,
    step_name: StepName,
    attempt: int,
    started: datetime,
    t0: float,
    *,
    model_used: str | None = None,
    fallback_used: bool = False,
    llm_calls: int = 0,
    total_tokens: int = 0,
    output: dict[str, Any] | None = None,
) -> StepRecord:
    return StepRecord(
        run_id=run_id,
        step_name=step_name,
        attempt=attempt,
        status="completed",
        model_used=model_used,
        fallback_used=fallback_used,
        llm_calls=llm_calls,
        total_tokens=total_tokens,
        duration_ms=int((time.monotonic() - t0) * 1000),
        output_json=output,
        started_at=started,
        finished_at=datetime.now(UTC),
    )


def _next_attempt(state: ReconState, step_name: StepName) -> int:
    return sum(1 for s in state.get("steps", []) if s.step_name == step_name) + 1


def _state_to_record(state: ReconState, config: BudgetConfig, budget: RunBudget) -> RunRecord:
    req = state["request"]
    diff = state.get("diff_result")
    return RunRecord(
        run_id=state["run_id"],
        origin=state.get("origin", "cli"),
        range=DateRange(start=req.start_date, end=req.end_date),
        scenario_id=diff.scenario_id if diff else None,
        status=state.get("status", "running"),
        verifier_retries=state.get("verifier_retries", 0),
        budget_config=config,
        budget_usage=budget.usage,
        trace_id=state.get("trace_id"),
        trace_url=state.get("trace_url"),
        diff_result=diff,
        finding=state.get("finding"),
        fix_proposal=state.get("fix_proposal"),
        verdict=state.get("verdict"),
        steps=tuple(state.get("steps", [])),
        error_message=state.get("error_message"),
        created_at=state["created_at"],
        updated_at=datetime.now(UTC),
    )


def _snapshot(state: ReconState) -> dict[str, Any]:
    return {
        "next_step": state.get("next_step", "profiler_diff"),
        "verifier_feedback": list(state.get("verifier_feedback", ())),
        "profile": state["profile"].model_dump(mode="json") if state.get("profile") else None,
    }
