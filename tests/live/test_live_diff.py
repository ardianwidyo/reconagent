"""Needs real Neon and BigQuery. Run with: uv run pytest -m live --no-cov"""

from datetime import date

import pytest

from reconagent.cli import context
from reconagent.config import load_settings
from reconagent.diff.diff import run_diff
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.scenario import AnomalySpec, GenerationConfig, ScenarioSpec
from reconagent.errors import ConfigError
from reconagent.pipeline.service import generate_source, load_scenario
from reconagent.profiler.profiler import profile

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def config():
    try:
        loaded = load_settings().require_source_writer().require_warehouse_writer()
        return loaded.require_source_reader().require_warehouse_reader()
    except ConfigError as error:
        pytest.skip(str(error))


def test_failed_batch_is_detected_on_real_services(config):
    source, warehouse = context.source_writer(config), context.warehouse_writer(config)
    generate_source(GenerationConfig(seed=42, days=7), source, force=True)
    spec = ScenarioSpec(
        seed=42, anomalies=(AnomalySpec(anomaly_type="failed_batch", anomaly_seed=42),)
    )
    load_scenario(spec, source, warehouse, context.truth_store(config))
    request = ProfileRequest(start_date=date(2026, 11, 1), end_date=date(2026, 11, 7))
    collected = profile(context.source_reader(config), context.warehouse_reader(config), request)
    result = run_diff(collected, config.bq_dataset)
    assert "missing_batch" in {hint.hint_type for hint in result.hints}
    assert 0 < result.totals.scanned_bytes < config.bq_max_scan_bytes * 5
