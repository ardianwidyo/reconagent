from decimal import Decimal

from reconagent.synth.checksum import checksum
from reconagent.synth.generator import generate_transactions


def test_checksum_ignores_order_and_detects_change(small_config):
    transactions = generate_transactions(small_config)
    digest = checksum(transactions)
    assert len(digest) == 64
    assert checksum(list(reversed(transactions))) == digest
    first = transactions[0]
    changed = first.model_copy(update={"amount": first.amount + Decimal("0.01")})
    assert checksum([changed, *transactions[1:]]) != digest


def test_checksum_is_stable_across_decimal_representations(small_config):
    txn = generate_transactions(small_config)[0]
    padded = txn.model_copy(update={"liters": txn.liters.normalize()})
    assert checksum([padded]) == checksum([txn])
