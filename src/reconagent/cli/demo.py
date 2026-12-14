"""`recon demo`: operator controls for the public demo."""

import logging

import typer

from reconagent.cli import context
from reconagent.cli.output import emit, guarded
from reconagent.demo.service import DemoService
from reconagent.demo.worker import DemoWorker

app = typer.Typer(no_args_is_help=True, help="Public demo maintenance (Phase 3).")
_LOG = logging.getLogger("reconagent.demo")


@app.command("reset")
@guarded
def demo_reset(ctx: typer.Context) -> None:
    """Reload the clean scenario; fails while another operation holds the lock."""
    cfg = context.settings()
    result = DemoService(context.demo_dependencies(cfg), DemoWorker()).reset()
    emit(ctx, result.model_dump(mode="json"), f"demo reset: {result.row_count} rows loaded")


@app.command("unlock")
@guarded
def demo_unlock(ctx: typer.Context) -> None:
    """Emergency only: release the lock whoever holds it."""
    cfg = context.settings()
    context.demo_lock(cfg).force_release()
    _LOG.warning("demo lock force-released by the operator")
    emit(ctx, {"unlocked": True}, "demo lock released")
