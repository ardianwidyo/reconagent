# Data Model: Agen Rekonsiliasi dan Guardrail (Fase 2)

**Feature**: [spec.md](spec.md) · **Research**: [research.md](research.md) · **Date**: 2026-12-11

Semua model domain Python menggunakan Pydantic v2 `Frozen` (immutable, Prinsip VII) dan disimpan
di `src/reconagent/domain/runs.py` dan `src/reconagent/domain/agents.py`.

## 1. Domain Models (Kontrak Antar-Agen)

### `RunStatus` & `StepName` & `StepStatus`

- `RunStatus`:
  `Literal["running", "clean", "awaiting_approval", "needs_manual_investigation", "budget_exceeded", "failed"]`
  - Status terminal (tidak dapat di-resume): `clean`, `awaiting_approval`,
    `needs_manual_investigation`, `budget_exceeded`.
  - Status dapat di-resume: `running`, `failed` (jika gagal di tengah langkah akibat gangguan
    eksternal dan operator ingin mencoba lanjut dari langkah terakhir yang belum selesai).
- `StepName`:
  `Literal["profiler_diff", "root_cause", "fix_proposer", "verifier"]`
- `StepStatus`:
  `Literal["pending", "running", "completed", "failed", "retrying"]`

### `RootCauseCategory` & `RootCauseHypothesis` & `RootCauseFinding`

- `RootCauseCategory`:
  `Literal["duplicate", "timezone_shift", "late_arrival", "failed_batch", "outlet_mapping", "rounding", "unknown"]`
- `RootCauseHypothesis` (frozen):
  - `category: RootCauseCategory`
  - `confidence: float` (`ge=0.0, le=1.0`)
  - `summary: str` (penjelasan ringkas non-teknis, min 10 karakter)
  - `affected_outlets: tuple[str, ...]`
  - `affected_dates: tuple[date, ...]`
  - `evidence_queries: tuple[EvidenceQuery, ...]` (min 1 query baca-saja)
- `RootCauseFinding` (frozen):
  - `primary_cause: RootCauseCategory`
  - `hypotheses: tuple[RootCauseHypothesis, ...]` (min 1; multi-anomali memuat >1 hipotesis)
  - `investigative_queries: tuple[EvidenceQuery, ...]` (semua query baca-saja yang dijalankan)
  - `evidence_rows: dict[str, int]` (jumlah baris yang dikembalikan per query bukti)
  - `reasoning: str`

### `FixAction` & `FixProposal`

- `FixKind`: `Literal["staging_ctas", "backfill_batch"]`
- `FixAction` (frozen):
  - `kind: FixKind`
  - `target_table: str` (wajib `{dataset}.stg_pos_transactions`)
  - `sql: str` (untuk `staging_ctas`: `CREATE OR REPLACE TABLE {dataset}.stg_pos_transactions AS SELECT ...`; untuk `backfill_batch`: `SELECT ... FROM pos.pos_transactions WHERE ...`)
  - `dialect: Literal["bigquery", "postgres", "duckdb"]`
  - `description: str`
  - `estimated_affected_rows: int` (`ge=0`)
  - `dry_run_scanned_bytes: int` (`ge=0`)
- `FixProposal` (frozen):
  - `summary: str`
  - `actions: tuple[FixAction, ...]` (min 1; berurutan untuk multi-anomali)
  - `total_estimated_rows: int` (`ge=0`)
  - `total_dry_run_bytes: int` (`ge=0`)
  - `dry_run_passed: bool`

### `VerificationVerdict`

- `VerificationStatus`: `Literal["approved", "rejected"]`
- `VerificationVerdict` (frozen):
  - `status: VerificationStatus`
  - `evidence_verified: bool`
  - `dry_run_verified: bool`
  - `simulated_remaining_discrepancies: int` (`ge=0`)
  - `simulated_remaining_amount_delta: Amount` (Decimal)
  - `reasons: tuple[str, ...]` (wajib non-kosong bila `status == "rejected"`)

### `BudgetConfig` & `BudgetUsage`

- `BudgetConfig` (frozen):
  - `max_llm_calls: int` (`ge=1`, default `15`)
  - `max_total_tokens: int` (`ge=100`, default `50_000`)
  - `max_duration_seconds: float` (`gt=0`, default `180.0`)
- `BudgetUsage` (frozen):
  - `llm_calls: int` (`ge=0`, default `0`)
  - `input_tokens: int` (`ge=0`, default `0`)
  - `output_tokens: int` (`ge=0`, default `0`)
  - `total_tokens: int` (`ge=0`, default `0`)
  - `elapsed_seconds: float` (`ge=0.0`, default `0.0`)
  - `retries: int` (`ge=0`, default `0`)
  - `fallback_used: bool` (default `False`)

### `StepRecord` & `RunRecord`

- `StepRecord` (frozen):
  - `run_id: str` (format `run_<12 hex>`)
  - `step_name: StepName`
  - `attempt: int` (`ge=1`)
  - `status: StepStatus`
  - `model_used: str | None`
  - `fallback_used: bool`
  - `llm_calls: int`
  - `total_tokens: int`
  - `duration_ms: int`
  - `error_message: str | None`
  - `output_json: dict[str, Any] | None`
  - `started_at: datetime`
  - `finished_at: datetime | None`
