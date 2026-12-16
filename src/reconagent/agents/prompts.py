"""Structured prompt builders for Root Cause Agent and Fix Proposer."""

import json

from reconagent.domain.agents import RootCauseFinding
from reconagent.domain.findings import DiffResult

ROOT_CAUSE_SYSTEM = (
    "You are ReconAgent Root Cause Analyst. Diagnose discrepancies between POS source "
    "(pos.pos_transactions, pos.outlet, pos.product) and warehouse staging "
    "(recon_wh.stg_pos_transactions, recon_wh.dim_outlet_map, recon_wh.fact_sales_daily). "
    "You MUST ONLY output valid JSON matching the requested schema. "
    "Use ONLY read-only SELECT evidence queries. Never invent numbers; cite deterministic facts. "
    "Valid categories: duplicate, timezone_shift, late_arrival, failed_batch, outlet_mapping, "
    "rounding, unknown. "
    "recon_wh.dim_outlet_map is maintained by ETL and can be wrong; the system of record for "
    "legacy codes is pos.outlet.legacy_code. When discrepancies offset between outlets, your "
    "evidence queries MUST include both "
    "`SELECT outlet_code, legacy_code FROM pos.outlet WHERE legacy_code IS NOT NULL` and "
    "`SELECT pos_outlet_code, outlet_code FROM recon_wh.dim_outlet_map "
    "WHERE pos_outlet_code <> outlet_code`."
)

FIX_PROPOSER_SYSTEM = (
    "You are ReconAgent Fix Proposer. Given a verified root cause diagnosis, propose safe "
    "staging-only remediation actions targeting ONLY `{dataset}.stg_pos_transactions`. "
    "Allowed action kinds:\n"
    "1) `staging_ctas`: `CREATE OR REPLACE TABLE {dataset}.stg_pos_transactions AS SELECT ...` "
    "(for duplicate, timezone_shift, late_arrival, outlet_mapping, rounding).\n"
    "2) `backfill_batch`: read-only `SELECT ... FROM pos.pos_transactions WHERE ...` extracting "
    "missing rows for `failed_batch`.\n"
    "Never use INSERT, DELETE, UPDATE, MERGE, DROP, or non-staging targets. "
    "A `staging_ctas` runs inside the warehouse: it may read ONLY `{dataset}.*` tables "
    "and MUST NOT "
    "mention `pos.*` source tables. Only `backfill_batch` reads `pos.pos_transactions`. "
    "Use only columns listed in table_schemas. "
    "For `outlet_mapping`, `pos.outlet.legacy_code` is the system of record and the ETL map "
    "may be the corrupted table: never join `{dataset}.dim_outlet_map` to derive the corrected "
    "outlet_code. Take the correct outlet_code of each legacy code from evidence_query_results "
    "and write it as literals in a CASE on pos_outlet_code, leaving all other rows unchanged. "
    "Return ONLY valid JSON matching the requested schema."
)


TABLE_SCHEMAS = {
    "pos.outlet": ["outlet_code", "legacy_code", "name", "region"],
    "pos.product": ["product_code", "name", "price_per_liter"],
    "pos.pos_transactions": [
        "transaction_id", "outlet_code", "pos_outlet_code", "product_code",
        "txn_ts", "liters", "price_per_liter", "amount",
    ],
    "{dataset}.dim_outlet_map": ["pos_outlet_code", "outlet_code"],
    "{dataset}.stg_pos_transactions": [
        "transaction_id", "outlet_code", "pos_outlet_code", "product_code", "txn_ts",
        "liters", "price_per_liter", "amount", "batch_id", "business_date", "load_date",
        "scenario_id",
    ],
    "{dataset}.fact_sales_daily": [
        "business_date", "outlet_code", "product_code", "txn_count", "liters", "amount",
    ],
}


def _schemas(dataset: str) -> dict[str, list[str]]:
    return {k.format(dataset=dataset): v for k, v in TABLE_SCHEMAS.items()}


def build_root_cause_prompt(
    diff: DiffResult,
    *,
    source_dialect: str,
    warehouse_dialect: str,
    dataset: str,
    verifier_feedback: tuple[str, ...] = (),
) -> str:
    summary = {
        "range": diff.range.model_dump(mode="json"),
        "totals": diff.totals.model_dump(mode="json"),
        "top_discrepancies": [d.model_dump(mode="json") for d in diff.discrepancies[:15]],
        "hints": [h.model_dump(mode="json") for h in diff.hints],
        "dialects": {"source": source_dialect, "warehouse": warehouse_dialect, "dataset": dataset},
        "table_schemas": _schemas(dataset),
    }
    body = json.dumps(summary, indent=2)
    prompt = f"Analyze these deterministic reconciliation findings:\n{body}"
    if verifier_feedback:
        reasons = "\n".join(f"- {reason}" for reason in verifier_feedback)
        prompt += (
            f"\n\n[VERIFIER FEEDBACK — PREVIOUS ATTEMPT REJECTED]:\n{reasons}\n"
            "Fix every issue above and provide stronger read-only evidence queries."
        )
    return prompt


def build_fix_proposer_prompt(
    diff: DiffResult,
    finding: RootCauseFinding,
    *,
    source_dialect: str,
    warehouse_dialect: str,
    dataset: str,
    verifier_feedback: tuple[str, ...] = (),
    evidence_samples: dict[str, list[dict[str, str]]] | None = None,
) -> str:
    payload = {
        "range": diff.range.model_dump(mode="json"),
        "finding": finding.model_dump(mode="json"),
        "evidence_query_results": evidence_samples or {},
        "hints": [h.model_dump(mode="json") for h in diff.hints],
        "dialects": {"source": source_dialect, "warehouse": warehouse_dialect, "dataset": dataset},
        "table_schemas": _schemas(dataset),
    }
    prompt = f"Propose staging-only remediation actions for:\n{json.dumps(payload, indent=2)}"
    if verifier_feedback:
        reasons = "\n".join(f"- {reason}" for reason in verifier_feedback)
        prompt += (
            f"\n\n[VERIFIER FEEDBACK — PREVIOUS FIX REJECTED]:\n{reasons}\n"
            "Adjust the remediation SQL so simulated post-fix discrepancy becomes exactly zero."
        )
    return prompt
