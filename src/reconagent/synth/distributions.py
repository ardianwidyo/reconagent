"""Random distributions. Every function draws from the Random it is given."""

import random
from decimal import Decimal

from reconagent.domain.scenario import GenerationConfig

# About 10 percent of sales happen between 00:00 and 06:59 WIB (FR-005).
EARLY_HOUR_WEIGHT = 10 / 7
DAY_HOUR_WEIGHTS = (4, 7, 7, 5, 4, 5, 7, 6, 5, 4, 5, 7, 8, 6, 4, 3, 3)
HOUR_WEIGHTS = (*[EARLY_HOUR_WEIGHT] * 7, *[w * 90 / sum(DAY_HOUR_WEIGHTS)
                                           for w in DAY_HOUR_WEIGHTS])
PRODUCT_WEIGHTS = (45, 35, 20)
MIN_MILLILITERS = 5_000
MAX_MILLILITERS = 60_000


def txn_count(rng: random.Random, config: GenerationConfig) -> int:
    return rng.randint(config.min_txn_per_day, config.max_txn_per_day)


def hour_of_day(rng: random.Random) -> int:
    return rng.choices(range(24), weights=HOUR_WEIGHTS)[0]


def liters(rng: random.Random) -> Decimal:
    return Decimal(rng.randint(MIN_MILLILITERS, MAX_MILLILITERS)).scaleb(-3)
