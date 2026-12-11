"""`recon scenario show`: reveal ground truth to the operator."""

import json

import typer

from reconagent.cli import context
from reconagent.cli.output import emit, guarded
from reconagent.errors import ReconError

app = typer.Typer(no_args_is_help=True, help="Inspect ground truth (operator only).")


@app.command()
@guarded
def show(
    ctx: typer.Context,
    scenario_id: str | None = typer.Argument(None, help="Defaults to the loaded scenario."),
) -> None:
    """Show the labels of a scenario."""
    config = context.settings()
    if scenario_id is None:
        warehouse = context.warehouse_writer(config)
        rows = warehouse.query(f"SELECT scenario_id FROM {warehouse.dataset}.load_meta")
        if not rows:
            raise ReconError("warehouse is empty: run `recon data load` first")
        scenario_id = rows[0]["scenario_id"]
    record = context.truth_store(config).get(scenario_id)
    if record is None:
        raise ReconError(f"unknown scenario: {scenario_id}")
    data = record.model_dump(mode="json")
    emit(ctx, data, json.dumps(data, indent=2))
