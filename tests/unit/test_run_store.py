"""Unit tests for RunStore persistence and terminal-status resume rejection (T034)."""

import threading
from datetime import UTC, date, datetime, timedelta

import pytest
from fake_llm import FakeLLMClient, RecordingTracer

from reconagent.adapters import run_store
from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.run_store import MemoryRunStore, PostgresRunStore
from reconagent.agents.service import AgentDependencies, get_run, list_runs, resume_run
from reconagent.domain.agents import BudgetConfig
from reconagent.domain.execution import ReportTicket
from reconagent.domain.findings import DateRange
from reconagent.domain.runs import RunHead, RunRecord, StepRecord
from reconagent.errors import RunStateError, SourceError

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


def test_transition_succeeds_only_from_the_expected_status():
    store = MemoryRunStore()
    record = _record("run_cccccccccccc", "awaiting_approval")
    store.save_run(record, {})
    approved = record.model_copy(update={"status": "approved"})
    store.transition(record.run_id, "awaiting_approval", approved, {})
    assert get_run(store, record.run_id).status == "approved"
    with pytest.raises(RunStateError, match="status"):
        store.transition(record.run_id, "awaiting_approval", approved, {})


def test_transition_rejects_an_illegal_status_change():
    store = MemoryRunStore()
    record = _record("run_cccccccccccc", "awaiting_approval")
    store.save_run(record, {})
    resolved = record.model_copy(update={"status": "resolved"})
    with pytest.raises(RunStateError, match="not allowed"):
        store.transition(record.run_id, "awaiting_approval", resolved, {})


def test_concurrent_transitions_have_exactly_one_winner():
    store = MemoryRunStore()
    record = _record("run_cccccccccccc", "approved")
    store.save_run(record, {})
    executing = record.model_copy(update={"status": "executing"})
    barrier = threading.Barrier(8)
    wins: list[int] = []

    def claim(index: int) -> None:
        barrier.wait()
        try:
            store.transition(record.run_id, "approved", executing, {})
            wins.append(index)
        except RunStateError:
            pass

    threads = [threading.Thread(target=claim, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(wins) == 1


def test_report_claim_is_guarded_by_the_attempt_counter():
    store = MemoryRunStore()
    record = _record("run_dddddddddddd", "resolved")
    store.save_run(record, {})
    claimed = record.model_copy(
        update={"report": ReportTicket(status="pending", attempts=1, updated_at=NOW)}
    )
    store.transition(record.run_id, "resolved", claimed, {}, expected_report_attempts=0)
    with pytest.raises(RunStateError):
        store.transition(record.run_id, "resolved", claimed, {}, expected_report_attempts=0)


def test_count_demo_runs_counts_only_recent_demo_runs():
    store = MemoryRunStore()
    old = NOW - timedelta(hours=2)
    for run_id, origin, created in (
        ("run_000000000001", "demo", NOW),
        ("run_000000000002", "demo", NOW - timedelta(minutes=10)),
        ("run_000000000003", "demo", old),
        ("run_000000000004", "cli", NOW),
    ):
        record = _record(run_id, "clean").model_copy(
            update={"origin": origin, "created_at": created}
        )
        store.save_run(record, {})
    count, oldest = store.count_demo_runs(NOW - timedelta(hours=1))
    assert (count, oldest) == (2, NOW - timedelta(minutes=10))
    assert store.get_run("run_000000000001")[0].origin == "demo"


def test_list_demo_heads_returns_recent_demo_runs_newest_first():
    store = MemoryRunStore()
    for index, origin in enumerate(("demo", "bench", "demo", "cli", "demo")):
        store.save_run(
            _record(f"run_00000000000{index}", "clean").model_copy(
                update={"origin": origin, "created_at": NOW + timedelta(minutes=index)}
            ),
            {},
        )
    heads = store.list_demo_heads(limit=2)
    assert [head.run_id for head in heads] == ["run_000000000004", "run_000000000002"]
    assert heads[0] == RunHead(run_id="run_000000000004", status="clean", updated_at=NOW)


class FakeConnection:
    """Stands in for both the connection and its cursor."""

    def __init__(self, rows):
        self.rows = rows
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        self.executed.append((sql, params))

    def fetchall(self):
        return self.rows


def test_postgres_demo_heads_never_read_the_snapshots(monkeypatch):
    """Snapshots are megabytes each: reading them for every run exhausted the demo host."""
    connection = FakeConnection([("run_000000000001", "running", NOW)])
    monkeypatch.setattr(run_store.psycopg, "connect", lambda dsn: connection)
    heads = PostgresRunStore("dsn").list_demo_heads(limit=5)
    assert heads == [RunHead(run_id="run_000000000001", status="running", updated_at=NOW)]
    sql, params = connection.executed[0]
    assert "state_snapshot" not in sql and "*" not in sql
    assert "origin = 'demo'" in sql
    assert params == (5,)


def test_postgres_demo_heads_wrap_backend_errors(monkeypatch):
    def refuse(dsn):
        raise OSError("down")

    monkeypatch.setattr(run_store.psycopg, "connect", refuse)
    with pytest.raises(SourceError, match="list_demo_heads"):
        PostgresRunStore("dsn").list_demo_heads(limit=5)
