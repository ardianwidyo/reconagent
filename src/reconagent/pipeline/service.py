"""Orchestration used by the CLI and the gate."""

from reconagent.adapters.ports import SourceReader, SourceWriter, TruthStore, WarehouseWriter
from reconagent.anomalies.registry import apply_anomalies
from reconagent.domain.base import Frozen
from reconagent.domain.scenario import (
    GenerationConfig,
    ScenarioRecord,
    ScenarioSpec,
    new_scenario_id,
)
from reconagent.domain.transactions import GenerationMeta
from reconagent.errors import ReconError
from reconagent.pipeline import extract, load, transform
from reconagent.synth.checksum import checksum
from reconagent.synth.generator import generate_transactions, master_outlets, master_products


class LoadResult(Frozen):
    scenario_id: str
    row_count: int
    source_checksum: str


def generate_source(
    config: GenerationConfig, store: SourceWriter, force: bool
) -> GenerationMeta:
    existing = extract.fetch_meta(store)
    wanted = (config.seed, config.start_date, config.days)
    if existing and (existing.seed, existing.start_date, existing.days) == wanted:
        return existing
    if existing and not force:
        raise ReconError(
            f"source already holds data for seed {existing.seed}; use --force to overwrite"
        )
    transactions = generate_transactions(config)
    meta = GenerationMeta(
        seed=config.seed, start_date=config.start_date, days=config.days,
        row_count=len(transactions), checksum=checksum(transactions),
    )
    store.replace_source(master_outlets(), master_products(), transactions, meta)
    return meta


def load_scenario(
    spec: ScenarioSpec, source: SourceReader, warehouse: WarehouseWriter, truth: TruthStore
) -> LoadResult:
    meta = extract.fetch_meta(source)
    if meta is None:
        raise ReconError("no source data: run `recon data generate` first")
    outlet_map = transform.default_outlet_map(extract.fetch_outlets(source))
    scenario_id = new_scenario_id()
    clean = transform.to_staging(extract.stream_transactions(source), outlet_map, scenario_id)
    outcome = apply_anomalies(clean, outlet_map, spec.anomalies)
    anomaly_seed = spec.anomalies[0].anomaly_seed if spec.anomalies else meta.seed
    # Truth is saved first so a loaded scenario always has a label.
    truth.save(
        ScenarioRecord(
            scenario_id=scenario_id, label=spec.label, seed=meta.seed,
            anomaly_seed=anomaly_seed, source_checksum=meta.checksum, labels=outcome.labels,
        )
    )
    load.load_warehouse(warehouse, outcome.rows, outcome.outlet_map, scenario_id, meta.checksum)
    return LoadResult(
        scenario_id=scenario_id, row_count=len(outcome.rows), source_checksum=meta.checksum
    )
