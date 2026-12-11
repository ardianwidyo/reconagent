"""`recon gate`: prove the phase gate and write an honest report."""

from pathlib import Path

import typer

from reconagent.cli import context
from reconagent.cli.output import emit, guarded
from reconagent.domain.scenario import GenerationConfig
from reconagent.errors import GateFailed
from reconagent.gate.report import GateReport, write_report
from reconagent.gate.runner import Services, run_gate

DEFAULT_SEEDS = "42,43,44,45,46"


def config_for(seed: int) -> GenerationConfig:
    return GenerationConfig(seed=seed)


def _parse_seeds(text: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in text.split(","))
    except ValueError as error:
        raise typer.BadParameter("seeds must be comma-separated integers") from error


def _summary(report: GateReport) -> str:
    s = report.summary
    return (
        f"detected {s.detected}/{s.anomaly_scenarios}, expected hints "
        f"{s.expected_hints_found}/{s.anomaly_scenarios} (need {s.expected_hints_required}), "
        f"false alarms {s.false_alarms}/{s.clean_scenarios}, errors {s.errors}: "
        f"{'PASS' if report.passed else 'FAIL'}"
    )


@guarded
def gate(
    ctx: typer.Context,
    seeds: str = typer.Option(DEFAULT_SEEDS, help="Comma-separated data seeds."),
    out: Path = typer.Option(Path("bench/gate-results.json")),
) -> None:
    """Generate, inject, reconcile and score every scenario."""
    parsed = _parse_seeds(seeds)
    config = context.settings()
    services = Services(
        source=context.source_writer(config),
        source_reader=context.source_reader(config),
        warehouse=context.warehouse_writer(config),
        warehouse_reader=context.warehouse_reader(config),
        truth=context.truth_store(config),
    )
    report = run_gate(parsed, config_for, services)
    write_report(report, out)
    emit(ctx, report.model_dump(mode="json"), _summary(report))
    if not report.passed:
        raise GateFailed(f"gate not passed, see {out}")
