"""`recon health`."""

import typer

from reconagent.cli import context
from reconagent.cli.output import emit, guarded
from reconagent.health import run_health_checks


@guarded
def health(ctx: typer.Context) -> None:
    """Exit 1 when any component is unavailable; details never contain secrets."""
    report = run_health_checks(context.settings())
    lines = [f"{'ok  ' if c.ok else 'FAIL'} {c.name}: {c.detail}" for c in report.checks]
    emit(ctx, report.model_dump(mode="json"), "\n".join(lines))
    if not report.healthy:
        raise typer.Exit(1)
