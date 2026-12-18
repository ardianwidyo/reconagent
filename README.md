# ReconAgent

Dashboard numbers often disagree with the source system, and tracing why takes hours:
duplicates, timezones, late data, broken master data. ReconAgent reconciles point-of-sale
transactions (Postgres) with a BigQuery warehouse, finds the differences deterministically,
has read-only LLM agents diagnose the cause and propose verified staging-only fixes, and applies
them only after human approval — followed by re-reconciliation and a GitHub Issue report.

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

**Live demo: <https://reconagent-khr3qjwnzdxx6z6jstwvd9.streamlit.app/>.** Results against real
Neon, BigQuery and the Gemini API are under [Benchmark](#benchmark).

## Live demo

The demo runs on a free Streamlit Community Cloud app, which sleeps after a period without
visitors; the first visit then shows a wake-up button and takes about a minute. Open it at <https://reconagent-khr3qjwnzdxx6z6jstwvd9.streamlit.app/>.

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

```mermaid
flowchart TD
    subgraph Data["Data Layer"]
        PG["Postgres (pos.*)"] --> ETL["ETL (+ injectable anomaly)"]
        ETL --> BQ["BigQuery (stg_pos_transactions, fact_sales_daily)"]
    end

    subgraph Graph["LangGraph Agent Pipeline (read-only)"]
        PD["Profiler + Diff (deterministic)"]
        RC["Root Cause Agent (LLM + sqlglot SELECT)"]
        FP["Fix Proposer Agent (LLM + CTAS/backfill + dry-run)"]
        VF["Verifier (deterministic read-only simulation)"]

        PD -- "0 discrepancies" --> CLEAN(["clean"])
        PD -- "discrepancies + hints" --> RC
        RC --> FP
        FP --> VF
        VF -- "rejected, retries < 2" --> RC
        VF -- "rejected, retries exhausted" --> MANUAL(["needs_manual_investigation"])
        VF -- "approved" --> WAIT(["awaiting_approval"])
    end

    PG -. "read-only" .-> PD
    BQ -. "read-only" .-> PD

    subgraph Gate["Human Gate, Execution & Reporting"]
        WAIT --> HUMAN{"Human approval (UI / CLI)"}
        HUMAN -- "reject" --> REJ(["rejected"])
        HUMAN -- "approve" --> EXEC["Executor (verify hash & fingerprint, write staging only, rebuild fact)"]
        EXEC -- "stale / error" --> EFAIL(["execution_failed"])
        EXEC --> RERECON["Re-reconcile (Profiler + Diff, read-only)"]
        RERECON -- "0 discrepancies" --> RES(["resolved"])
        RERECON -- "remaining > 0" --> UNRES(["unresolved"])
        RES --> REP["Reporter (GitHub Issue)"]
        UNRES --> REP
    end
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
Measured 2026-12-16 at commit `e076b24ea341` with `gemini-3.5-flash` (fallback `gemini-3.5-flash-lite`), seeds 42, 43, 44, 45, 46.

| Metric | Result | Target |
| --- | --- | --- |
| Anomalies detected | 30/30 | 100% (target) |
| Cause diagnosed correctly | 26/30 | at least 80% (target) |
| Fixed and re-reconciled to zero | 27/30 | at least 80% (target) |
| False alarms on clean data | 0/5 | 0 (target) |
| Model calls per run (average) | 2.49 | - |
| Tokens per run (average) | 16905.8 | - |
| Time per run (median) | 108.0 s | - |
| Runs that ended in an error | 2 | - |
| Runs that recovered from an error | 28 | - |

**Failed scenarios**

- `42:failed_batch`: run failed, execution not_executed, diagnosed failed_batch: table is not allowed: pos.outlet
- `45:timezone_shift`: run failed, execution not_executed, diagnosed timezone_shift: function is not allowed: timetostr
- `45:late_arrival`: run needs_manual_investigation, execution not_executed, diagnosed failed_batch
<!-- bench:end -->

### Reading these numbers

The five seeds are not a held-out set: the SQL guard and agent prompts were fixed after reading
failures on these same seeds. Two earlier runs on 2026-12-16 resolved 9 of 28 (incomplete run)
and 19 of 30 anomalies.

- `42:failed_batch`: on its second attempt the agent wrote a query that reads `pos.outlet` where
  that table is not allowed. The SQL guard rejected it, which ended the run.
- `45:timezone_shift`: the proposed SQL used a function that is not on the guard's allowlist.
- `45:late_arrival`: diagnosed as a failed batch; no fix passed verification.

All four diagnosis misses are `late_arrival` (three read as `timezone_shift`, one as
`failed_batch`). Three of those runs still reconciled to zero.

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

AI assistance: parts of this repository were written with AI coding agents (Claude Code, Gemini).
