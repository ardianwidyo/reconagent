"""Run the real CLI against the DuckDB backend."""

import json

from typer.testing import CliRunner

from reconagent.cli import context
from reconagent.cli.main import app


def patch_backend(monkeypatch, backend):
    for name in ("source_writer", "source_reader", "warehouse_writer", "warehouse_reader"):
        monkeypatch.setattr(context, name, lambda config, b=backend: b)
    monkeypatch.setattr(context, "truth_store", lambda config: backend.truth)


def invoke(*args: str):
    return CliRunner().invoke(app, ["--json", *args])


def payload(result) -> dict:
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)
