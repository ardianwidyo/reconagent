"""Opt-in live smoke test for Phase 2 agents against real services (T046)."""

from datetime import date

import pytest

from reconagent.agents.service import start_run
from reconagent.cli import context
from reconagent.domain.findings import ProfileRequest

pytestmark = pytest.mark.live


def test_live_clean_reconciliation_run():
    cfg = context.settings()
    deps = context.agent_dependencies(cfg)
    req = ProfileRequest(start_date=date(2026, 11, 1), end_date=date(2026, 11, 5))
    run = start_run(deps, req)
    assert run.status in {
        "clean", "awaiting_approval", "needs_manual_investigation", "budget_exceeded"
    }
    assert run.run_id.startswith("run_")
