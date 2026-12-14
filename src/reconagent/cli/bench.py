"""`recon bench`: the official, repeatable benchmark."""

import subprocess
from pathlib import Path

import typer

from reconagent.bench.report import render_markdown
from reconagent.bench.runner import run_bench
from reconagent.cli import context
from reconagent.cli.output import emit, guarded
from reconagent.domain.bench import BenchModels, BenchResults
from reconagent.errors import ConfigError, ReconError
from reconagent.reporter.service import report_run

DEFAULT_SEEDS = "42,43,44,45,46"
DEFAULT_OUT = Path("bench/results.json")
app = typer.Typer(help="Official benchmark (Phase 3).")


def _git_commit() -> str:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            capture_output=True, text=True, check=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return done.stdout.strip() or "unknown"


def _parse_seeds(raw: str) -> tuple[int, ...]:
    try:
        seeds = tuple(int(part.strip()) for part in raw.split(",") if part.strip())
    except ValueError as error:
        raise ConfigError(f"invalid --seeds: {raw!r}") from error
    if not seeds:
        raise ConfigError("--seeds must include at least one integer")
    return seeds


@app.callback(invoke_without_command=True)
@guarded
def bench(
    ctx: typer.Context,
    seeds: str = typer.Option(DEFAULT_SEEDS, "--seeds", help="Comma-separated seeds."),
    out: Path = typer.Option(DEFAULT_OUT, "--out", help="Results file."),
    resume: bool = typer.Option(False, "--resume", help="Skip scenarios already in --out."),
    with_reporter: bool = typer.Option(
        False, "--with-reporter", help="Open a GitHub issue for every executed run."
    ),
) -> None:
    """Run 6 anomalies and 1 clean scenario per seed. Exit 0 whatever the numbers are."""
    if ctx.invoked_subcommand is not None:
        return
    cfg = context.settings()
    reporter = None
    if with_reporter:
        cfg.require_reporter()
        tickets = context.reporter_dependencies(cfg)
        reporter = lambda run_id: report_run(tickets, run_id)  # noqa: E731
    results = run_bench(
        context.bench_dependencies(cfg),
        seeds=_parse_seeds(seeds),
        out=out,
        resume=resume,
        reporter=reporter,
        models=BenchModels(primary=cfg.gemini_model, fallback=cfg.gemini_fallback_model),
        git_commit=_git_commit(),
    )
    summary = results.summary
    emit(
        ctx,
        results.model_dump(mode="json"),
        f"bench: detected={summary.detected}/{summary.anomaly_total}, "
        f"diagnosed={summary.diagnosis_correct}/{summary.anomaly_total}, "
        f"resolved={summary.resolved}/{summary.anomaly_total}, "
        f"false_alarms={summary.false_alarms}/{summary.clean_total}, "
        f"errors={summary.error_runs} -> {out}",
    )


@app.command("report")
@guarded
def bench_report(
    ctx: typer.Context,
    source: Path = typer.Option(DEFAULT_OUT, "--in", help="Results file to render."),
) -> None:
    try:
        results = BenchResults.model_validate_json(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ReconError(f"cannot read {source.name}: {type(error).__name__}") from error
    emit(ctx, results.model_dump(mode="json"), render_markdown(results))
