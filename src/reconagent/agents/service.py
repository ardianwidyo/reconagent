"""High-level orchestration service: start_run, resume_run, get_run, list_runs."""

import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from reconagent.adapters.ports import LLMClient, RunStore, SourceReader, Tracer, WarehouseReader
from reconagent.agents.budget import RunBudget
from reconagent.agents.graph import GraphContext, ReconState, run_reconciliation_graph
from reconagent.domain.agents import BudgetConfig
from reconagent.domain.findings import Profile, ProfileRequest
from reconagent.domain.runs import TERMINAL_RUN_STATUSES, RunOrigin, RunRecord
from reconagent.errors import RunStateError


@dataclass(frozen=True)
class AgentDependencies:
    source: SourceReader
    warehouse: WarehouseReader
    llm: LLMClient
    store: RunStore
    tracer: Tracer
    primary_model: str
    fallback_model: str
    budget: BudgetConfig
    sleep: Any = time.sleep


def new_run_id() -> str:
    return f"run_{uuid.uuid4().hex[:12]}"


def start_run(
    deps: AgentDependencies,
    request: ProfileRequest,
    *,
    run_id: str | None = None,
    origin: RunOrigin = "cli",
) -> RunRecord:
    run_id = run_id or new_run_id()
    now = datetime.now(UTC)
    trace_id, trace_url = deps.tracer.start_trace(
        run_id,
        {
            "start_date": request.start_date.isoformat(),
            "end_date": request.end_date.isoformat(),
            "origin": origin,
        },
    )
    initial: ReconState = {
        "run_id": run_id,
        "origin": origin,
        "request": request,
        "next_step": "profiler_diff",
        "status": "running",
        "verifier_retries": 0,
        "verifier_feedback": (),
        "trace_id": trace_id,
        "trace_url": trace_url,
        "profile": None,
        "diff_result": None,
        "finding": None,
        "fix_proposal": None,
        "verdict": None,
        "steps": [],
        "error_message": None,
        "created_at": now,
    }
    budget = RunBudget(deps.budget)
    ctx = _to_context(deps)
    return run_reconciliation_graph(ctx, initial, budget)


def resume_run(deps: AgentDependencies, run_id: str) -> RunRecord:
    stored = deps.store.get_run(run_id)
    if stored is None:
        raise RunStateError(f"run not found: {run_id}")
    record, snapshot = stored
    if record.status in TERMINAL_RUN_STATUSES:
        raise RunStateError(
            f"cannot resume run {run_id}: already in terminal status '{record.status}'"
        )
    profile_raw = snapshot.get("profile")
    profile = Profile.model_validate(profile_raw) if profile_raw else None
    request = ProfileRequest(start_date=record.range.start, end_date=record.range.end)
    trace_id, trace_url = record.trace_id, record.trace_url
    if not trace_id:
        trace_id, trace_url = deps.tracer.start_trace(run_id, {"resumed": True})
    resumed: ReconState = {
        "run_id": record.run_id,
        "origin": record.origin,
        "request": request,
        "next_step": snapshot.get("next_step", "profiler_diff"),
        "status": "running",
        "verifier_retries": record.verifier_retries,
        "verifier_feedback": tuple(snapshot.get("verifier_feedback", ())),
        "trace_id": trace_id,
        "trace_url": trace_url,
        "profile": profile,
        "diff_result": record.diff_result,
        "finding": record.finding,
        "fix_proposal": record.fix_proposal,
        "verdict": record.verdict,
        "steps": list(record.steps),
        "error_message": None,
        "created_at": record.created_at,
    }
    budget = RunBudget(record.budget_config, usage=record.budget_usage)
    ctx = _to_context(deps)
    return run_reconciliation_graph(ctx, resumed, budget)


def get_run(store: RunStore, run_id: str) -> RunRecord:
    stored = store.get_run(run_id)
    if stored is None:
        raise RunStateError(f"run not found: {run_id}")
    return stored[0]


def list_runs(store: RunStore, limit: int = 20) -> list[RunRecord]:
    return store.list_runs(limit=limit)


def _to_context(deps: AgentDependencies) -> GraphContext:
    return GraphContext(
        source=deps.source,
        warehouse=deps.warehouse,
        llm=deps.llm,
        store=deps.store,
        tracer=deps.tracer,
        primary_model=deps.primary_model,
        fallback_model=deps.fallback_model,
        budget_config=deps.budget,
        sleep=deps.sleep,
    )
