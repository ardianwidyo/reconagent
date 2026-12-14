"""Unit tests for deterministic Verifier simulation (T015)."""

from datetime import timedelta

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.agents.verifier import verify_proposal
from reconagent.domain.agents import (
    FixAction,
    FixProposal,
    RootCauseFinding,
    RootCauseHypothesis,
)
from reconagent.domain.findings import EvidenceQuery, ProfileRequest
from reconagent.domain.scenario import AnomalySpec, GenerationConfig, ScenarioSpec
from reconagent.pipeline.service import generate_source, load_scenario
from reconagent.profiler.profiler import profile as run_profile

CONFIG = GenerationConfig(seed=42, days=4, min_txn_per_day=30, max_txn_per_day=45)
REQ = ProfileRequest(start_date=CONFIG.start_date, end_date=CONFIG.start_date + timedelta(3))


def _setup(anomalies: tuple[str, ...] = ()) -> tuple[DuckDbBackend, object]:
    db = DuckDbBackend()
    generate_source(CONFIG, db, force=True)
    specs = tuple(AnomalySpec(anomaly_type=a, anomaly_seed=42) for a in anomalies)
    loaded = load_scenario(ScenarioSpec(seed=42, anomalies=specs), db, db, db.truth)
    return db, db.truth.get(loaded.scenario_id)


def _finding(cause: str, sql: str, dialect: str = "bigquery") -> RootCauseFinding:
    query = EvidenceQuery(dialect=dialect, sql=sql)
    return RootCauseFinding(
        primary_cause=cause,
        hypotheses=(
            RootCauseHypothesis(
                category=cause,
                confidence=0.95,
                summary=f"Confirmed {cause} anomaly with deterministic query evidence.",
                evidence_queries=(query,),
            ),
        ),
        investigative_queries=(query,),
        reasoning="Verified via read-only evidence query.",
    )


def test_verify_staging_ctas_rounding_zeroes_delta():
    db, _ = _setup(("rounding",))
    profile = run_profile(db, db, REQ)
    fix_sql = (
        "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
        "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
        "liters, price_per_liter, ROUND(price_per_liter * liters, 2) AS amount, "
        "batch_id, business_date, load_date, scenario_id "
        "FROM recon_wh.stg_pos_transactions"
    )
    finding = _finding(
        "rounding",
        "SELECT COUNT(*) AS cnt FROM recon_wh.stg_pos_transactions "
        "WHERE ABS(amount - ROUND(price_per_liter * liters, 2)) > 0",
    )
    proposal = FixProposal(
        summary="Recompute amount from unrounded price_per_liter * liters.",
        actions=(
            FixAction(
                kind="staging_ctas",
                target_table="recon_wh.stg_pos_transactions",
                sql=fix_sql,
                dialect="duckdb",
                description="Fix rounded amount in staging.",
                estimated_affected_rows=100,
                dry_run_scanned_bytes=1024,
            ),
        ),
        total_estimated_rows=100,
        total_dry_run_bytes=1024,
        dry_run_passed=True,
    )
    verdict = verify_proposal(db, db, profile, finding, proposal)
    assert verdict.status == "approved"
    assert verdict.evidence_verified is True
    assert verdict.dry_run_verified is True
    assert verdict.simulated_remaining_discrepancies == 0


def test_verify_backfill_batch_failed_batch_zeroes_delta():
    db, record = _setup(("failed_batch",))
    profile = run_profile(db, db, REQ)
    outlet = record.labels[0].affected_outlets[0]
    day = record.labels[0].affected_dates[0]
    extract_sql = (
        "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
        "liters, price_per_liter, amount, "
        "CAST(txn_ts + INTERVAL 7 HOUR AS DATE) AS business_date "
        f"FROM pos.pos_transactions WHERE outlet_code = '{outlet}' "
        f"AND CAST(txn_ts + INTERVAL 7 HOUR AS DATE) = DATE '{day.isoformat()}'"
    )
    finding = _finding(
        "failed_batch",
        f"SELECT COUNT(*) AS cnt FROM pos.pos_transactions WHERE outlet_code = '{outlet}' "
        f"AND CAST(txn_ts + INTERVAL 7 HOUR AS DATE) = DATE '{day.isoformat()}'",
        dialect="postgres",
    )
    proposal = FixProposal(
        summary="Backfill missing outlet-day batch from source.",
        actions=(
            FixAction(
                kind="backfill_batch",
                target_table="recon_wh.stg_pos_transactions",
                sql=extract_sql,
                dialect="duckdb",
                description="Extract missing batch from pos.pos_transactions.",
                estimated_affected_rows=50,
                dry_run_scanned_bytes=0,
            ),
        ),
        total_estimated_rows=50,
        total_dry_run_bytes=0,
        dry_run_passed=True,
    )
    verdict = verify_proposal(db, db, profile, finding, proposal)
    assert verdict.status == "approved"
    assert verdict.simulated_remaining_discrepancies == 0


def test_verify_rejects_broken_fix_with_residual_delta():
    db, _ = _setup(("rounding",))
    profile = run_profile(db, db, REQ)
    # No-op CTAS does NOT fix rounding!
    noop_sql = (
        "CREATE OR REPLACE TABLE recon_wh.stg_pos_transactions AS "
        "SELECT transaction_id, outlet_code, pos_outlet_code, product_code, txn_ts, "
        "liters, price_per_liter, amount, batch_id, business_date, load_date, scenario_id "
        "FROM recon_wh.stg_pos_transactions"
    )
    finding = _finding(
        "rounding",
        "SELECT COUNT(*) AS cnt FROM recon_wh.stg_pos_transactions",
    )
    proposal = FixProposal(
        summary="No-op fix that leaves discrepancy intact.",
        actions=(
            FixAction(
                kind="staging_ctas",
                target_table="recon_wh.stg_pos_transactions",
                sql=noop_sql,
                dialect="duckdb",
                description="No-op staging copy.",
                estimated_affected_rows=10,
                dry_run_scanned_bytes=1024,
            ),
        ),
        total_estimated_rows=10,
        total_dry_run_bytes=1024,
        dry_run_passed=True,
    )
    verdict = verify_proposal(db, db, profile, finding, proposal)
    assert verdict.status == "rejected"
    assert verdict.simulated_remaining_discrepancies > 0
    assert verdict.reasons
