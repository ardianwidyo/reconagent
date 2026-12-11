import pytest

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.domain.scenario import GenerationConfig


@pytest.fixture
def backend() -> DuckDbBackend:
    return DuckDbBackend()


@pytest.fixture
def small_config() -> GenerationConfig:
    return GenerationConfig(seed=42, days=3, min_txn_per_day=20, max_txn_per_day=40)
