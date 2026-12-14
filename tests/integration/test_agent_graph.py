"""End-to-end LangGraph integration tests for US1 across clean, 6 anomalies, and combo (T017)."""

import json
from datetime import timedelta

import pytest
from fake_llm import FakeLLMClient, RecordingTracer

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.ports import LLMResponse
from reconagent.adapters.run_store import MemoryRunStore
from reconagent.agents.service import AgentDependencies, start_run
from reconagent.domain.agents import BudgetConfig
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.scenario import AnomalySpec, GenerationConfig, ScenarioSpec
from reconagent.pipeline.service import generate_source, load_scenario

CONFIG = GenerationConfig(seed=42, days=4, min_txn_per_day=30, max_txn_per_day=45)
REQ = ProfileRequest(start_date=CONFIG.start_date, end_date=CONFIG.start_date + timedelta(3))


def _setup(anomalies: tuple[str, ...] = ()) -> tuple[DuckDbBackend, object]:
    db = DuckDbBackend()
    generate_source(CONFIG, db, force=True)
    specs = tuple(AnomalySpec(anomaly_type=a, anomaly_seed=42) for a in anomalies)
    loaded = load_scenario(ScenarioSpec(seed=42, anomalies=specs), db, db, db.truth)
    return db, db.truth.get(loaded.scenario_id)


def _fix_sql_for(cause: str, record: object) -> tuple[str, str]:
    if cause == "duplicate":
        return (
            "staging_ctas",
            "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
            "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
            "liters, price_per_liter, amount, batch_id, business_date, load_date, scenario_id "
            "FROM (SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
            "liters, price_per_liter, amount, batch_id, business_date, load_date, scenario_id, "
            "ROW_NUMBER() OVER (PARTITION BY transaction_id ORDER BY load_date, batch_id) AS rn "
            "FROM recon_wh.stg_pos_transactions) WHERE rn = 1",
        )
    if cause in ("timezone_shift", "late_arrival"):
        return (
            "staging_ctas",
            "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
            "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
            "liters, price_per_liter, amount, batch_id, "
            "CAST(txn_ts + INTERVAL 7 HOUR AS DATE) AS business_date, load_date, scenario_id "
            "FROM recon_wh.stg_pos_transactions",
        )
    if cause == "rounding":
        return (
            "staging_ctas",
            "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
            "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
            "liters, price_per_liter, ROUND(price_per_liter * liters, 2) AS amount, "
            "batch_id, business_date, load_date, scenario_id "
            "FROM recon_wh.stg_pos_transactions",
        )
    if cause == "outlet_mapping":
        details = record.labels[0].details
        legacy = details["legacy_code"]
        origin = details["from_outlet"]
        return (
            "staging_ctas",
            "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
            "SELECT transaction_id, "
            f"CASE WHEN pos_outlet_code = '{legacy}' THEN '{origin}' ELSE outlet_code END "
            "AS outlet_code, pos_outlet_code, product_code, txn_ts, liters, price_per_liter, "
            "amount, batch_id, business_date, load_date, scenario_id "
            "FROM recon_wh.stg_pos_transactions",
        )
    if cause == "failed_batch":
        outlet = record.labels[0].affected_outlets[0]
        day = record.labels[0].affected_dates[0]
        return (
            "backfill_batch",
            "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
            "liters, price_per_liter, amount, "
            "CAST(txn_ts + INTERVAL 7 HOUR AS DATE) AS business_date "
            f"FROM pos.pos_transactions WHERE outlet_code = '{outlet}' "
            f"AND CAST(txn_ts + INTERVAL 7 HOUR AS DATE) = DATE '{day.isoformat()}'",
        )
    raise ValueError(cause)


def _scripted_llm(cause: str, record: object) -> FakeLLMClient:
    kind, fix_sql = _fix_sql_for(cause, record)
    ev_sql = (
        "SELECT COUNT(*) AS cnt FROM pos.pos_transactions"
        if cause == "failed_batch"
        else "SELECT COUNT(*) AS cnt FROM recon_wh.stg_pos_transactions"
    )
    ev_dialect = "postgres" if cause == "failed_batch" else "bigquery"
    root_payload = json.dumps({
        "primary_cause": cause,
        "hypotheses": [{
            "category": cause,
            "confidence": 0.94,
            "summary": f"Confirmed {cause} discrepancy from deterministic evidence.",
            "affected_outlets": [],
            "affected_dates": [],
            "evidence_queries": [{"dialect": ev_dialect, "sql": ev_sql}],
        }],
        "investigative_queries": [{"dialect": ev_dialect, "sql": ev_sql}],
        "reasoning": f"Hints and evidence confirm {cause}.",
    })
    fix_payload = json.dumps({
        "summary": f"Remediate {cause} in staging.",
        "actions": [{
            "kind": kind,
            "target_table": "recon_wh.stg_pos_transactions",
            "sql": fix_sql,
            "dialect": "duckdb",
            "description": f"Fix {cause} safely.",
            "estimated_affected_rows": 25,
            "dry_run_scanned_bytes": 0,
        }],
    })
    return FakeLLMClient([
        LLMResponse(text=root_payload, model="gemini-2.5-flash", input_tokens=200,
                    output_tokens=80),
        LLMResponse(text=fix_payload, model="gemini-2.5-flash", input_tokens=250,
                    output_tokens=100),
    ])


