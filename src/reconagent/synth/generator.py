"""Deterministic synthetic sales for the fictional Nusa Fuel network."""

import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from reconagent.domain.master import Outlet, Product
from reconagent.domain.scenario import OUTLET_COUNT, GenerationConfig
from reconagent.domain.transactions import WIB_OFFSET, SourceTransaction, money
from reconagent.synth import distributions

LEGACY_CODES = {"NF-007": "OLD-07", "NF-013": "OLD-13"}
LEGACY_SHARE = 0.3
REGIONS = ("Barat", "Timur", "Utara", "Selatan")
OUTLET_NAMES = (
    "Cempaka", "Melati", "Kenanga", "Mawar", "Anggrek", "Flamboyan", "Bougenville", "Teratai",
    "Dahlia", "Kamboja", "Seruni", "Wijaya", "Tanjung", "Merbau", "Meranti", "Akasia",
    "Beringin", "Cemara", "Palem", "Jati",
)
PRODUCTS = (
    ("N90", "Nusa 90", "10150.75"),
    ("N92", "Nusa 92", "12480.30"),
    ("NDSL", "Nusa Diesel", "6920.85"),
)


def master_outlets() -> list[Outlet]:
    outlets = []
    for index in range(OUTLET_COUNT):
        code = f"NF-{index + 1:03d}"
        outlets.append(
            Outlet(
                outlet_code=code,
                legacy_code=LEGACY_CODES.get(code),
                name=f"Nusa Fuel {OUTLET_NAMES[index]}",
                region=REGIONS[index % len(REGIONS)],
            )
        )
    return outlets


def master_products() -> list[Product]:
    return [Product(product_code=c, name=n, price_per_liter=Decimal(p)) for c, n, p in PRODUCTS]


def generate_transactions(config: GenerationConfig) -> list[SourceTransaction]:
    outlets, products = master_outlets(), master_products()
    return [
        txn
        for offset in range(config.days)
        for outlet in outlets
        for txn in _outlet_day(config, outlet, products, config.start_date + timedelta(offset))
    ]


def _outlet_day(
    config: GenerationConfig, outlet: Outlet, products: list[Product], day: date
) -> list[SourceTransaction]:
    rng = random.Random(f"{config.seed}:{outlet.outlet_code}:{day.isoformat()}")
    count = distributions.txn_count(rng, config)
    return [_transaction(rng, outlet, products, day, seq) for seq in range(1, count + 1)]


def _transaction(
    rng: random.Random, outlet: Outlet, products: list[Product], day: date, seq: int
) -> SourceTransaction:
    wib = datetime(day.year, day.month, day.day, distributions.hour_of_day(rng),
                   rng.randrange(60), rng.randrange(60), tzinfo=UTC)
    product = rng.choices(products, weights=distributions.PRODUCT_WEIGHTS)[0]
    volume = distributions.liters(rng)
    old_code = outlet.legacy_code is not None and rng.random() < LEGACY_SHARE
    return SourceTransaction(
        transaction_id=f"{outlet.outlet_code}-{day:%Y%m%d}-{seq:05d}",
        outlet_code=outlet.outlet_code,
        pos_outlet_code=outlet.legacy_code if old_code else outlet.outlet_code,
        product_code=product.product_code,
        txn_ts=wib - WIB_OFFSET,
        liters=volume,
        price_per_liter=product.price_per_liter,
        amount=money(volume * product.price_per_liter),
    )
