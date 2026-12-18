"""`recon anomaly list|inject`."""

from time import perf_counter

import typer

from reconagent.anomalies.registry import DESCRIPTIONS
from reconagent.cli import context
from reconagent.cli.output import emit, guarded
from reconagent.domain.scenario import MAX_ANOMALIES, AnomalySpec, AnomalyType, ScenarioSpec
from reconagent.errors import ReconError
from reconagent.pipeline.extract import fetch_meta
from reconagent.pipeline.service import load_scenario

app = typer.Typer(no_args_is_help=True, help="Inject labelled anomalies.")


@app.command("list")
@guarded
def list_types(ctx: typer.Context) -> None:
    """Show the six anomaly types."""
    items = [{"type": k.value, "description": v} for k, v in DESCRIPTIONS.items()]
    emit(ctx, {"anomalies": items}, "\n".join(f"{i['type']:16} {i['description']}" for i in items))


@app.command()
@guarded
def inject(
    ctx: typer.Context,
    types: list[AnomalyType] = typer.Argument(..., help="One or two anomaly types."),
    anomaly_seed: int | None = typer.Option(None, help="Defaults to the data seed."),
) -> None:
    """Reload the warehouse from the source with anomalies."""
    if len(types) > MAX_ANOMALIES or len(set(types)) != len(types):
        raise typer.BadParameter("give one or two different anomaly types")
    config = context.settings()
    started = perf_counter()
    with context.hold_demo_lock(config, "inject"):
        source = context.source_writer(config)
        meta = fetch_meta(source)
        if meta is None:
            raise ReconError("no source data: run `recon data generate` first")
        seed = meta.seed if anomaly_seed is None else anomaly_seed
        spec = ScenarioSpec(
            seed=meta.seed,
            anomalies=tuple(AnomalySpec(anomaly_type=t, anomaly_seed=seed) for t in types),
        )
        result = load_scenario(
            spec, source, context.warehouse_writer(config), context.truth_store(config)
        )
    # Deliberately no ground-truth details here (see `recon scenario show`).
    output = {
        "scenario_id": result.scenario_id,
        "anomalies": [t.value for t in types],
        "row_count": result.row_count,
        "duration_s": round(perf_counter() - started, 1),
    }
    emit(ctx, output, f"injected {', '.join(output['anomalies'])} as {result.scenario_id}")
