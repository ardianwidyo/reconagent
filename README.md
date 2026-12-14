# ReconAgent

Dashboard numbers often disagree with the source system, and tracing why takes hours:
duplicates, timezones, late data, broken master data. ReconAgent reconciles point-of-sale
transactions (Postgres) with a BigQuery warehouse, finds the differences, and (in later phases)
has agents diagnose them and propose fixes that a human must approve.

All data is synthetic: **Nusa Fuel** is a fictional 20-outlet fuel retailer generated from a
fixed seed.

## Status

Phase 1 (data foundation) and Phase 2 (multi-agent orchestration & guardrails) are implemented:
synthetic data, ETL with six injectable anomalies, a read-only Profiler and Diff, a LangGraph
agent pipeline (Root Cause → Fix Proposer → deterministic Verifier with max 2x retry loop,
read-only SQL guard, dry-run byte cap, retry/backoff + fallback model, per-run budget guard,
run state persistence/resume, and Langfuse tracing), and gate commands. Offline tests run against
an in-memory DuckDB stand-in with a deterministic LLM fake. **Live benchmark numbers against real
Neon, BigQuery, and Gemini API are not published yet.** The Streamlit approval UI, Executor write
path, and GitHub Issues Reporter are planned for Phase 3.

## How it works

```
Postgres (pos)  ->  ETL (+ anomaly)  ->  BigQuery (stg, fact_sales_daily)
       \______________ Profiler -> Diff ______________/
                        discrepancies + hints + evidence SQL
```

| Anomaly | Hint the Diff raises |
| --- | --- |
| `duplicate` | `duplicate_ids` |
| `timezone_shift` | `hour_concentration` |
| `late_arrival` | `date_shift_pair` |
| `failed_batch` | `missing_batch` |
| `outlet_mapping` | `offsetting_outlets` |
| `rounding` | `small_widespread` |

The Diff reports facts and hints only; it never names a root cause. Ground-truth labels live in a
Postgres schema that the Profiler/Diff role cannot read.

## Setup

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest                 # no credentials or network needed
cp .env.example .env          # then fill it in
```

**Neon** (free): create a database. Put the owner DSN in `RECON_PG_ADMIN_DSN`, and choose long
passwords in `RECON_PG_WRITER_DSN` (user `recon_writer`) and `RECON_PG_READER_DSN`
(user `recon_reader`).

**BigQuery sandbox** (no billing): create the dataset `recon_wh` in the console, then two service
accounts. Give both *BigQuery Job User* on the project; on the dataset give the loader *BigQuery
Data Editor* and the reader *BigQuery Data Viewer*. Keep the key files outside the repository.

## Run

```bash
uv run recon db init
uv run recon data generate --seed 42
uv run recon data load
uv run recon diff --start 2026-11-01 --end 2026-11-30        # clean data: no differences

uv run recon anomaly inject late_arrival
uv run recon diff --start 2026-11-01 --end 2026-11-30 --out out/diff.json
uv run recon scenario show                                   # reveals the ground truth

uv run recon gate --seeds 42,43,44,45,46 --out bench/gate-results.json

# Phase 2: autonomous reconciliation run (read-only, stops at awaiting_approval)
uv run recon run start --start 2026-11-01 --end 2026-11-30 --out out/run.json
uv run recon run list
uv run recon run show <run_id>
uv run recon run resume <run_id>
uv run recon gate-agents --seeds 42,43,44,45,46 --out bench/phase2-gate-results.json
```

Add `--json` before the command for machine-readable output. Exit codes: `0` ok, `1` operation
failed, `2` configuration or argument error, `3` gate not passed.

Every BigQuery query is dry-run first and rejected above `RECON_BQ_MAX_SCAN_BYTES`.
BigQuery sandbox tables expire after 60 days; regenerate and reload if they are gone.

## Development

This project is built with [GitHub Spec Kit](https://github.com/github/spec-kit). Specs, plans and
tasks are in [`specs/`](specs/), and project rules in
[`.specify/memory/constitution.md`](.specify/memory/constitution.md).

Tests that need real services: `uv run pytest -m live --no-cov`.

## Credits

Libraries: [Typer](https://typer.tiangolo.com/), [Pydantic](https://docs.pydantic.dev/) and
pydantic-settings, [psycopg 3](https://www.psycopg.org/),
[google-cloud-bigquery](https://github.com/googleapis/python-bigquery),
[sqlglot](https://github.com/tobymao/sqlglot), [LangGraph](https://github.com/langchain-ai/langgraph),
[google-genai](https://github.com/googleapis/python-genai), [Langfuse](https://langfuse.com/),
[DuckDB](https://duckdb.org/), [jsonschema](https://python-jsonschema.readthedocs.io/),
pytest, pytest-cov, [Ruff](https://docs.astral.sh/ruff/), uv.

Services & Models: Neon Postgres, Google BigQuery sandbox, Google Gemini API free tier
(`gemini-3.5-flash` / `gemini-3.5-flash-lite`), Langfuse Cloud (Hobby).

AI assistance: parts of this repository were written with AI coding agents (Claude Code).
