"""DemoService over DuckDB, a scripted LLM and the in-memory run store (T021)."""

import threading

import pytest
from fake_github import FakeGitHub
from fake_llm import FakeLLMClient
from phase3_support import CONFIG, agent_deps, awaiting_run, build_scenario
from test_agent_graph import _scripted_llm

from reconagent.adapters.github_issues import GitHubIssues
from reconagent.demo.service import DemoDependencies, DemoService
from reconagent.demo.worker import DemoWorker
from reconagent.domain.demo import DecisionRequest, InjectRequest
from reconagent.errors import RunStateError


class GatedLLM(FakeLLMClient):
    """Blocks every call until the test opens the gate."""

    def __init__(self, inner: FakeLLMClient) -> None:
        super().__init__([])
        self.gate = threading.Event()
        self._inner = inner

    def generate_json(self, **kwargs):
        assert self.gate.wait(timeout=30)
        return self._inner.generate_json(**kwargs)


def _service(scenario, llm) -> DemoService:
    deps = DemoDependencies(
        agents=agent_deps(scenario, llm), warehouse_writer=scenario.db, truth=scenario.truth_store,
    )
    return DemoService(deps, DemoWorker())


def _drain(service: DemoService) -> None:
    service.worker.submit(lambda: None, context="drain").result(timeout=60)


def _duplicate():
    scenario = build_scenario("duplicate")
    scenario.truth_store = scenario.db.truth
    llm = GatedLLM(_scripted_llm("duplicate", scenario.truth))
    return scenario, llm, _service(scenario, llm)


def _finished_run():
    scenario, llm, service = _duplicate()
    llm.gate.set()
    run_id = service.start()
    _drain(service)
    return scenario, service, run_id


def test_start_returns_before_the_run_finishes_and_hides_the_label():
    _, llm, service = _duplicate()
    run_id = service.start()
    view = service.view(run_id)
    assert view.busy is True
    assert view.truth is None
    llm.gate.set()
    _drain(service)
    record = service.view(run_id).record
    assert record.status == "awaiting_approval"


def test_demo_run_takes_origin_range_and_fingerprint_from_the_loaded_data():
    _, service, run_id = _finished_run()
    view = service.view(run_id)
    assert view.record.origin == "demo"
    assert view.record.range.start == CONFIG.start_date
    assert (view.record.range.end - CONFIG.start_date).days == CONFIG.days - 1
    assert view.record.staging_fingerprint is not None
    assert view.truth is None
    assert service.latest_run_id() == run_id


def test_reject_leaves_data_untouched_and_reveals_the_label():
    scenario, service, run_id = _finished_run()
    sql = "SELECT COUNT(*) AS n, SUM(amount) AS s FROM recon_wh.stg_pos_transactions"
    before = scenario.db.query(sql)
    record = service.decide(DecisionRequest(run_id=run_id, decision="reject"), source="ui")
    assert record.status == "rejected"
    assert scenario.db.query(sql) == before
    assert [label.anomaly_type for label in service.view(run_id).truth.labels] == ["duplicate"]


def test_approve_queues_the_execution_and_hides_the_label_until_it_ends():
    _, service, run_id = _finished_run()
    hold = threading.Event()
    service.worker.submit(lambda: hold.wait(timeout=30), context="hold")
    record = service.decide(DecisionRequest(run_id=run_id, decision="approve"), source="ui")
    assert record.status == "approved"
    assert record.approval.source == "ui"
    assert service.active_lock().operation == "execute"
    assert service.view(run_id).truth is None
    hold.set()
    _drain(service)
    view = service.view(run_id)
    assert view.record.status == "resolved"
    assert view.truth is not None


@pytest.mark.parametrize("source", ["cli", "bench_auto"])
def test_decide_accepts_only_the_ui_source(source):
    _, service, run_id = _finished_run()
    with pytest.raises(RunStateError):
        service.decide(DecisionRequest(run_id=run_id, decision="approve"), source=source)


def test_visitors_cannot_decide_runs_started_elsewhere():
    scenario, service, run_id = _finished_run()
    record, snapshot = scenario.store.get_run(run_id)
    scenario.store.save_run(record.model_copy(update={"origin": "cli"}), snapshot)
    with pytest.raises(RunStateError):
        service.decide(DecisionRequest(run_id=run_id, decision="approve"), source="ui")


def test_inject_loads_a_new_scenario():
    scenario, _, service = _duplicate()
    result = service.inject(InjectRequest(anomalies=("rounding",)))
    assert result.scenario_id != scenario.truth.scenario_id
    assert service.warehouse_ready() is True


def test_an_empty_warehouse_is_reported_as_not_ready():
    scenario, _, service = _duplicate()
    scenario.db.replace_table("load_meta", [])
    assert service.warehouse_ready() is False


def test_a_crashed_run_is_reported_and_unknown_runs_are_none():
    scenario = build_scenario("duplicate")
    scenario.truth_store = scenario.db.truth
    service = _service(scenario, FakeLLMClient([]))
    scenario.db.replace_table("load_meta", [])
    run_id = service.start()
    _drain(service)
    view = service.view(run_id)
    assert view.busy is False
    assert view.error or view.record.status == "failed"
    assert service.view("run_000000000000") is None


def test_an_approved_run_opens_one_ticket():
    scenario = build_scenario("duplicate")
    github = FakeGitHub()
    deps = DemoDependencies(
        agents=agent_deps(scenario, _scripted_llm("duplicate", scenario.truth)),
        warehouse_writer=scenario.db, truth=scenario.db.truth,
        issues=GitHubIssues(repo=github.repo, token="t-value", transport=github.transport()),
    )
    service = DemoService(deps, DemoWorker())
    run_id = service.start()
    _drain(service)
    service.decide(DecisionRequest(run_id=run_id, decision="approve"), source="ui")
    _drain(service)
    assert service.view(run_id).record.report.status == "created"
    assert len(github.issues) == 1


def test_the_page_does_not_show_command_line_runs():
    scenario, record = awaiting_run("duplicate")
    scenario.truth_store = scenario.db.truth
    service = _service(scenario, _scripted_llm("duplicate", scenario.truth))
    assert record.origin != "demo"
    assert service.view(record.run_id) is None
