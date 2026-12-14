"""Loading data and starting runs are bounded, so one visitor cannot use up the demo (H2)."""

from datetime import UTC, datetime, timedelta

import pytest
from phase3_support import agent_deps, build_scenario
from test_agent_graph import _scripted_llm

from reconagent.demo.service import DemoDependencies, DemoService
from reconagent.demo.worker import DemoWorker
from reconagent.domain.demo import InjectRequest
from reconagent.errors import QuotaExceededError


def _service(**limits):
    scenario = build_scenario("duplicate")
    deps = DemoDependencies(
        agents=agent_deps(scenario, _scripted_llm("duplicate", scenario.truth)),
        warehouse_writer=scenario.db, truth=scenario.db.truth, **limits,
    )
    return DemoService(deps, DemoWorker())


def _drain(service):
    service.worker.submit(lambda: None, context="drain").result(timeout=60)


def test_inject_and_reset_share_an_hourly_limit():
    service = _service(loads_per_hour=2)
    service.inject(InjectRequest(anomalies=("duplicate",)))
    service.reset()
    for attempt in (service.reset, lambda: service.inject(InjectRequest(anomalies=("rounding",)))):
        with pytest.raises(QuotaExceededError):
            attempt()
    assert service.active_lock() is None


def test_an_old_load_no_longer_counts():
    service = _service(loads_per_hour=1)
    service.deps.lock.log("reset", datetime.now(UTC) - timedelta(hours=2))
    service.reset()


def test_runs_are_also_capped_per_day():
    service = _service(runs_per_day=1)
    service.start()
    _drain(service)
    quota = service.quota()
    assert quota.exhausted
    assert quota.window_hours == 24
    assert quota.retry_after > datetime.now(UTC) + timedelta(hours=23)
    with pytest.raises(QuotaExceededError):
        service.start()
