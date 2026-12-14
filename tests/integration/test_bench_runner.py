"""The benchmark records everything, including what went wrong (T057)."""

import json

import pytest
from bench_support import BenchLab

from reconagent.bench import runner

CAUSES = [
    "clean", "duplicate", "timezone_shift", "late_arrival", "failed_batch",
    "outlet_mapping", "rounding",
]


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    lab = BenchLab()
    out = tmp_path_factory.mktemp("bench") / "results.json"
    return lab, out, lab.run(out)


def test_one_seed_runs_seven_scenarios_to_the_end(full):
    _, out, results = full
    assert [s.expected_cause for s in results.scenarios] == CAUSES
    assert results.summary.anomaly_total == 6
    assert results.summary.detected == 6
    assert results.summary.resolved == 6
    assert results.summary.false_alarms == 0
    assert results.summary.failed_or_errored == ()
    assert json.loads(out.read_text(encoding="utf-8"))["summary"]["resolved"] == 6


def test_approvals_are_marked_automatic_and_no_ticket_is_made(full):
    lab, _, results = full
    record = lab.store.get_run(results.scenarios[1].run_id)[0]
    assert record.origin == "bench"
    assert record.approval.source == "bench_auto"
    assert record.report.status == "skipped"


def test_a_failure_is_recorded_and_the_run_goes_on(tmp_path):
    lab = BenchLab(failing=("duplicate",))
    results = lab.run(tmp_path / "r.json")
    broken = results.scenarios[1]
    assert broken.run_status is None and broken.run_id is None
    assert broken.error_message == "unexpected error (RuntimeError)"
    assert broken.execution_status == "not_executed"
    assert results.summary.failed_or_errored == ("42:duplicate",)
    assert results.summary.error_runs == 1
    assert results.summary.resolved == 5


def test_resume_only_runs_what_is_missing(tmp_path, full):
    _, _, results = full
    out = tmp_path / "r.json"
    partial = results.model_copy(update={"scenarios": results.scenarios[:5]})
    out.write_text(partial.model_dump_json(), encoding="utf-8")
    lab = BenchLab()
    again = lab.run(out, resume=True)
    assert lab.ran == ["outlet_mapping", "rounding"]
    assert len(again.scenarios) == 7
    assert again.scenarios[:5] == results.scenarios[:5]


def test_the_file_is_replaced_atomically_after_every_scenario(tmp_path, monkeypatch):
    sizes: list[int] = []
    real = runner.os.replace

    def _spy(source, target):
        sizes.append(len(json.loads(source.read_text(encoding="utf-8"))["scenarios"]))
        real(source, target)

    monkeypatch.setattr(runner.os, "replace", _spy)
    BenchLab().run(tmp_path / "r.json")
    assert sizes == [1, 2, 3, 4, 5, 6, 7]
    assert list(tmp_path.iterdir()) == [tmp_path / "r.json"]


def test_an_unreadable_previous_file_stops_a_resume(tmp_path):
    out = tmp_path / "r.json"
    out.write_text("{", encoding="utf-8")
    with pytest.raises(Exception, match="cannot resume"):
        BenchLab().run(out, resume=True)
    assert out.read_text(encoding="utf-8") == "{"


def test_the_reporter_runs_only_when_asked(tmp_path):
    reported: list[str] = []
    lab = BenchLab()
    lab.run(tmp_path / "r.json", reporter=reported.append)
    assert len(reported) == 6
