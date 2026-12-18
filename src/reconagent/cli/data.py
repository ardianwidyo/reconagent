"""`recon data generate|load|reset`."""

from datetime import datetime
from time import perf_counter

import typer

from reconagent.cli import context
from reconagent.cli.output import emit, guarded
from reconagent.domain.scenario import DEFAULT_START, GenerationConfig, ScenarioSpec
from reconagent.errors import ReconError
from reconagent.pipeline.extract import fetch_meta
from reconagent.pipeline.service import generate_source, load_scenario

app = typer.Typer(no_args_is_help=True, help="Generate and load synthetic data.")


@app.command()
@guarded
def generate(
    ctx: typer.Context,
    seed: int = typer.Option(..., help="Random seed."),
    start_date: datetime = typer.Option(
        DEFAULT_START.isoformat(), formats=["%Y-%m-%d"], help="First business day (WIB)."
    ),
    days: int = typer.Option(30, help="Number of days (1-90)."),
    force: bool = typer.Option(False, "--force", help="Overwrite existing source data."),
) -> None:
    """Create source master data and transactions."""
    request = GenerationConfig(seed=seed, start_date=start_date.date(), days=days)
    started = perf_counter()
    config = context.settings()
    with context.hold_demo_lock(config, "reset"):
        store = context.source_writer(config)
        meta = generate_source(request, store, force)
    result = {**meta.model_dump(mode="json"), "duration_s": round(perf_counter() - started, 1)}
    emit(ctx, result, f"seed={meta.seed} rows={meta.row_count} checksum={meta.checksum}")


def _load_clean(ctx: typer.Context) -> None:
    config = context.settings()
    started = perf_counter()
    with context.hold_demo_lock(config, "reset"):
        source = context.source_writer(config)
        meta = fetch_meta(source)
        if meta is None:
            raise ReconError("no source data: run `recon data generate` first")
        result = load_scenario(
            ScenarioSpec(seed=meta.seed), source, context.warehouse_writer(config),
            context.truth_store(config),
        )
    output = {**result.model_dump(), "duration_s": round(perf_counter() - started, 1)}
    emit(ctx, output, f"loaded {result.row_count} rows as {result.scenario_id}")


@app.command()
@guarded
def load(ctx: typer.Context) -> None:
    """Load the source into the warehouse without anomalies."""
    _load_clean(ctx)


@app.command()
@guarded
def reset(ctx: typer.Context) -> None:
    """Return the warehouse to the clean scenario."""
    _load_clean(ctx)
