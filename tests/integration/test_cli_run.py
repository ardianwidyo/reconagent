"""CLI integration tests for `recon run` and `recon gate-agents` (T042)."""

import json
from datetime import UTC, datetime, timedelta

from executor_support import executor_deps
from fake_github import FakeGitHub
from fake_llm import FakeLLMClient, RecordingTracer
from phase3_support import REQUEST, agent_deps, build_scenario
from test_agent_graph import _scripted_llm
from typer.testing import CliRunner

from reconagent.adapters.demo_lock import MemoryDemoLock
from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.github_issues import GitHubIssues
from reconagent.adapters.ports import LLMResponse
from reconagent.adapters.run_store import MemoryRunStore
from reconagent.agents.service import AgentDependencies
from reconagent.cli import context
from reconagent.cli.main import app
from reconagent.config import Settings
from reconagent.demo.service import DemoDependencies
from reconagent.domain.agents import BudgetConfig
from reconagent.domain.scenario import GenerationConfig, ScenarioSpec
from reconagent.pipeline.service import generate_source, load_scenario

RUNNER = CliRunner()
CONFIG = GenerationConfig(seed=42, days=3, min_txn_per_day=20, max_txn_per_day=30)


def _patch_cli(monkeypatch, db: DuckDbBackend, store: MemoryRunStore, llm_factory):
    monkeypatch.setattr(context, "settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(context, "run_store", lambda _cfg: store)
    monkeypatch.setattr(context, "source_writer", lambda _cfg: db)
    monkeypatch.setattr(context, "warehouse_writer", lambda _cfg: db)
    monkeypatch.setattr(context, "truth_store", lambda _cfg: db.truth)
    lock = MemoryDemoLock()
    monkeypatch.setattr(context, "demo_lock", lambda _cfg: lock)
    monkeypatch.setattr(
        context,
        "agent_dependencies",
        lambda _cfg: AgentDependencies(
            source=db, warehouse=db, llm=llm_factory(), store=store,
            tracer=RecordingTracer(), primary_model="gemini-2.5-flash",
            fallback_model="gemini-2.5-flash-lite", budget=BudgetConfig(),
        ),
    )


def test_cli_run_start_show_list_clean(monkeypatch, tmp_path):
    db = DuckDbBackend()
    generate_source(CONFIG, db, force=True)
    load_scenario(ScenarioSpec(seed=42, anomalies=()), db, db, db.truth)
    store = MemoryRunStore()
    _patch_cli(monkeypatch, db, store, lambda: FakeLLMClient([]))

    out_file = tmp_path / "run.json"
    end = (CONFIG.start_date + timedelta(2)).isoformat()
    res = RUNNER.invoke(
        app,
        [
            "--json", "run", "start",
            "--start", CONFIG.start_date.isoformat(),
            "--end", end,
            "--out", str(out_file),
        ],
    )
    assert res.exit_code == 0, res.output
    data = json.loads(res.stdout)
    assert data["status"] == "clean"
    assert out_file.exists()

    run_id = data["run_id"]
    show = RUNNER.invoke(app, ["--json", "run", "show", run_id])
    assert show.exit_code == 0
    assert json.loads(show.stdout)["run_id"] == run_id

    listed = RUNNER.invoke(app, ["--json", "run", "list"])
    assert listed.exit_code == 0
    assert len(json.loads(listed.stdout)["runs"]) == 1


def test_cli_run_resume_terminal_exits_1(monkeypatch):
    db = DuckDbBackend()
    generate_source(CONFIG, db, force=True)
    load_scenario(ScenarioSpec(seed=42, anomalies=()), db, db, db.truth)
    store = MemoryRunStore()
    _patch_cli(monkeypatch, db, store, lambda: FakeLLMClient([]))

    end = (CONFIG.start_date + timedelta(2)).isoformat()
    started = RUNNER.invoke(
        app, ["--json", "run", "start", "--start", CONFIG.start_date.isoformat(), "--end", end]
    )
    run_id = json.loads(started.stdout)["run_id"]
    resumed = RUNNER.invoke(app, ["run", "resume", run_id])
    assert resumed.exit_code == 1


def test_cli_gate_agents_reports_failures_and_exits_3(monkeypatch, tmp_path):
    db = DuckDbBackend()
    store = MemoryRunStore()
    # Script wrong diagnosis for every anomaly so gate fails honestly with exit code 3
    wrong_root = json.dumps({
        "primary_cause": "unknown",
        "hypotheses": [{
            "category": "unknown", "confidence": 0.2,
            "summary": "Unable to diagnose anomaly confidently.",
            "evidence_queries": [
                {"dialect": "bigquery", "sql": "SELECT COUNT(*) FROM recon_wh.stg_pos_transactions"}
            ],
        }],
        "investigative_queries": [],
        "reasoning": "Uncertain.",
    })
    noop_fix = json.dumps({
        "summary": "No-op fix.",
        "actions": [{
            "kind": "staging_ctas", "target_table": "recon_wh.stg_pos_transactions",
            "sql": (
                "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
                "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
                "liters, price_per_liter, amount, batch_id, business_date, load_date, scenario_id "
                "FROM recon_wh.stg_pos_transactions"
            ),
            "dialect": "duckdb", "description": "No-op.",
            "estimated_affected_rows": 1, "dry_run_scanned_bytes": 0,
        }],
    })

    def _failing_llm():
        return FakeLLMClient([
            LLMResponse(text=wrong_root, model="gemini-2.5-flash", input_tokens=20,
                        output_tokens=10),
            LLMResponse(text=noop_fix, model="gemini-2.5-flash", input_tokens=20,
                        output_tokens=10),
        ] * 3)

    _patch_cli(monkeypatch, db, store, _failing_llm)
    from reconagent.gate.agent_runner import run_agent_gate as real_gate

    monkeypatch.setattr(
        "reconagent.cli.run.run_agent_gate",
        lambda **kw: real_gate(**kw, days=2, min_txn_per_day=10, max_txn_per_day=15),
    )

    out_file = tmp_path / "gate.json"
    res = RUNNER.invoke(app, ["--json", "gate-agents", "--seeds", "42", "--out", str(out_file)])
    assert res.exit_code == 3
    report = json.loads(out_file.read_text(encoding="utf-8"))
    assert report["passed"] is False
    assert report["anomaly_total"] == 6
    assert report["clean_total"] == 1
    assert report["false_alarm_count"] == 0


def test_cli_start_prepares_approval_and_reject_records_the_reason(monkeypatch):
    scenario = build_scenario("duplicate")
    llm = _scripted_llm("duplicate", scenario.truth)
    _patch_cli(monkeypatch, scenario.db, scenario.store, lambda: llm)

    started = RUNNER.invoke(
        app,
        ["--json", "run", "start", "--start", REQUEST.start_date.isoformat(),
         "--end", REQUEST.end_date.isoformat()],
    )
    assert started.exit_code == 0, started.output
    data = json.loads(started.stdout)
    assert data["staging_fingerprint"]["row_count"] > 0

    rejected = RUNNER.invoke(app, ["run", "reject", data["run_id"], "--reason", "wrong source"])
    assert rejected.exit_code == 0, rejected.output
    assert "approval: reject (source=cli, reason=wrong source)" in rejected.stdout

    again = RUNNER.invoke(app, ["run", "reject", data["run_id"]])
    assert again.exit_code == 1


def test_cli_approve_executes_and_leaves_no_difference(monkeypatch):
    scenario = build_scenario("duplicate")
    llm = _scripted_llm("duplicate", scenario.truth)
    _patch_cli(monkeypatch, scenario.db, scenario.store, lambda: llm)
    monkeypatch.setattr(
        context, "executor_dependencies", lambda _cfg: executor_deps(scenario)
    )
    started = RUNNER.invoke(
        app,
        ["--json", "run", "start", "--start", REQUEST.start_date.isoformat(),
         "--end", REQUEST.end_date.isoformat()],
    )
    run_id = json.loads(started.stdout)["run_id"]

    approved = RUNNER.invoke(app, ["run", "approve", run_id])
    assert approved.exit_code == 0, approved.output
    assert "execution: resolved" in approved.stdout

    again = RUNNER.invoke(app, ["run", "approve", run_id])
    assert again.exit_code == 1


def test_cli_export_reset_and_unlock(monkeypatch, tmp_path):
    scenario = build_scenario("duplicate")
    llm = _scripted_llm("duplicate", scenario.truth)
    _patch_cli(monkeypatch, scenario.db, scenario.store, lambda: llm)
    monkeypatch.setattr(context, "executor_dependencies", lambda _cfg: executor_deps(scenario))
    lock = MemoryDemoLock()
    monkeypatch.setattr(context, "demo_lock", lambda _cfg: lock)
    monkeypatch.setattr(
        context,
        "demo_dependencies",
        lambda _cfg: DemoDependencies(
            agents=agent_deps(scenario, llm), warehouse_writer=scenario.db,
            truth=scenario.db.truth, lock=lock,
        ),
    )
    started = RUNNER.invoke(
        app,
        ["--json", "run", "start", "--start", REQUEST.start_date.isoformat(),
         "--end", REQUEST.end_date.isoformat()],
    )
    run_id = json.loads(started.stdout)["run_id"]
    target = tmp_path / "replay.json"
    early = RUNNER.invoke(app, ["run", "export", run_id, "--out", str(target)])
    assert early.exit_code == 1 and not target.exists()

    assert RUNNER.invoke(app, ["run", "approve", run_id]).exit_code == 0
    exported = RUNNER.invoke(app, ["run", "export", run_id, "--out", str(target)])
    assert exported.exit_code == 0, exported.output
    assert json.loads(target.read_text(encoding="utf-8"))["run"]["run_id"] == run_id

    lock.acquire("run", datetime.now(UTC), 300)
    busy = RUNNER.invoke(app, ["demo", "reset"])
    assert busy.exit_code == 1 and "operation: run" in busy.output
    assert RUNNER.invoke(app, ["demo", "unlock"]).exit_code == 0
    assert RUNNER.invoke(app, ["demo", "reset"]).exit_code == 0


def test_cli_report_opens_a_ticket_once(monkeypatch):
    scenario = build_scenario("duplicate")
    llm = _scripted_llm("duplicate", scenario.truth)
    _patch_cli(monkeypatch, scenario.db, scenario.store, lambda: llm)
    monkeypatch.setattr(context, "executor_dependencies", lambda _cfg: executor_deps(scenario))
    github = FakeGitHub()
    configured = Settings(
        _env_file=None, pg_writer_dsn="postgresql://w:pw@h/db",
        github_token="t-value", github_repo=github.repo,
    )
    monkeypatch.setattr(context, "settings", lambda: configured)
    issues = GitHubIssues(repo=github.repo, token="t-value", transport=github.transport())
    monkeypatch.setattr(context, "github_issues", lambda _cfg: issues)
    monkeypatch.setattr(context, "tracer", lambda _cfg: scenario.tracer)

    started = RUNNER.invoke(
        app,
        ["--json", "run", "start", "--start", REQUEST.start_date.isoformat(),
         "--end", REQUEST.end_date.isoformat()],
    )
    run_id = json.loads(started.stdout)["run_id"]
    approved = RUNNER.invoke(app, ["run", "approve", run_id, "--no-report"])
    assert approved.exit_code == 0, approved.output
    assert "report: skipped" in approved.stdout and github.issues == []

    github.fail_with = 500
    assert RUNNER.invoke(app, ["run", "report", run_id]).exit_code == 1
    github.fail_with = None
    created = RUNNER.invoke(app, ["run", "report", run_id])
    assert created.exit_code == 0, created.output
    assert github.issues[0]["html_url"] in created.stdout
    assert RUNNER.invoke(app, ["run", "report", run_id]).exit_code == 0
    assert len(github.issues) == 1


def test_cli_mutating_commands_respect_demo_lock(monkeypatch):
    scenario = build_scenario("duplicate")
    llm = _scripted_llm("duplicate", scenario.truth)
    _patch_cli(monkeypatch, scenario.db, scenario.store, lambda: llm)
    monkeypatch.setattr(context, "executor_dependencies", lambda _cfg: executor_deps(scenario))
    lock = MemoryDemoLock()
    monkeypatch.setattr(context, "demo_lock", lambda _cfg: lock)

    held = lock.acquire("run", datetime.now(UTC), 300)
    try:
        for cmd in (
            ["run", "start", "--start", REQUEST.start_date.isoformat(),
             "--end", REQUEST.end_date.isoformat()],
            ["anomaly", "inject", "duplicate"],
            ["data", "load"],
            ["data", "reset"],
        ):
            res = RUNNER.invoke(app, cmd)
            assert res.exit_code == 1, (cmd, res.output)
            assert "operation: run" in res.output, (cmd, res.output)
    finally:
        lock.release(held.holder)

    started = RUNNER.invoke(
        app,
        ["--json", "run", "start", "--start", REQUEST.start_date.isoformat(),
         "--end", REQUEST.end_date.isoformat()],
    )
    assert started.exit_code == 0, started.output
    assert lock.status(datetime.now(UTC)) is None
    run_id = json.loads(started.stdout)["run_id"]

    held = lock.acquire("reset", datetime.now(UTC), 300)
    try:
        blocked = RUNNER.invoke(app, ["run", "approve", run_id])
        assert blocked.exit_code == 1 and "operation: reset" in blocked.output
    finally:
        lock.release(held.holder)

    approved = RUNNER.invoke(app, ["run", "approve", run_id])
    assert approved.exit_code == 0, approved.output
    assert lock.status(datetime.now(UTC)) is None
