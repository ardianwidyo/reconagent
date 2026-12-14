"""Unit tests for RunStore persistence and terminal-status resume rejection (T034)."""

from datetime import UTC, date, datetime

import pytest
from fake_llm import FakeLLMClient, RecordingTracer

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.run_store import MemoryRunStore
from reconagent.agents.service import AgentDependencies, get_run, list_runs, resume_run
from reconagent.domain.agents import BudgetConfig
from reconagent.domain.findings import DateRange
from reconagent.domain.runs import RunRecord, StepRecord
from reconagent.errors import RunStateError

NOW = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)


def _record(run_id: str, status: str) -> RunRecord:
    return RunRecord(
        run_id=run_id,
        range=DateRange(start=date(2026, 11, 1), end=date(2026, 11, 3)),
        status=status,
        budget_config=BudgetConfig(),
        created_at=NOW,
        updated_at=NOW,
    )


def test_memory_run_store_save_get_and_list():
    store = MemoryRunStore()
    rec = _record("run_aaaaaaaaaaaa", "clean")
    store.save_run(rec, {"next_step": "root_cause"})
    store.save_step(
        StepRecord(
            run_id="run_aaaaaaaaaaaa",
            step_name="profiler_diff",
            attempt=1,
            status="completed",
            duration_ms=50,
            started_at=NOW,
            finished_at=NOW,
        )
    )
    loaded = get_run(store, "run_aaaaaaaaaaaa")
    assert loaded.run_id == "run_aaaaaaaaaaaa"
    assert len(loaded.steps) == 1
    assert len(list_runs(store)) == 1


def test_get_and_resume_unknown_run_id_raises():
    store = MemoryRunStore()
    with pytest.raises(RunStateError, match="run not found"):
        get_run(store, "run_000000000000")
    db = DuckDbBackend()
    deps = AgentDependencies(
        source=db, warehouse=db, llm=FakeLLMClient([]), store=store, tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    with pytest.raises(RunStateError, match="run not found"):
        resume_run(deps, "run_000000000000")


@pytest.mark.parametrize(
    "status",
    ["clean", "awaiting_approval", "needs_manual_investigation", "budget_exceeded"],
)
def test_resume_rejects_terminal_run_statuses(status: str):
    store = MemoryRunStore()
    store.save_run(_record("run_bbbbbbbbbbbb", status), {"next_step": "verifier"})
    db = DuckDbBackend()
    deps = AgentDependencies(
        source=db, warehouse=db, llm=FakeLLMClient([]), store=store, tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    with pytest.raises(RunStateError, match="terminal status"):
        resume_run(deps, "run_bbbbbbbbbbbb")
