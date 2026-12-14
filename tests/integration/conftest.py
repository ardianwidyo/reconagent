"""Shared DuckDB fixtures for Phase 3 executor, demo, and bench tests."""

from collections.abc import Callable

import pytest
from phase3_support import Scenario, build_scenario


@pytest.fixture
def writer_and_reader() -> Callable[..., Scenario]:
    """Load a scenario into one DuckDB backend that serves as reader and writer."""
    return build_scenario
