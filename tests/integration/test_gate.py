import json

from reconagent.domain.scenario import GenerationConfig
from reconagent.gate.report import write_report
from reconagent.gate.runner import Services, run_gate


def config_for(seed):
    return GenerationConfig(seed=seed, days=3, min_txn_per_day=40, max_txn_per_day=60)


def services(backend):
    return Services(
        source=backend, source_reader=backend, warehouse=backend, warehouse_reader=backend,
        truth=backend.truth,
    )


def test_gate_passes_for_one_seed(backend, tmp_path):
    report = run_gate((42,), config_for, services(backend))
    assert report.passed, report.model_dump_json(indent=2)
    assert len(report.results) == 7
    assert report.summary.detected == 6 and report.summary.false_alarms == 0
    path = tmp_path / "bench" / "gate.json"
    write_report(report, path)
    assert json.loads(path.read_text("utf-8"))["passed"] is True


def test_failures_are_recorded_and_do_not_stop_the_run(backend, monkeypatch):
    from reconagent.diff import diff as diff_module

    monkeypatch.setattr(diff_module, "DETECTORS", ())
    report = run_gate((42,), config_for, services(backend))
    assert not report.passed
    assert len(report.results) == 7
    assert report.summary.expected_hints_found == 0


def test_a_broken_scenario_is_reported(backend, monkeypatch):
    from reconagent.errors import WarehouseError

    real = backend.execute_ctas
    calls = {"n": 0}

    def flaky(sql):
        calls["n"] += 1
        if calls["n"] == 3:
            raise WarehouseError("warehouse side: boom")
        real(sql)

    monkeypatch.setattr(backend, "execute_ctas", flaky)
    report = run_gate((42,), config_for, services(backend))
    assert report.summary.errors == 1 and len(report.results) == 7
