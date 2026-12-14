"""CLI integration tests for `recon run` and `recon gate-agents` (T042)."""

import json
from datetime import timedelta

from fake_llm import FakeLLMClient, RecordingTracer
from typer.testing import CliRunner

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.ports import LLMResponse
from reconagent.adapters.run_store import MemoryRunStore
from reconagent.agents.service import AgentDependencies
from reconagent.cli import context
from reconagent.cli.main import app
from reconagent.config import Settings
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
