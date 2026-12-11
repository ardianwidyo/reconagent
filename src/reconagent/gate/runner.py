"""Run every scenario for every seed and compare with the ground truth."""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from time import perf_counter

from reconagent.adapters.ports import (
    SourceReader,
    SourceWriter,
    TruthStore,
    WarehouseReader,
    WarehouseWriter,
)
from reconagent.diff.diff import run_diff
from reconagent.domain.findings import DiffResult, ProfileRequest
from reconagent.domain.scenario import AnomalySpec, AnomalyType, GenerationConfig, ScenarioSpec
from reconagent.errors import ReconError
from reconagent.gate.report import GateReport, GateScenarioResult, build_report
from reconagent.pipeline.service import generate_source, load_scenario
from reconagent.profiler.profiler import profile

EXPECTED_HINT = {
    AnomalyType.DUPLICATE: "duplicate_ids",
    AnomalyType.TIMEZONE_SHIFT: "hour_concentration",
    AnomalyType.LATE_ARRIVAL: "date_shift_pair",
    AnomalyType.FAILED_BATCH: "missing_batch",
    AnomalyType.OUTLET_MAPPING: "offsetting_outlets",
    AnomalyType.ROUNDING: "small_widespread",
}
_logger = logging.getLogger("reconagent")


@dataclass(frozen=True)
class Services:
    source: SourceWriter
    source_reader: SourceReader
    warehouse: WarehouseWriter
    warehouse_reader: WarehouseReader
    truth: TruthStore


def run_gate(
    seeds: Sequence[int],
    config_for: Callable[[int], GenerationConfig],
    services: Services,
) -> GateReport:
    results = [r for seed in seeds for r in _run_seed(config_for(seed), services)]
    return build_report(seeds, results)


def _run_seed(config: GenerationConfig, services: Services) -> list[GateScenarioResult]:
    kinds: list[AnomalyType | None] = [None, *AnomalyType]
    try:
        generate_source(config, services.source, force=True)
    except ReconError as error:
        return [_failed(config.seed, kind, str(error), 0.0) for kind in kinds]
    return [_run_scenario(config, kind, services) for kind in kinds]


def _run_scenario(
    config: GenerationConfig, kind: AnomalyType | None, services: Services
) -> GateScenarioResult:
    started = perf_counter()
    anomalies = (AnomalySpec(anomaly_type=kind, anomaly_seed=config.seed),) if kind else ()
    spec = ScenarioSpec(seed=config.seed, anomalies=anomalies)
    request = ProfileRequest(
        start_date=config.start_date,
        end_date=config.start_date + timedelta(config.days - 1),
    )
    try:
        loaded = load_scenario(spec, services.source, services.warehouse, services.truth)
        collected = profile(services.source_reader, services.warehouse_reader, request)
        outcome = run_diff(collected, services.warehouse_reader.dataset)
        return _judge(config.seed, loaded.scenario_id, outcome, services.truth,
                      perf_counter() - started)
    except ReconError as error:
        _logger.error("scenario %s failed: %s", spec.label, error)
        return _failed(config.seed, kind, str(error), perf_counter() - started)


def _judge(
    seed: int, scenario_id: str, outcome: DiffResult, truth: TruthStore, seconds: float
) -> GateScenarioResult:
    record = truth.get(scenario_id)
    if record is None:
        raise ReconError(f"ground truth missing for {scenario_id}")
    found = tuple(sorted({hint.hint_type for hint in outcome.hints}))
    injected = tuple(label.anomaly_type for label in record.labels)
    return GateScenarioResult(
        label=record.label,
        scenario_id=scenario_id,
        seed=seed,
        injected=tuple(kind.value for kind in injected),
        detected=bool(outcome.discrepancies) or bool(found and not injected),
        expected_hint_found=all(EXPECTED_HINT[kind] in found for kind in injected),
        found_hints=found,
        duration_s=round(seconds, 2),
        scanned_bytes=outcome.totals.scanned_bytes,
    )


def _failed(
    seed: int, kind: AnomalyType | None, message: str, seconds: float
) -> GateScenarioResult:
    injected = (kind.value,) if kind else ()
    return GateScenarioResult(
        label=f"s{seed}-{kind.value if kind else 'clean'}", scenario_id=None, seed=seed,
        injected=injected, detected=False, expected_hint_found=False, found_hints=(),
        duration_s=round(seconds, 2), scanned_bytes=0, error=message,
    )
