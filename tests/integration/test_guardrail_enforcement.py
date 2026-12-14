"""Integration test: rejected SQL/guardrail violations are recorded and mutate 0 rows (T030)."""

import json
from datetime import timedelta

from fake_llm import FakeLLMClient, RecordingTracer

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.ports import LLMResponse
from reconagent.adapters.run_store import MemoryRunStore
from reconagent.agents.service import AgentDependencies, start_run
from reconagent.domain.agents import BudgetConfig
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.scenario import AnomalySpec, GenerationConfig, ScenarioSpec
from reconagent.pipeline.service import generate_source, load_scenario

CONFIG = GenerationConfig(seed=42, days=3, min_txn_per_day=20, max_txn_per_day=30)
REQ = ProfileRequest(start_date=CONFIG.start_date, end_date=CONFIG.start_date + timedelta(2))


def _setup(max_scan_bytes: int = 100_000_000, sim_bytes: int = 1024) -> DuckDbBackend:
    db = DuckDbBackend(max_scan_bytes=max_scan_bytes, simulated_scan_bytes=sim_bytes)
    generate_source(CONFIG, db, force=True)
    spec = ScenarioSpec(seed=42, anomalies=(AnomalySpec(anomaly_type="rounding", anomaly_seed=42),))
    load_scenario(spec, db, db, db.truth)
    return db


def test_write_query_in_root_cause_is_rejected_and_recorded():
    db = _setup()
    before = db.query("SELECT COUNT(*) AS n FROM pos.pos_transactions")
    bad_root = json.dumps({
        "primary_cause": "rounding",
        "hypotheses": [{
            "category": "rounding",
            "confidence": 0.9,
            "summary": "Attempted write query in evidence.",
            "evidence_queries": [
                {"dialect": "postgres", "sql": "DELETE FROM pos.pos_transactions"}
            ],
        }],
        "investigative_queries": [],
        "reasoning": "Bad query.",
    })
    deps = AgentDependencies(
        source=db, warehouse=db,
        llm=FakeLLMClient([
            LLMResponse(text=bad_root, model="gemini-2.5-flash", input_tokens=50, output_tokens=20)
        ]),
        store=MemoryRunStore(), tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    run = start_run(deps, REQ)
    assert run.status == "failed"
    assert run.error_message and "only SELECT" in run.error_message
    assert any(s.step_name == "root_cause" and s.status == "failed" for s in run.steps)
    assert db.query("SELECT COUNT(*) AS n FROM pos.pos_transactions") == before


def test_oversized_dry_run_in_fix_proposer_is_rejected():
    db = _setup(max_scan_bytes=100, sim_bytes=10_000)
    root_ok = json.dumps({
        "primary_cause": "rounding",
        "hypotheses": [{
            "category": "rounding",
            "confidence": 0.9,
            "summary": "Rounding discrepancy confirmed via read-only query.",
            "evidence_queries": [
                {"dialect": "bigquery", "sql": "SELECT COUNT(*) FROM recon_wh.stg_pos_transactions"}
            ],
        }],
        "investigative_queries": [],
        "reasoning": "Confirmed.",
    })
    fix_ok = json.dumps({
        "summary": "Recompute amount in staging.",
        "actions": [{
            "kind": "staging_ctas",
            "target_table": "recon_wh.stg_pos_transactions",
            "sql": (
                "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
                "SELECT transaction_id, ROUND(price_per_liter * liters, 2) AS amount "
                "FROM recon_wh.stg_pos_transactions"
            ),
            "dialect": "duckdb",
            "description": "Fix rounding.",
            "estimated_affected_rows": 50,
            "dry_run_scanned_bytes": 0,
        }],
    })
    deps = AgentDependencies(
        source=db, warehouse=db,
        llm=FakeLLMClient([
            LLMResponse(text=root_ok, model="gemini-2.5-flash", input_tokens=50, output_tokens=20),
            LLMResponse(text=fix_ok, model="gemini-2.5-flash", input_tokens=50, output_tokens=20),
        ]),
        store=MemoryRunStore(), tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    run = start_run(deps, REQ)
    assert run.status == "failed"
    assert run.error_message and "limit is 100" in run.error_message
