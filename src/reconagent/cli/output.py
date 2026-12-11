"""Shared CLI output and error mapping."""

import functools
import json
import traceback
from collections.abc import Callable
from typing import Any

import typer
from pydantic import ValidationError

from reconagent.cli.context import options
from reconagent.config import load_settings
from reconagent.errors import ReconError
from reconagent.log import redact

CONFIG_EXIT = 2


def emit(ctx: typer.Context, payload: dict[str, Any], text: str) -> None:
    typer.echo(json.dumps(payload) if options(ctx).json_output else text)


def _secrets() -> tuple[str, ...]:
    try:
        return load_settings().secrets()
    except ReconError:
        return ()


def _fail(ctx: typer.Context, message: str, code: int) -> None:
    secrets = _secrets()
    if options(ctx).debug:
        typer.echo(redact(traceback.format_exc(), secrets), err=True)
    typer.echo(f"error: {redact(message, secrets)}", err=True)
    raise typer.Exit(code)


def guarded(command: Callable[..., None]) -> Callable[..., None]:
    """Map domain errors to exit codes (contracts/cli.md)."""

    @functools.wraps(command)
    def wrapper(ctx: typer.Context, *args: Any, **kwargs: Any) -> None:
        try:
            command(ctx, *args, **kwargs)
        except ReconError as error:
            _fail(ctx, str(error), error.exit_code)
        except ValidationError as error:
            _fail(ctx, str(error), CONFIG_EXIT)

    return wrapper
