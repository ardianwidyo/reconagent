from datetime import date

import pytest

from reconagent.adapters.sql_guard import validate_select
from reconagent.domain.findings import ProfileRequest
from reconagent.profiler import queries

REQUEST = ProfileRequest(start_date=date(2026, 11, 1), end_date=date(2026, 11, 30))


@pytest.mark.parametrize("dialect", ["postgres", "bigquery", "duckdb"])
def test_every_query_is_a_single_select(dialect):
    built = [
        queries.source_daily(dialect, REQUEST),
        queries.source_daily(dialect, REQUEST, outlet="NF-001", product="N90"),
        queries.source_hourly(dialect, REQUEST),
        queries.warehouse_daily("recon_wh", REQUEST),
        queries.warehouse_daily("recon_wh", REQUEST, outlet="NF-001", product="N90"),
        queries.warehouse_hourly(dialect, "recon_wh", REQUEST),
        queries.warehouse_duplicates("recon_wh", REQUEST),
    ]
    for sql in built:
        assert validate_select(sql, dialect) == sql


@pytest.mark.parametrize("bad", ["NF-001' OR '1'='1", "a;DROP", ""])
def test_codes_are_validated_before_they_are_inlined(bad):
    with pytest.raises(ValueError):
        queries.source_daily("postgres", REQUEST, outlet=bad)
