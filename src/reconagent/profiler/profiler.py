"""Collect aggregates from both sides. Read-only: uses reader credentials."""

from reconagent.adapters.ports import SourceReader, WarehouseReader
from reconagent.domain.findings import (
    DuplicateGroup,
    HourlyCell,
    Profile,
    ProfileCell,
    ProfileRequest,
)
from reconagent.errors import ReconError
from reconagent.pipeline.extract import fetch_meta
from reconagent.profiler import queries


def profile(source: SourceReader, warehouse: WarehouseReader, request: ProfileRequest) -> Profile:
    scanned_before = warehouse.scanned_bytes
    scenario_id, checksum = _loaded_scenario(source, warehouse)
    dataset = warehouse.dataset
    daily = warehouse.query(queries.warehouse_daily(dataset, request))
    hourly = warehouse.query(queries.warehouse_hourly(warehouse.dialect, dataset, request))
    duplicates = warehouse.query(queries.warehouse_duplicates(dataset, request))
    return Profile(
        request=request,
        scenario_id=scenario_id,
        source_checksum=checksum,
        source=_cells(source.query(queries.source_daily(source.dialect, request))),
        warehouse=_cells(daily),
        source_hourly=_hours(source.query(queries.source_hourly(source.dialect, request))),
        warehouse_hourly=_hours(hourly),
        duplicates=tuple(DuplicateGroup(**row) for row in duplicates),
        scanned_bytes=warehouse.scanned_bytes - scanned_before,
    )


def _loaded_scenario(source: SourceReader, warehouse: WarehouseReader) -> tuple[str, str]:
    meta = fetch_meta(source)
    table = f"{warehouse.dataset}.load_meta"
    loaded = warehouse.query(f"SELECT scenario_id, source_checksum FROM {table}")
    if meta is None or not loaded:
        raise ReconError("nothing to compare: run `recon data generate` and `recon data load`")
    if loaded[0]["source_checksum"] != meta.checksum:
        raise ReconError("warehouse was loaded from other source data: run `recon data load`")
    return loaded[0]["scenario_id"], meta.checksum


def _cells(rows: list[dict]) -> tuple[ProfileCell, ...]:
    return tuple(ProfileCell(**row) for row in rows)


def _hours(rows: list[dict]) -> tuple[HourlyCell, ...]:
    return tuple(HourlyCell(**row) for row in rows)
