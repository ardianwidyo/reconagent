from reconagent.domain.transactions import wib_date
from reconagent.pipeline.transform import default_outlet_map, to_staging
from reconagent.synth.generator import generate_transactions, master_outlets


def test_clean_transform(small_config):
    source = generate_transactions(small_config)
    before = list(source)
    rows = to_staging(source, default_outlet_map(master_outlets()), "scn_00000000")
    assert source == before
    assert len(rows) == len(source)
    for txn, row in zip(source, rows, strict=True):
        assert row.transaction_id == txn.transaction_id
        assert row.outlet_code == txn.outlet_code
        assert row.business_date == row.load_date == wib_date(txn.txn_ts)
        assert row.batch_id == f"{txn.outlet_code}-{row.business_date:%Y%m%d}"
