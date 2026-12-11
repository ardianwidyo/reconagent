"""Gate results and the pass rule (spec SC-001 to SC-003)."""

import math
from collections.abc import Sequence
from pathlib import Path

from reconagent.domain.base import Frozen

HINT_PASS_RATIO = 28 / 30
SLOW_SCENARIO_SECONDS = 120.0


class GateScenarioResult(Frozen):
    label: str
    scenario_id: str | None
    seed: int
    injected: tuple[str, ...]
    detected: bool
    expected_hint_found: bool
    found_hints: tuple[str, ...]
    duration_s: float
    scanned_bytes: int
    error: str | None = None


class GateSummary(Frozen):
    anomaly_scenarios: int
    detected: int
    expected_hints_found: int
    expected_hints_required: int
    clean_scenarios: int
    false_alarms: int
    errors: int
    slow_scenarios: int
    scanned_bytes: int


class GateReport(Frozen):
    seeds: tuple[int, ...]
    passed: bool
    summary: GateSummary
    results: tuple[GateScenarioResult, ...]


def summarize(results: Sequence[GateScenarioResult]) -> GateSummary:
    anomalies = [r for r in results if r.injected]
    clean = [r for r in results if not r.injected]
    return GateSummary(
        anomaly_scenarios=len(anomalies),
        detected=sum(r.detected for r in anomalies),
        expected_hints_found=sum(r.expected_hint_found for r in anomalies),
        # round() first so 30 * 28/30 does not become 29 through float error
        expected_hints_required=math.ceil(round(len(anomalies) * HINT_PASS_RATIO, 6)),
        clean_scenarios=len(clean),
        false_alarms=sum(r.detected for r in clean),
        errors=sum(r.error is not None for r in results),
        slow_scenarios=sum(r.duration_s > SLOW_SCENARIO_SECONDS for r in results),
        scanned_bytes=sum(r.scanned_bytes for r in results),
    )


def build_report(seeds: Sequence[int], results: Sequence[GateScenarioResult]) -> GateReport:
    summary = summarize(results)
    passed = (
        summary.anomaly_scenarios > 0
        and summary.errors == 0
        and summary.detected == summary.anomaly_scenarios
        and summary.expected_hints_found >= summary.expected_hints_required
        and summary.false_alarms == 0
    )
    return GateReport(seeds=tuple(seeds), passed=passed, summary=summary, results=tuple(results))


def write_report(report: GateReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
