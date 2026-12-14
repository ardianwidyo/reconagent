"""Build approved runs and executor dependencies over DuckDB."""

from datetime import UTC, datetime

from phase3_support import Scenario, awaiting_run

from reconagent.domain.runs import RunRecord
from reconagent.executor.approval import approve, attach_fingerprint
from reconagent.executor.service import ExecutorDependencies


def executor_deps(scenario: Scenario, **overrides) -> ExecutorDependencies:
    fields = dict(
        source=scenario.db, reader=scenario.db, writer=scenario.db,
        store=scenario.store, tracer=scenario.tracer,
    )
    return ExecutorDependencies(**{**fields, **overrides})


def approved_run(cause: str) -> tuple[Scenario, RunRecord]:
    scenario, record = awaiting_run(cause)
    attach_fingerprint(scenario.store, record, scenario.db)
    return scenario, approve(scenario.store, record.run_id, "ui", datetime.now(UTC))


def checksums(scenario: Scenario) -> tuple:
    """Everything a correction must never touch."""
    return tuple(
        scenario.db._execute(sql)[0]
        for sql in (
            "SELECT COUNT(*), SUM(amount), SUM(liters) FROM pos.pos_transactions",
            "SELECT COUNT(*), MIN(outlet_code) FROM pos.outlet",
            "SELECT COUNT(*) FROM truth.scenario",
            "SELECT COUNT(*), MIN(outlet_code) FROM recon_wh.dim_outlet_map",
        )
    )


def staging(scenario: Scenario) -> tuple:
    return scenario.db._execute(
        "SELECT COUNT(*), SUM(amount), SUM(liters) FROM recon_wh.stg_pos_transactions"
    )[0]
