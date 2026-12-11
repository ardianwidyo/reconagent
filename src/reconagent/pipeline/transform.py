"""Pure source-to-staging transformation."""

from collections.abc import Iterable, Mapping

from reconagent.domain.master import Outlet
from reconagent.domain.transactions import SourceTransaction, StagingRow, wib_date

OutletMap = Mapping[str, str]


def default_outlet_map(outlets: Iterable[Outlet]) -> dict[str, str]:
    """Every POS code (current or legacy) maps to the outlet that owns it."""
    mapping: dict[str, str] = {}
    for outlet in outlets:
        mapping[outlet.outlet_code] = outlet.outlet_code
        if outlet.legacy_code:
            mapping[outlet.legacy_code] = outlet.outlet_code
    return mapping


def to_staging(
    transactions: Iterable[SourceTransaction], outlet_map: OutletMap, scenario_id: str
) -> list[StagingRow]:
    return [_stage(txn, outlet_map, scenario_id) for txn in transactions]


def _stage(txn: SourceTransaction, outlet_map: OutletMap, scenario_id: str) -> StagingRow:
    day = wib_date(txn.txn_ts)
    outlet = outlet_map[txn.pos_outlet_code]
    return StagingRow(
        **txn.model_dump(exclude={"outlet_code"}),
        outlet_code=outlet,
        batch_id=f"{outlet}-{day:%Y%m%d}",
        business_date=day,
        load_date=day,
        scenario_id=scenario_id,
    )
