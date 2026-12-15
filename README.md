# ReconAgent

Dashboard numbers often disagree with the source system, and tracing why takes hours:
duplicates, timezones, late data, broken master data. ReconAgent reconciles point-of-sale
transactions (Postgres) with a BigQuery warehouse, finds the differences, and (in later phases)
has agents diagnose them and propose fixes that a human must approve.

All data is synthetic: **Nusa Fuel** is a fictional 20-outlet fuel retailer generated from a
fixed seed.

## Status

Phases 1 to 3 are implemented and pass offline tests against an in-memory DuckDB stand-in with a
deterministic LLM fake:

- **Data foundation**: synthetic data, ETL with six injectable anomalies, a read-only Profiler
  and Diff.
- **Agents and guardrails**: a LangGraph pipeline (Root Cause → Fix Proposer → deterministic
  Verifier, at most two retries), read-only SQL guard, dry-run byte cap, retry and fallback
  model, per-run budget, resumable runs, Langfuse tracing.
- **Approval, execution and demo**: a Streamlit page, a human approval gate, an Executor that
  writes only the staging table and reconciles again, a GitHub Issue reporter, demo lock and
  hourly quota, recorded-run replay, health checks and a repeatable benchmark.

**The live demo is not deployed yet, and benchmark numbers against real Neon, BigQuery and the
Gemini API are not published yet.**

## Live demo

The demo runs on a free Streamlit Community Cloud app, which sleeps after a period without
visitors; the first visit then shows a wake-up button and takes about a minute. The link will be listed here after deployment.

The flow on the page:

1. Inject one or two anomalies.
2. Run the reconciliation and watch the steps appear.
3. Read the differences (computed by code), the diagnosis, the evidence queries and the proposed
   SQL.
4. Approve or reject. Nothing is written before approval.
5. After approval the correction is applied to staging and the data is reconciled again; a GitHub
   issue records the outcome.

One operation runs at a time and six runs are allowed per hour, to stay inside the free model
quota. When it is used up, recorded runs can still be replayed.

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

**Phase 3 variables** (see `.env.example`): `RECON_GITHUB_TOKEN` (fine-grained, *Issues* only) and
`RECON_GITHUB_REPO` for tickets, `RECON_DEMO_RUNS_PER_HOUR`,
`RECON_DEMO_RUNS_PER_DAY`, `RECON_DEMO_LOADS_PER_HOUR`, `RECON_DEMO_LOCK_SECONDS`,
`RECON_LANGFUSE_PROJECT_ID` for shareable trace links, and `RECON_BQ_READER_CREDENTIALS_JSON` /
`RECON_BQ_WRITER_CREDENTIALS_JSON` where key files are not possible.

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

# Phase 3: approval, execution, reporting and the demo
uv run recon db init                                  # adds the Phase 3 columns and lock table
uv run recon run approve <run_id>                     # or: run reject <run_id> --reason "..."
uv run recon run report <run_id>                      # retry a failed GitHub issue
uv run recon run export <run_id> --out app/replay/demo.json
uv run recon demo reset                               # reload clean data
uv run recon health
uv run streamlit run app/streamlit_app.py
```

Add `--json` before the command for machine-readable output. Exit codes: `0` ok, `1` operation
failed, `2` configuration or argument error, `3` gate not passed.

Every BigQuery query is dry-run first and rejected above `RECON_BQ_MAX_SCAN_BYTES`.
BigQuery sandbox tables expire after 60 days; regenerate and reload if they are gone.

## Benchmark

`make bench` runs six anomalies and one clean scenario for each of five seeds, approves
automatically (benchmark runs only), executes, reconciles again and writes `bench/results.json`.
Failures are recorded, not hidden. `uv run recon bench report` renders the block below; a test
fails when it differs from the results file. Targets are goals, not results.

<!-- bench:start -->
Not run yet.
<!-- bench:end -->

Operating the deployed demo: [`docs/runbook.md`](docs/runbook.md).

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
[Streamlit](https://streamlit.io/), [HTTPX](https://www.python-httpx.org/),
[DuckDB](https://duckdb.org/), [jsonschema](https://python-jsonschema.readthedocs.io/),
pytest, pytest-cov, [Ruff](https://docs.astral.sh/ruff/), uv.

Services & Models: Neon Postgres, Google BigQuery sandbox, Google Gemini API free tier
(`gemini-3.5-flash` / `gemini-3.5-flash-lite`), Langfuse Cloud (Hobby), Streamlit Community Cloud,
GitHub REST API and GitHub Actions.

AI assistance: parts of this repository were written with AI coding agents (Claude Code).
