"""`recon` command line entry point."""

import typer

from reconagent.cli import analyze, anomaly, data, db, gate, scenario
from reconagent.cli import run as run_cli
from reconagent.cli.context import Options

app = typer.Typer(no_args_is_help=True, help="ReconAgent reconciliation commands.")
app.add_typer(db.app, name="db")
app.add_typer(data.app, name="data")
app.add_typer(anomaly.app, name="anomaly")
app.add_typer(scenario.app, name="scenario")
app.add_typer(run_cli.app, name="run")
app.command("profile")(analyze.profile)
app.command("diff")(analyze.diff)
app.command("gate")(gate.gate)
app.command("gate-agents")(run_cli.gate_agents)


@app.callback()
def main(
    ctx: typer.Context,
    json_output: bool = typer.Option(False, "--json", help="Machine readable output."),
    debug: bool = typer.Option(False, "--debug", help="Show stack traces."),
) -> None:
    ctx.obj = Options(json_output=json_output, debug=debug)


def run() -> None:
    app()
