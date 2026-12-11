from datetime import date, timedelta
from decimal import Decimal

import pytest

from reconagent.domain.findings import (
    DuplicateGroup,
    HourlyCell,
    Profile,
    ProfileCell,
    ProfileRequest,
)

DAY = date(2026, 11, 2)
OUTLETS = ("NF-001", "NF-002", "NF-003", "NF-004")


def cell(outlet, day=DAY, amount="1000000", liters="100", count=10, product="N90"):
    return ProfileCell(
        business_date=day, outlet_code=outlet, product_code=product, txn_count=count,
        liters=Decimal(liters), amount=Decimal(amount),
    )


def hourly(outlet, hour, amount, day=DAY):
    return HourlyCell(
        business_date=day, hour_wib=hour, outlet_code=outlet,
        liters=Decimal(1), amount=Decimal(amount),
    )


@pytest.fixture
def make_profile():
    def build(source=(), warehouse=(), source_hourly=(), warehouse_hourly=(), duplicates=()):
        return Profile(
            request=ProfileRequest(start_date=DAY - timedelta(1), end_date=DAY + timedelta(5)),
            scenario_id="scn_00000000", source_checksum="0" * 64,
            source=tuple(source), warehouse=tuple(warehouse),
            source_hourly=tuple(source_hourly), warehouse_hourly=tuple(warehouse_hourly),
            duplicates=tuple(duplicates),
        )

    return build


__all__ = ["DAY", "OUTLETS", "DuplicateGroup", "cell", "hourly"]
