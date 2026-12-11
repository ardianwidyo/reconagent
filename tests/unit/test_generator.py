from collections import Counter, defaultdict

from reconagent.domain.transactions import MAX_LITERS, MIN_LITERS, wib_date, wib_hour
from reconagent.synth.generator import generate_transactions, master_outlets, master_products


def test_same_seed_is_identical_and_other_seed_differs(small_config):
    first = generate_transactions(small_config)
    assert first == generate_transactions(small_config)
    assert first != generate_transactions(small_config.model_copy(update={"seed": 43}))


def test_master_data_shape():
    outlets, products = master_outlets(), master_products()
    assert len(outlets) == 20
    assert sum(1 for outlet in outlets if outlet.legacy_code) == 2
    assert len(products) == 3
    assert all(product.price_per_liter % 1 != 0 for product in products)


def test_every_outlet_has_transactions_every_day(small_config):
    seen = defaultdict(set)
    for txn in generate_transactions(small_config):
        seen[txn.outlet_code].add(wib_date(txn.txn_ts))
    assert len(seen) == 20
    assert {len(days) for days in seen.values()} == {small_config.days}


def test_distribution_ids_and_liters(small_config):
    transactions = generate_transactions(small_config)
    early = sum(wib_hour(t.txn_ts) < 7 for t in transactions) / len(transactions)
    assert 0.06 <= early <= 0.14
    assert all(MIN_LITERS <= t.liters <= MAX_LITERS for t in transactions)
    assert len({t.transaction_id for t in transactions}) == len(transactions)


def test_legacy_outlets_send_only_part_of_each_day_with_old_code(small_config):
    legacy = {o.outlet_code: o.legacy_code for o in master_outlets() if o.legacy_code}
    codes = defaultdict(Counter)
    for t in generate_transactions(small_config):
        if t.outlet_code in legacy:
            codes[(t.outlet_code, wib_date(t.txn_ts))][t.pos_outlet_code] += 1
        else:
            assert t.pos_outlet_code == t.outlet_code
    for (outlet, _), counter in codes.items():
        assert counter[legacy[outlet]] > 0 and counter[outlet] > 0
