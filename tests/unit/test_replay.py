"""Recorded runs: what is accepted, and that showing them calls nothing (T042)."""

import json
import time

import pytest
from executor_support import approved_run, executor_deps
from phase3_support import awaiting_run

from reconagent.demo.replay import build_replay, load_replays, parse_replay
from reconagent.errors import ReconError
from reconagent.executor.service import execute_run


@pytest.fixture(scope="module")
def finished():
    scenario, record = approved_run("duplicate")
    return execute_run(executor_deps(scenario), record.run_id)


def _write(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_a_finished_run_round_trips(tmp_path, finished):
    _write(tmp_path / "a.json", build_replay(finished, ()).model_dump(mode="json"))
    started = time.monotonic()
    (replay,) = load_replays(tmp_path)
    assert time.monotonic() - started < 10
    assert replay.run.run_id == finished.run_id
    assert replay.run.execution.status == "resolved"


def test_bad_files_are_left_out(tmp_path, finished):
    good = build_replay(finished, ()).model_dump(mode="json")
    _write(tmp_path / "good.json", good)
    (tmp_path / "broken.json").write_text("{", encoding="utf-8")
    _write(tmp_path / "open.json", {**good, "run": {**good["run"], "status": "approved"}})
    assert len(load_replays(tmp_path)) == 1
    with pytest.raises(ReconError, match="open.json"):
        parse_replay(tmp_path / "open.json")
    assert load_replays(tmp_path / "missing") == ()


def test_only_finished_runs_can_be_exported():
    _, record = awaiting_run("duplicate")
    with pytest.raises(ReconError, match="resolved"):
        build_replay(record, ())


@pytest.mark.parametrize(
    "leak", ["sk-secret-token-123", "postgresql://recon_writer:pw@host/db"]
)
def test_export_refuses_a_run_that_carries_a_secret(finished, leak):
    leaky = finished.model_copy(update={"error_message": f"failed: {leak}"})
    with pytest.raises(ReconError, match="secret"):
        build_replay(leaky, ("sk-secret-token-123",))