- `RunRecord` (frozen):
  - `schema_version: Literal["1.0"] = "1.0"`
  - `run_id: str`
  - `range: DateRange`
  - `scenario_id: str | None`
  - `status: RunStatus`
  - `verifier_retries: int` (`ge=0, le=2`)
  - `budget_config: BudgetConfig`
  - `budget_usage: BudgetUsage`
  - `trace_id: str | None`
  - `trace_url: str | None`
  - `diff_result: DiffResult | None`
  - `finding: RootCauseFinding | None`
  - `fix_proposal: FixProposal | None`
  - `verdict: VerificationVerdict | None`
  - `steps: tuple[StepRecord, ...]`
  - `error_message: str | None`
  - `created_at: datetime`
  - `updated_at: datetime`

## 2. State Machine & Transisi Run

```mermaid
stateDiagram-v2
    [*] --> running : recon run start
    running --> clean : profiler_diff (0 selisih)
    running --> running : profiler_diff (>0 selisih) -> root_cause -> fix_proposer -> verifier
    running --> awaiting_approval : verifier approved (simulated delta == 0)
    running --> running : verifier rejected & verifier_retries < 2 (kembali ke root_cause)
    running --> needs_manual_investigation : verifier rejected & verifier_retries >= 2
    running --> budget_exceeded : llm_calls / tokens / duration melebihi batas
    running --> failed : error tak terpulihkan (mis. primary + fallback gagal)
    failed --> running : recon run resume <run_id>
    running --> running : recon run resume <run_id> (bila proses terputus)
```

Aturan transisi wajib:
- `verifier_retries` bertambah 1 setiap kali Verifier menolak dan mengembalikan ke Root Cause;
  maksimal 2 kali pengembalian (total maksimal 3 evaluasi Verifier).
- Status terminal (`clean`, `awaiting_approval`, `needs_manual_investigation`, `budget_exceeded`)
  tidak dapat di-resume.
- Semua data sumber (`pos.*`) dan warehouse (`recon_wh.*`) tidak pernah berubah di transisi mana
  pun dalam Fase 2.

## 3. Skema Postgres Permanen (`schema recon`)

Ditambahkan ke `src/reconagent/adapters/ddl/postgres.sql`:

```sql
CREATE SCHEMA IF NOT EXISTS recon;

CREATE TABLE IF NOT EXISTS recon.runs (
    run_id text PRIMARY KEY,
    start_date date NOT NULL,
    end_date date NOT NULL,
    scenario_id text,
    status text NOT NULL CHECK (status IN (
        'running', 'clean', 'awaiting_approval',
        'needs_manual_investigation', 'budget_exceeded', 'failed'
    )),
    verifier_retries integer NOT NULL DEFAULT 0,
    budget_config jsonb NOT NULL,
    budget_usage jsonb NOT NULL,
    trace_id text,
    trace_url text,
    state_snapshot jsonb NOT NULL,
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS recon.steps (
    run_id text NOT NULL REFERENCES recon.runs (run_id) ON DELETE CASCADE,
    step_name text NOT NULL CHECK (step_name IN (
        'profiler_diff', 'root_cause', 'fix_proposer', 'verifier'
    )),
    attempt integer NOT NULL CHECK (attempt >= 1),
    status text NOT NULL CHECK (status IN (
        'pending', 'running', 'completed', 'failed', 'retrying'
    )),
    model_used text,
    fallback_used boolean NOT NULL DEFAULT false,
    llm_calls integer NOT NULL DEFAULT 0,
    total_tokens integer NOT NULL DEFAULT 0,
    duration_ms integer NOT NULL DEFAULT 0,
    error_message text,
    output_json jsonb,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    PRIMARY KEY (run_id, step_name, attempt)
);

CREATE TABLE IF NOT EXISTS recon.findings (
    run_id text PRIMARY KEY REFERENCES recon.runs (run_id) ON DELETE CASCADE,
    primary_cause text NOT NULL,
    confidence numeric(4,3) NOT NULL,
    finding_json jsonb NOT NULL,
    fix_proposal_json jsonb,
    verdict_json jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

GRANT USAGE ON SCHEMA recon TO recon_writer;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA recon TO recon_writer;
```

Catatan keamanan: `recon_reader` (role agen) tetap **tidak** diberi akses ke `truth` maupun akses
tulis ke `pos`/`recon`.

## 4. Laporan Evaluasi Gerbang Fase 2 (`AgentGateReport`)

- `AgentGateScenarioResult` (frozen):
  - `scenario_id: str`
  - `seed: int`
  - `expected_cause: str` (`clean` atau salah satu dari 6 jenis anomali)
  - `run_id: str`
  - `run_status: RunStatus`
  - `diagnosed_cause: str | None`
  - `diagnosis_correct: bool`
  - `verification_passed: bool`
  - `false_alarm: bool`
  - `llm_calls: int`
  - `total_tokens: int`
  - `duration_seconds: float`
  - `retries: int`
  - `fallback_used: bool`
  - `trace_url: str | None`
  - `error_message: str | None`
- `AgentGateReport` (frozen):
  - `generated_at: datetime`
  - `seeds: tuple[int, ...]`
  - `anomaly_total: int`
  - `diagnosis_correct_count: int`
  - `verification_passed_count: int`
  - `clean_total: int`
  - `false_alarm_count: int`
  - `passed: bool` (`diagnosis_correct_count >= 0.8 * anomaly_total` dan `verification_passed_count >= 0.8 * anomaly_total` dan `false_alarm_count == 0`)
  - `scenarios: tuple[AgentGateScenarioResult, ...]`
