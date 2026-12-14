"""Integration tests for Verifier feedback loop and 2x manual escalation (T025)."""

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

CONFIG = GenerationConfig(seed=42, days=3, min_txn_per_day=25, max_txn_per_day=35)
REQ = ProfileRequest(start_date=CONFIG.start_date, end_date=CONFIG.start_date + timedelta(2))

ROOT_JSON = json.dumps({
    "primary_cause": "rounding",
    "hypotheses": [{
        "category": "rounding",
        "confidence": 0.9,
        "summary": "Price per liter rounded before multiplying by volume.",
        "evidence_queries": [
            {
                "dialect": "bigquery",
                "sql": "SELECT COUNT(*) AS cnt FROM recon_wh.stg_pos_transactions",
            }
        ],
    }],
    "investigative_queries": [],
    "reasoning": "Rounding confirmed.",
})
BAD_FIX_JSON = json.dumps({
    "summary": "Broken no-op fix.",
    "actions": [{
        "kind": "staging_ctas",
        "target_table": "recon_wh.stg_pos_transactions",
        "sql": (
            "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
            "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
            "liters, price_per_liter, amount, batch_id, business_date, load_date, scenario_id "
            "FROM recon_wh.stg_pos_transactions"
        ),
        "dialect": "duckdb",
        "description": "No-op copy.",
        "estimated_affected_rows": 10,
        "dry_run_scanned_bytes": 0,
    }],
})
GOOD_FIX_JSON = json.dumps({
    "summary": "Recompute exact amount in staging.",
    "actions": [{
        "kind": "staging_ctas",
        "target_table": "recon_wh.stg_pos_transactions",
        "sql": (
            "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
            "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
            "liters, price_per_liter, ROUND(price_per_liter * liters, 2) AS amount, "
            "batch_id, business_date, load_date, scenario_id "
            "FROM recon_wh.stg_pos_transactions"
        ),
        "dialect": "duckdb",
        "description": "Fix rounding.",
        "estimated_affected_rows": 100,
        "dry_run_scanned_bytes": 0,
    }],
})


def _setup() -> DuckDbBackend:
    db = DuckDbBackend()
    generate_source(CONFIG, db, force=True)
    spec = ScenarioSpec(seed=42, anomalies=(AnomalySpec(anomaly_type="rounding", anomaly_seed=42),))
    load_scenario(spec, db, db, db.truth)
    return db


def _resp(text: str) -> LLMResponse:
    return LLMResponse(text=text, model="gemini-2.5-flash", input_tokens=100, output_tokens=50)


def test_verifier_feedback_recovers_on_retry_one():
    db = _setup()
    llm = FakeLLMClient([
        _resp(ROOT_JSON), _resp(BAD_FIX_JSON),
        _resp(ROOT_JSON), _resp(GOOD_FIX_JSON),
    ])
    deps = AgentDependencies(
        source=db, warehouse=db, llm=llm, store=MemoryRunStore(), tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    run = start_run(deps, REQ)
    assert run.status == "awaiting_approval"
    assert run.verifier_retries == 1
    assert run.verdict is not None and run.verdict.status == "approved"
    # Second root_cause prompt must receive Verifier rejection feedback
    assert "VERIFIER FEEDBACK" in llm.calls[2].user_prompt


def test_verifier_escalates_to_manual_investigation_after_two_retries():
    db = _setup()
    # 3 attempts total (initial + 2 retries), all with broken fix
    llm = FakeLLMClient([
        _resp(ROOT_JSON), _resp(BAD_FIX_JSON),
        _resp(ROOT_JSON), _resp(BAD_FIX_JSON),
        _resp(ROOT_JSON), _resp(BAD_FIX_JSON),
    ])
    deps = AgentDependencies(
        source=db, warehouse=db, llm=llm, store=MemoryRunStore(), tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    run = start_run(deps, REQ)
    assert run.status == "needs_manual_investigation"
    assert run.verifier_retries == 2
    assert run.verdict is not None and run.verdict.status == "rejected"
    assert run.verdict.reasons
    assert len(llm.calls) == 6
