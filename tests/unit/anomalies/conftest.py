import random

import pytest

from reconagent.domain.scenario import GenerationConfig
from reconagent.pipeline.transform import default_outlet_map, to_staging
from reconagent.synth.generator import generate_transactions, master_outlets


@pytest.fixture(scope="module")
def outlet_map():
    return default_outlet_map(master_outlets())


@pytest.fixture(scope="module")
def rows(outlet_map):
    config = GenerationConfig(seed=5, days=3, min_txn_per_day=60, max_txn_per_day=80)
    return to_staging(generate_transactions(config), outlet_map, "scn_00000000")


@pytest.fixture
def rng():
    return random.Random("7")
