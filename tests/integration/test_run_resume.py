"""Integration test: interrupted run resumes from next incomplete step without repeating (T035)."""

import json
from datetime import timedelta

from fake_llm import FakeLLMClient, RecordingTracer

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.ports import LLMResponse
from reconagent.adapters.run_store import MemoryRunStore
from reconagent.agents.service import AgentDependencies, resume_run, start_run
from reconagent.domain.agents import BudgetConfig
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.scenario import AnomalySpec, GenerationConfig, ScenarioSpec
from reconagent.errors import LLMError
from reconagent.pipeline.service import generate_source, load_scenario

CONFIG = GenerationConfig(seed=42, days=3, min_txn_per_day=20, max_txn_per_day=30)
REQ = ProfileRequest(start_date=CONFIG.start_date, end_date=CONFIG.start_date + timedelta(2))

ROOT_JSON = json.dumps({
    "primary_cause": "rounding",
    "hypotheses": [{
        "category": "rounding",
        "confidence": 0.92,
        "summary": "Rounding discrepancy confirmed via read-only evidence.",
        "evidence_queries": [
            {"dialect": "bigquery", "sql": "SELECT COUNT(*) FROM recon_wh.stg_pos_transactions"}
        ],
    }],
    "investigative_queries": [],
    "reasoning": "Confirmed.",
})
FIX_JSON = json.dumps({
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


def test_resume_skips_completed_profiler_diff_and_root_cause():
    db = DuckDbBackend()
    generate_source(CONFIG, db, force=True)
    spec = ScenarioSpec(seed=42, anomalies=(AnomalySpec(anomaly_type="rounding", anomaly_seed=42),))
    load_scenario(spec, db, db, db.truth)
    store = MemoryRunStore()

    # First run: root_cause succeeds, fix_proposer fails with LLMError -> status='failed'
    llm_part1 = FakeLLMClient([
        LLMResponse(text=ROOT_JSON, model="gemini-2.5-flash", input_tokens=100, output_tokens=50),
        LLMError("simulated outage during fix_proposer"),
    ])
    deps1 = AgentDependencies(
        source=db, warehouse=db, llm=llm_part1, store=store, tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    failed_run = start_run(deps1, REQ)
    assert failed_run.status == "failed"
    assert failed_run.finding is not None
    assert failed_run.fix_proposal is None

    # Resume: should NOT call root_cause again; starts directly at fix_proposer -> verifier!
    llm_part2 = FakeLLMClient([
        LLMResponse(text=FIX_JSON, model="gemini-2.5-flash", input_tokens=120, output_tokens=60),
    ])
    deps2 = AgentDependencies(
        source=db, warehouse=db, llm=llm_part2, store=store, tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    resumed = resume_run(deps2, failed_run.run_id)
    assert resumed.status == "awaiting_approval"
    assert len(llm_part2.calls) == 1
    assert llm_part2.calls[0].schema_name == "_FixProposalDraft"
    assert resumed.verdict is not None and resumed.verdict.simulated_remaining_discrepancies == 0