def test_clean_data_short_circuits_with_zero_llm_calls():
    db, _ = _setup(())
    llm = FakeLLMClient([])
    tracer = RecordingTracer()
    deps = AgentDependencies(
        source=db, warehouse=db, llm=llm, store=MemoryRunStore(), tracer=tracer,
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    run = start_run(deps, REQ)
    assert run.status == "clean"
    assert run.budget_usage.llm_calls == 0
    assert llm.calls == []
    assert run.diff_result is not None and run.diff_result.totals.discrepancy_count == 0


@pytest.mark.parametrize(
    "cause",
    ["duplicate", "timezone_shift", "late_arrival", "failed_batch", "outlet_mapping", "rounding"],
)
def test_all_six_anomalies_reach_awaiting_approval_without_mutating_data(cause: str):
    db, record = _setup((cause,))
    before_src = db.query("SELECT COUNT(*) AS n, SUM(amount) AS s FROM pos.pos_transactions")
    before_wh = db.query(
        "SELECT COUNT(*) AS n, SUM(amount) AS s FROM recon_wh.stg_pos_transactions"
    )

    deps = AgentDependencies(
        source=db, warehouse=db, llm=_scripted_llm(cause, record), store=MemoryRunStore(),
        tracer=RecordingTracer(), primary_model="gemini-2.5-flash",
        fallback_model="gemini-2.5-flash-lite", budget=BudgetConfig(),
    )
    run = start_run(deps, REQ)

    assert run.status == "awaiting_approval"
    assert run.finding is not None and run.finding.primary_cause == cause
    assert run.fix_proposal is not None and run.fix_proposal.dry_run_passed is True
    assert run.verdict is not None and run.verdict.status == "approved"
    assert run.verdict.simulated_remaining_discrepancies == 0

    after_src = db.query("SELECT COUNT(*) AS n, SUM(amount) AS s FROM pos.pos_transactions")
    after_wh = db.query("SELECT COUNT(*) AS n, SUM(amount) AS s FROM recon_wh.stg_pos_transactions")
    assert after_src == before_src
    assert after_wh == before_wh


def test_two_anomaly_combo_verified_to_zero_delta():
    db, _ = _setup(("duplicate", "rounding"))
    combo_sql = (
        "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
        "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
        "liters, price_per_liter, ROUND(price_per_liter * liters, 2) AS amount, "
        "batch_id, business_date, load_date, scenario_id "
        "FROM (SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
        "liters, price_per_liter, amount, batch_id, business_date, load_date, scenario_id, "
        "ROW_NUMBER() OVER (PARTITION BY transaction_id ORDER BY load_date, batch_id) AS rn "
        "FROM recon_wh.stg_pos_transactions) WHERE rn = 1"
    )
    ev_sql = "SELECT COUNT(*) AS cnt FROM recon_wh.stg_pos_transactions"
    root_payload = json.dumps({
        "primary_cause": "duplicate",
        "hypotheses": [
            {
                "category": "duplicate", "confidence": 0.95,
                "summary": "Duplicate transaction_id rows in staging.",
                "evidence_queries": [{"dialect": "bigquery", "sql": ev_sql}],
            },
            {
                "category": "rounding", "confidence": 0.90,
                "summary": "Widespread small rounding delta in staging.",
                "evidence_queries": [{"dialect": "bigquery", "sql": ev_sql}],
            },
        ],
        "investigative_queries": [{"dialect": "bigquery", "sql": ev_sql}],
        "reasoning": "Both duplicate and rounding anomalies detected.",
    })
    fix_payload = json.dumps({
        "summary": "Deduplicate and recompute exact amount in staging.",
        "actions": [{
            "kind": "staging_ctas", "target_table": "recon_wh.stg_pos_transactions",
            "sql": combo_sql, "dialect": "duckdb",
            "description": "Dedup and fix rounding.", "estimated_affected_rows": 50,
            "dry_run_scanned_bytes": 0,
        }],
    })
    deps = AgentDependencies(
        source=db, warehouse=db,
        llm=FakeLLMClient([
            LLMResponse(text=root_payload, model="gemini-2.5-flash", input_tokens=200,
                        output_tokens=80),
            LLMResponse(text=fix_payload, model="gemini-2.5-flash", input_tokens=250,
                        output_tokens=100),
        ]),
        store=MemoryRunStore(), tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    run = start_run(deps, REQ)
    assert run.status == "awaiting_approval"
    assert run.verdict is not None and run.verdict.simulated_remaining_discrepancies == 0


def test_caller_supplied_run_id_and_origin_are_stored():
    db, _ = _setup(())
    store = MemoryRunStore()
    deps = AgentDependencies(
        source=db, warehouse=db, llm=FakeLLMClient([]), store=store, tracer=RecordingTracer(),
        primary_model="gemini-2.5-flash", fallback_model="gemini-2.5-flash-lite",
        budget=BudgetConfig(),
    )
    run = start_run(deps, REQ, run_id="run_abcdef012345", origin="demo")
    assert (run.run_id, run.origin) == ("run_abcdef012345", "demo")
    assert store.get_run("run_abcdef012345")[0].origin == "demo"
