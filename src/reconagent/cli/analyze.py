"""`recon profile` and `recon diff`. Read-only credentials only."""

from datetime import datetime
from pathlib import Path

import typer

from reconagent.cli import context
from reconagent.cli.output import emit, guarded
from reconagent.diff.diff import run_diff
from reconagent.diff.notes import range_notes
from reconagent.domain.findings import DiffResult, Profile, ProfileRequest
from reconagent.errors import ReconError
from reconagent.profiler.profiler import profile as run_profile

DATE_FORMATS = ["%Y-%m-%d"]


def _write(path: Path | None, text: str) -> None:
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _live_profile(start: datetime, end: datetime) -> Profile:
    config = context.settings()
    request = ProfileRequest(start_date=start.date(), end_date=end.date())
    return run_profile(
        context.source_reader(config), context.warehouse_reader(config), request
    )


@guarded
def profile(
    ctx: typer.Context,
    start: datetime = typer.Option(..., formats=DATE_FORMATS),
    end: datetime = typer.Option(..., formats=DATE_FORMATS),
    out: Path | None = typer.Option(None, help="Write the profile JSON here."),
) -> None:
    """Aggregate both sides for a date range."""
    result = _live_profile(start, end)
    _write(out, result.model_dump_json(indent=2))
    emit(
        ctx, result.model_dump(mode="json"),
        f"{len(result.source)} source cells, {len(result.warehouse)} warehouse cells",
    )


def _load_profile(path: Path) -> Profile:
    try:
        return Profile.model_validate_json(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ReconError(f"cannot read profile {path}: {error.strerror}") from error


def _summary(result: DiffResult) -> str:
    lines = [
        f"{result.totals.discrepancy_count} discrepancies, "
        f"net amount delta {result.totals.delta.amount:f}"
    ]
    lines += [
        f"  {d.business_date} {d.outlet_code} {d.product_code} {d.delta.amount:f}"
        for d in result.discrepancies[:10]
    ]
    lines += [f"hint: {h.hint_type}" for h in result.hints]
    return "\n".join(lines)


@guarded
def diff(
    ctx: typer.Context,
    start: datetime | None = typer.Option(None, formats=DATE_FORMATS),
    end: datetime | None = typer.Option(None, formats=DATE_FORMATS),
    profile_path: Path | None = typer.Option(None, "--profile", help="Use a saved profile."),
    out: Path | None = typer.Option(None, help="Write the diff JSON here."),
) -> None:
    """Compare source and warehouse."""
    if profile_path:
        collected = _load_profile(profile_path)
    elif start and end:
        collected = _live_profile(start, end)
    else:
        raise typer.BadParameter("give --start and --end, or --profile")
    result = run_diff(collected, context.settings().bq_dataset)
    _write(out, result.model_dump_json(indent=2))
    for note in range_notes(result):
        typer.echo(f"note: {note}", err=True)
    emit(ctx, result.model_dump(mode="json"), _summary(result))
