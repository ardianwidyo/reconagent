"""Lock, quota, reset and clean-up of abandoned runs (T041, T048)."""

from datetime import UTC, datetime, timedelta

import pytest
from executor_support import approved_run
from fake_llm import FakeLLMClient
from phase3_support import agent_deps, build_scenario
from test_agent_graph import _scripted_llm
from test_demo_service import GatedLLM

from reconagent.adapters.demo_lock import MemoryDemoLock
from reconagent.demo.service import DemoDependencies, DemoService, sweep_orphaned_runs
from reconagent.demo.worker import DemoWorker
from reconagent.domain.demo import DecisionRequest, InjectRequest
from reconagent.errors import DemoBusyError, QuotaExceededError


def _service(llm_factory=None, **limits):
    scenario = build_scenario("duplicate")
    llm = llm_factory(scenario) if llm_factory else _scripted_llm("duplicate", scenario.truth)
    deps = DemoDependencies(
        agents=agent_deps(scenario, llm), warehouse_writer=scenario.db,
        truth=scenario.db.truth, lock=MemoryDemoLock(), **limits,
    )
    return scenario, llm, DemoService(deps, DemoWorker())


def _drain(service):
    service.worker.submit(lambda: None, context="drain").result(timeout=60)


def _gated(scenario):
    return GatedLLM(_scripted_llm("duplicate", scenario.truth))


INJECT = InjectRequest(anomalies=("rounding",))


def test_only_one_operation_runs_at_a_time():
    _, llm, service = _service(_gated)
    service.start()
    for attempt in (service.start, lambda: service.inject(INJECT), service.reset):
        with pytest.raises(DemoBusyError, match="run"):
            attempt()
    lock = service.active_lock()
    assert lock.operation == "run" and lock.expires_at > datetime.now(UTC)
    llm.gate.set()
    _drain(service)
    assert service.active_lock() is None


def test_approval_is_refused_while_busy_and_the_run_stays_open():
    scenario, _, service = _service()
    run_id = service.start()
    _drain(service)
    held = service.deps.lock.acquire("inject", datetime.now(UTC), 300)
    with pytest.raises(DemoBusyError):
        service.decide(DecisionRequest(run_id=run_id, decision="approve"), source="ui")
    assert scenario.store.get_run(run_id)[0].status == "awaiting_approval"
    service.deps.lock.release(held.holder)


def test_the_lock_is_released_after_a_failure():
    _, _, service = _service(lambda _scenario: FakeLLMClient([]))
    service.start()
    _drain(service)
    assert service.active_lock() is None
    with pytest.raises(Exception, match="decide|not found"):
        service.decide(
            DecisionRequest(run_id="run_000000000000", decision="approve"), source="ui"
        )
    assert service.active_lock() is None


def test_runs_beyond_the_hourly_limit_are_refused():
    _, _, service = _service(runs_per_hour=1)
    service.start()
    _drain(service)
    assert service.quota().exhausted
    with pytest.raises(QuotaExceededError) as error:
        service.start()
    assert error.value.quota.retry_after is not None
    assert service.active_lock() is None


def test_reset_loads_clean_data_again():
    scenario, _, service = _service()
    service.reset()
    record = scenario.db.truth.get(
        scenario.db.query("SELECT scenario_id FROM recon_wh.load_meta")[0]["scenario_id"]
    )
    assert record.labels == ()
    run_id = service.start()
    _drain(service)
    view = service.view(run_id)
    assert view.record.status == "clean"
    assert view.record.diff_result.totals.discrepancy_count == 0


@pytest.mark.parametrize(
    ("status", "outcome"),
    [("running", "failed"), ("approved", "execution_failed"),
     ("executing", "execution_failed")],
)
def test_abandoned_demo_runs_are_closed(status, outcome):
    scenario, record = approved_run("duplicate")
    stored, snapshot = scenario.store.get_run(record.run_id)
    old = datetime.now(UTC) - timedelta(hours=1)
    stuck = stored.model_copy(update={"status": status, "origin": "demo", "updated_at": old})
    scenario.store.save_run(stuck, snapshot)

    now = datetime.now(UTC)
    assert sweep_orphaned_runs(scenario.store, now, timedelta(hours=2)) == 0
    assert sweep_orphaned_runs(scenario.store, now, timedelta(minutes=8)) == 1
    swept = scenario.store.get_run(record.run_id)[0]
    assert swept.status == outcome
    assert swept.error_message == "proses terhenti; jalankan ulang"


def test_the_sweep_leaves_command_line_runs_alone():
    scenario, record = approved_run("duplicate")
    later = datetime.now(UTC) + timedelta(days=1)
    assert sweep_orphaned_runs(scenario.store, later, timedelta(minutes=8)) == 0


def test_the_demo_never_loads_full_run_records_to_list_runs(monkeypatch):
    scenario, _, service = _service()

    def forbidden(limit=20):
        raise AssertionError("list_runs loads every snapshot into memory")

    monkeypatch.setattr(scenario.store, "list_runs", forbidden)
    assert service.latest_run_id() is None
    service.reset()
