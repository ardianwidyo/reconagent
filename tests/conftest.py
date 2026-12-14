import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "integration"))

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.domain.scenario import GenerationConfig


@pytest.fixture
def backend() -> DuckDbBackend:
    return DuckDbBackend()


@pytest.fixture
def small_config() -> GenerationConfig:
    return GenerationConfig(seed=42, days=3, min_txn_per_day=20, max_txn_per_day=40)
