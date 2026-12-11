"""Order-independent fingerprint of source transactions (data-model.md section 5)."""

import hashlib
from collections.abc import Iterable

from reconagent.domain.transactions import SourceTransaction


def _line(txn: SourceTransaction) -> str:
    return "|".join(
        (
            txn.transaction_id,
            txn.outlet_code,
            txn.product_code,
            txn.txn_ts.isoformat(),
            f"{txn.liters:.3f}",
            f"{txn.price_per_liter:.2f}",
            f"{txn.amount:.2f}",
        )
    )


def checksum(transactions: Iterable[SourceTransaction]) -> str:
    digest = hashlib.sha256()
    for txn in sorted(transactions, key=lambda t: t.transaction_id):
        digest.update(_line(txn).encode("utf-8") + b"\n")
    return digest.hexdigest()
