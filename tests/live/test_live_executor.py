"""Approve and execute real corrections against Neon, BigQuery and Gemini (T076).

Opt in with `uv run pytest -m live --no-cov`. It overwrites source and warehouse data.
"""

from datetime import UTC, datetime, timedelta

import pytest

from reconagent.agents.service import start_run
from reconagent.cli import context
from reconagent.config import load_settings
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.scenario import AnomalySpec, AnomalyType, GenerationConfig, ScenarioSpec
from reconagent.errors import ConfigError
from reconagent.executor.approval import approve, attach_fingerprint
from reconagent.executor.service import execute_run
from reconagent.pipeline import extract
from reconagent.pipeline.service import generate_source, load_scenario
from reconagent.synth.checksum import checksum

pytestmark = pytest.mark.live

CONFIG = GenerationConfig(seed=42, days=7)


@pytest.fixture(scope="module")
def config():
    try:
        return load_settings().require_demo()
    except ConfigError as error:
        pytest.skip(str(error))


@pytest.mark.parametrize("anomaly", [AnomalyType.DUPLICATE, AnomalyType.FAILED_BATCH])
def test_an_approved_correction_is_resolved_and_leaves_the_source_alone(config, anomaly):
    source = context.source_writer(config)
    generate_source(CONFIG, source, force=True)
    before = checksum(extract.fetch_transactions(source))
    spec = ScenarioSpec(seed=42, anomalies=(AnomalySpec(anomaly_type=anomaly, anomaly_seed=42),))
    load_scenario(spec, source, context.warehouse_writer(config), context.truth_store(config))
    agents = context.agent_dependencies(config)
    request = ProfileRequest(
        start_date=CONFIG.start_date, end_date=CONFIG.start_date + timedelta(CONFIG.days - 1)
    )

    run = start_run(agents, request)
    assert run.status == "awaiting_approval", run.error_message
    attach_fingerprint(agents.store, run, agents.warehouse)
    approve(agents.store, run.run_id, "cli", datetime.now(UTC))
    done = execute_run(context.executor_dependencies(config), run.run_id)

    assert done.status == "resolved", done.error_message
    assert checksum(extract.fetch_transactions(source)) == before
