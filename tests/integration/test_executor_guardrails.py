"""What the Executor must refuse, writing nothing (T033, SC-003)."""

import threading

import pytest
from executor_support import approved_run, checksums, executor_deps, staging
from phase3_support import awaiting_run

from reconagent.errors import RunStateError, WarehouseError
from reconagent.executor.service import execute_run


def _untouched(scenario, before):
    assert (staging(scenario), checksums(scenario)) == before


def _snapshot(scenario):
    return staging(scenario), checksums(scenario)


@pytest.mark.parametrize(
    "status", ["awaiting_approval", "rejected", "clean", "resolved", "executing"]
)
def test_only_an_approved_run_can_be_executed(status):
    scenario, record = awaiting_run("duplicate")
    stored, snapshot = scenario.store.get_run(record.run_id)
    scenario.store.save_run(stored.model_copy(update={"status": status}), snapshot)
    before = _snapshot(scenario)
    with pytest.raises(RunStateError):
        execute_run(executor_deps(scenario), record.run_id)
    _untouched(scenario, before)


def test_a_tampered_proposal_is_not_applied():
    scenario, record = approved_run("duplicate")
    action = record.fix_proposal.actions[0]
    tampered = action.model_copy(update={"sql": action.sql + " "})
    proposal = record.fix_proposal.model_copy(update={"actions": (tampered,)})
    stored, snapshot = scenario.store.get_run(record.run_id)
    scenario.store.save_run(stored.model_copy(update={"fix_proposal": proposal}), snapshot)
    before = _snapshot(scenario)
    done = execute_run(executor_deps(scenario), record.run_id)
    assert done.status == "execution_failed"
    assert "berubah" in done.execution.failure_reason
    _untouched(scenario, before)


def test_data_changed_since_verification_is_not_overwritten():
    scenario, record = approved_run("duplicate")
    scenario.db._execute(
        "DELETE FROM recon_wh.stg_pos_transactions WHERE transaction_id = "
        "(SELECT MIN(transaction_id) FROM recon_wh.stg_pos_transactions)"
    )
    before = _snapshot(scenario)
    done = execute_run(executor_deps(scenario), record.run_id)
    assert done.status == "execution_failed"
    assert "data berubah sejak verifikasi" in done.execution.failure_reason
    assert done.execution.applied_actions == ()
    _untouched(scenario, before)


def test_two_concurrent_executions_apply_the_fix_once():
    scenario, record = approved_run("duplicate")
    barrier = threading.Barrier(2)
    outcomes: list[object] = []

    class Racing:
        def __init__(self, inner):
            self._inner = inner

        def get_run(self, run_id):
            result = self._inner.get_run(run_id)
            if result[0].status == "approved":
                barrier.wait(timeout=10)
            return result

        def __getattr__(self, name):
            return getattr(self._inner, name)

    deps = executor_deps(scenario, store=Racing(scenario.store))

    def _run():
        try:
            outcomes.append(execute_run(deps, record.run_id).status)
        except RunStateError:
            outcomes.append("refused")

    threads = [threading.Thread(target=_run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert sorted(outcomes) == ["refused", "resolved"]


class _FailingWriter:
    def __init__(self, inner, error):
        self._inner, self._error = inner, error

    def execute_ctas(self, sql):
        raise self._error

    def __getattr__(self, name):
        return getattr(self._inner, name)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (WarehouseError("warehouse side: boom"), "warehouse side: boom"),
        (KeyError("sk-very-secret"), "unexpected error (KeyError)"),
    ],
)
def test_a_write_failure_ends_execution_failed(error, expected):
    scenario, record = approved_run("duplicate")
    before = _snapshot(scenario)
    deps = executor_deps(scenario, writer=_FailingWriter(scenario.db, error))
    done = execute_run(deps, record.run_id)
    assert done.status == "execution_failed"
    assert done.execution.failure_reason == expected
    assert done.steps[-1].step_name == "executor" and done.steps[-1].status == "failed"
    _untouched(scenario, before)
