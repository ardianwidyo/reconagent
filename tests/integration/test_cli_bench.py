"""`recon bench` and `recon bench report` (T063)."""

import json

from bench_support import SIZES, BenchLab
from typer.testing import CliRunner

from reconagent.bench import runner
from reconagent.cli import bench as bench_cli
from reconagent.cli import context
from reconagent.cli.main import app
from reconagent.config import Settings

RUNNER = CliRunner()


def test_bench_writes_results_and_report_renders_them(monkeypatch, tmp_path):
    lab = BenchLab()
    monkeypatch.setattr(context, "settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(context, "bench_dependencies", lambda _cfg: lab.dependencies())
    monkeypatch.setattr(
        bench_cli, "run_bench",
        lambda deps, **kwargs: runner.run_bench(deps, **kwargs, **SIZES),
    )
    out = tmp_path / "results.json"
    done = RUNNER.invoke(app, ["bench", "--seeds", "42", "--out", str(out)])
    assert done.exit_code == 0, done.output
    assert "resolved=6/6" in done.stdout
    assert json.loads(out.read_text(encoding="utf-8"))["seeds"] == [42]

    report = RUNNER.invoke(app, ["bench", "report", "--in", str(out)])
    assert report.exit_code == 0, report.output
    assert "| Fixed and re-reconciled to zero | 6/6 |" in report.stdout

    missing = RUNNER.invoke(app, ["bench", "report", "--in", str(tmp_path / "no.json")])
    assert missing.exit_code == 1
    bad = RUNNER.invoke(app, ["bench", "--seeds", "x", "--out", str(out)])
    assert bad.exit_code == 2
