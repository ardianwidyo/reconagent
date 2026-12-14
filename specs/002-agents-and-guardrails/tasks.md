# Tasks: Agen Rekonsiliasi dan Guardrail (Fase 2)

**Input**: Design documents from `/specs/002-agents-and-guardrails/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/cli.md`,
`contracts/run-result.schema.json`, `quickstart.md`, `.specify/memory/constitution.md` (v1.1.0)

**Tests**: Wajib mengikuti TDD (Constitution Prinsip VI): tulis tes → pastikan gagal → implementasi
→ tes lulus → refactor, dengan cakupan minimum 80% (`--cov-fail-under=80`).

**Organization**: Tugas dikelompokkan per User Story agar setiap cerita dapat diimplementasikan dan
diuji secara independen.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Dapat dikerjakan paralel (file berbeda, tidak bergantung pada tugas yang belum selesai)
- **[Story]**: User story terkait (`[US1]`–`[US5]`; tidak dipakai di Setup, Foundational, Polish)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Menambah dependency stack Fase 2, variabel lingkungan, dan kerangka paket agen serta
*test doubles* deterministik.

- [X] T001 Add `langgraph>=0.3`, `google-genai>=1.0`, and `langfuse>=2.50` to `pyproject.toml` and sync environment with `uv sync`
- [X] T002 [P] Document Phase 2 environment variables (`RECON_GEMINI_API_KEY`, `RECON_GEMINI_MODEL`, `RECON_GEMINI_FALLBACK_MODEL`, `RECON_LANGFUSE_*`, `RECON_MAX_LLM_CALLS`, `RECON_MAX_TOKENS_PER_RUN`, `RECON_MAX_RUN_SECONDS`) in `.env.example`
- [X] T003 [P] Create package init `src/reconagent/agents/__init__.py` and deterministic `FakeLLMClient` + `RecordingTracer` test doubles in `tests/integration/fake_llm.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Infrastruktur inti yang wajib selesai sebelum User Story mana pun dimulai: error,
konfigurasi + redaksi secret, model domain tervalidasi, protokol adaptor, SQL guard koreksi,
dry-run warehouse, skema Postgres `recon.*`, dan adaptor Gemini/RunStore/Langfuse.

**⚠️ CRITICAL**: Tidak ada pekerjaan User Story yang boleh dimulai sebelum fase ini selesai.

- [X] T004 [P] Add Phase 2 error types (`BudgetExceededError`, `AgentOutputError`, `LLMError`, `RunStateError`) in `src/reconagent/errors.py`
- [X] T005 [P] Extend `Settings` with Gemini, Langfuse, and run-budget configuration, add `require_agents()`, and include `gemini_api_key` and `langfuse_secret_key` in `Settings.secrets()` in `src/reconagent/config.py`
- [X] T006 [P] Create frozen agent domain models in `src/reconagent/domain/agents.py` implementing constrained fields from `data-model.md`: `RootCauseHypothesis.category`, `RootCauseHypothesis.confidence`, `RootCauseHypothesis.summary`, `RootCauseHypothesis.evidence_queries`, `RootCauseFinding.primary_cause`, `RootCauseFinding.hypotheses`, `FixAction.kind`, `FixAction.target_table`, `FixAction.dialect`, `FixAction.estimated_affected_rows`, `FixAction.dry_run_scanned_bytes`, `FixProposal.actions`, `FixProposal.total_estimated_rows`, `FixProposal.total_dry_run_bytes`, `VerificationVerdict.status`, `VerificationVerdict.simulated_remaining_discrepancies`, `VerificationVerdict.simulated_remaining_amount_delta`, `VerificationVerdict.reasons`, `BudgetConfig.max_llm_calls`, `BudgetConfig.max_total_tokens`, `BudgetConfig.max_duration_seconds`, `BudgetUsage.llm_calls`, `BudgetUsage.input_tokens`, `BudgetUsage.output_tokens`, `BudgetUsage.total_tokens`, `BudgetUsage.elapsed_seconds`, `BudgetUsage.retries`, `BudgetUsage.fallback_used`
- [X] T007 [P] Create frozen run and gate domain models in `src/reconagent/domain/runs.py` implementing constrained fields from `data-model.md`: `StepRecord.run_id`, `StepRecord.step_name`, `StepRecord.attempt`, `StepRecord.status`, `StepRecord.fallback_used`, `StepRecord.llm_calls`, `StepRecord.total_tokens`, `StepRecord.duration_ms`, `RunRecord.schema_version`, `RunRecord.run_id`, `RunRecord.status`, `RunRecord.verifier_retries`, `AgentGateScenarioResult.expected_cause`, `AgentGateScenarioResult.run_status`, `AgentGateReport.passed`
- [X] T008 [P] Extend `WarehouseReader` with `dry_run(sql: str) -> int` and define `LLMClient`, `RunStore`, and `Tracer` protocols in `src/reconagent/adapters/ports.py`
- [X] T009 Extend `validate_select` (allow read-only window `ROW_NUMBER` and timezone expressions) and add `validate_fix_sql` (staging-only `CREATE OR REPLACE TABLE {dataset}.stg_pos_transactions AS SELECT ...`) in `src/reconagent/adapters/sql_guard.py`
- [X] T010 Implement `BigQueryReader.dry_run` in `src/reconagent/adapters/bigquery.py` and `DuckDBWarehouseReader.dry_run` in `src/reconagent/adapters/duckdb_backend.py` (depends on T008, T009)
- [X] T011 [P] Add Postgres `recon` schema DDL (`recon.runs`, `recon.steps`, `recon.findings`, grants for `recon_writer` only; keep `recon_reader` strictly read-only) in `src/reconagent/adapters/ddl/postgres.sql`
- [X] T012 [P] Implement `GeminiLLMClient` wrapping `google-genai` structured JSON output and usage metadata in `src/reconagent/adapters/gemini.py` (depends on T008)
- [X] T013 [P] Implement `PostgresRunStore` and `MemoryRunStore` in `src/reconagent/adapters/run_store.py` (depends on T007, T008, T011)
- [X] T014 [P] Implement `LangfuseTracer` (non-fatal on transport failure, zero secret logging) and `NoopTracer` in `src/reconagent/adapters/langfuse_tracer.py` (depends on T008)

**Checkpoint**: Fondasi siap — implementasi User Story dapat dimulai.

---

## Phase 3: User Story 1 - Menjalankan rekonsiliasi otonom hingga usulan koreksi terverifikasi (Priority: P1) 🎯 MVP

**Goal**: Operator menjalankan satu run rekonsiliasi lokal (`recon run start`); data bersih
langsung selesai berstatus `clean` dengan 0 panggilan LLM, sedangkan data beranomali melewati
Root Cause → Fix Proposer → Verifier (simulasi nol-selisih deterministik) dan berhenti rapi di
`awaiting_approval` tanpa mengubah data.

**Independent Test**: Jalankan run pada data bersih (`status == "clean"`, `llm_calls == 0`) dan
pada 6 jenis anomali + skenario 2 anomali di DuckDB dengan `FakeLLMClient` (`status ==
"awaiting_approval"`, diagnosis cocok, `dry_run_passed == True`, simulasi selisih == 0, 0 baris
data berubah).

### Tests for User Story 1 (TDD — tulis dulu, pastikan FAIL) ⚠️

- [X] T015 [P] [US1] Write unit tests for deterministic Verifier simulation (`staging_ctas`, `backfill_batch`, multi-anomaly, evidence re-execution) in `tests/unit/test_verifier_sim.py`
- [X] T016 [P] [US1] Write contract test validating serialized `RunRecord` against `specs/002-agents-and-guardrails/contracts/run-result.schema.json` in `tests/contract/test_run_result_schema.py`
- [X] T017 [P] [US1] Write integration tests for end-to-end LangGraph (clean short-circuit, all 6 single anomalies, and 2-anomaly combo on DuckDB with `FakeLLMClient`) in `tests/integration/test_agent_graph.py`

### Implementation for User Story 1

- [X] T018 [P] [US1] Write structured system/user prompt builders for Root Cause Agent and Fix Proposer in `src/reconagent/agents/prompts.py`
- [X] T019 [US1] Implement `RootCauseAgent` node (consumes `DiffResult`, runs read-only investigative queries via `SourceReader`/`WarehouseReader`, outputs `RootCauseFinding`) in `src/reconagent/agents/root_cause.py` (depends on T018)
- [X] T020 [US1] Implement `FixProposer` node (produces `FixProposal` with `staging_ctas` / `backfill_batch`, validates via `validate_fix_sql`/`validate_select`, runs `dry_run`) in `src/reconagent/agents/fix_proposer.py` (depends on T018)
- [X] T021 [US1] Implement `Verifier` node (re-executes `EvidenceQuery`, validates & dry-runs `FixProposal`, deterministically simulates post-fix aggregates against `Profile.source` via `diff.compare`) in `src/reconagent/agents/verifier.py`
- [X] T022 [US1] Build LangGraph `StateGraph` (`profiler_diff` → `clean` / `root_cause` → `fix_proposer` → `verifier` → `awaiting_approval`) in `src/reconagent/agents/graph.py` (depends on T019, T020, T021)
- [X] T023 [US1] Implement orchestration service facade (`start_run`, `get_run`, `list_runs`) in `src/reconagent/agents/service.py` (depends on T022)
- [X] T024 [US1] Implement CLI commands `recon run start`, `recon run show`, and `recon run list` per `contracts/cli.md` in `src/reconagent/cli/run.py` and register `run` subcommand in `src/reconagent/cli/main.py` (depends on T023)

**Checkpoint**: User Story 1 (MVP) lengkap dan dapat diuji secara independen.

---

## Phase 4: User Story 2 - Umpan balik Verifier dan eskalasi ke investigasi manual (Priority: P1)

**Goal**: Ketika bukti diagnosis kurang atau simulasi koreksi tidak menolkan selisih, Verifier
menolak dan mengembalikan ke Root Cause dengan alasan spesifik, dibatasi maksimal 2 kali
pengulangan; setelah 2 pengulangan gagal, run berhenti rapi di `needs_manual_investigation`.

**Independent Test**: Uji di DuckDB dengan `FakeLLMClient` yang mengembalikan diagnosis/koreksi
cacat pada percobaan pertama lalu benar pada percobaan kedua (`awaiting_approval`,
`verifier_retries == 1`), serta skenario gagal 3 kali berturut-turut (`needs_manual_investigation`,
`verifier_retries == 2`, semua alasan penolakan tercatat).

### Tests for User Story 2 (TDD — tulis dulu, pastikan FAIL) ⚠️

- [X] T025 [P] [US2] Write integration tests for Verifier rejection feedback recovery (retry 1/2 succeeds) and bounded escalation (`needs_manual_investigation` after 2 retries) in `tests/integration/test_verifier_loop.py`

### Implementation for User Story 2

- [X] T026 [US2] Incorporate `VerificationVerdict.reasons` feedback into Root Cause re-investigation prompt and revision context in `src/reconagent/agents/prompts.py` and `src/reconagent/agents/root_cause.py`
- [X] T027 [US2] Wire conditional Verifier retry edge (`verifier_retries < 2` → `root_cause`, `>= 2` → `needs_manual_investigation`) and per-attempt `StepRecord` tracking in `src/reconagent/agents/graph.py` (depends on T026)

**Checkpoint**: User Stories 1 dan 2 bekerja dan teruji independen.

---

## Phase 5: User Story 3 - Penegakan guardrail hanya-baca dan validasi query (Priority: P1)

**Goal**: Membuktikan secara deterministik bahwa seluruh agen hanya bisa membaca data, semua SQL
tulis/DDL/DML/non-staging/melebihi batas pindaian ditolak sebelum dieksekusi, tidak ada akses ke
schema `truth`, dan 0 baris data berubah sepanjang Fase 2.

**Independent Test**: Jalankan uji negatif `sql_guard`, tes arsitektur anti-intip/anti-tulis di
`agents/`, dan verifikasi checksum sebelum-sesudah run di sumber & warehouse identik.

### Tests for User Story 3 (TDD — tulis dulu, pastikan FAIL) ⚠️

- [X] T028 [P] [US3] Write negative unit tests for `validate_select`, `validate_fix_sql`, and `dry_run` byte-cap enforcement (write SQL, DML `INSERT`/`DELETE`/`MERGE`, DDL, non-staging targets, `truth.*`, comments, multi-statement, oversized scan) in `tests/unit/test_sql_guard_fix.py`
- [X] T029 [P] [US3] Write architecture test ensuring `src/reconagent/agents/` never imports `reconagent.truth` or writer adapters (`SourceWriter`, `WarehouseWriter`, `PostgresWriter`, `BigQueryWriter`) in `tests/architecture/test_agent_isolation.py`
- [X] T030 [P] [US3] Write integration test verifying guardrail rejection recording and zero row mutations in source and warehouse across all run outcomes in `tests/integration/test_guardrail_enforcement.py`

### Implementation for User Story 3

- [X] T031 [US3] Ensure rejected investigative queries, non-staging fix proposals, and byte-cap violations are recorded cleanly on `StepRecord` without swallowing errors in `src/reconagent/agents/root_cause.py`, `src/reconagent/agents/fix_proposer.py`, and `src/reconagent/agents/verifier.py`

**Checkpoint**: Seluruh guardrail keamanan Prinsip I terbukti lewat tes negatif dan arsitektur.

---

## Phase 6: User Story 4 - Ketahanan error, batas anggaran run, dan kelanjutan run terputus (Priority: P2)

**Goal**: Setiap panggilan LLM terlindungi oleh batas anggaran (`budget_exceeded`), retry skema
Pydantic maks 2x dengan umpan balik error, *exponential backoff* untuk 429/timeout + perpindahan
otomatis ke model cadangan, serta penyimpanan status per langkah agar `recon run resume` dapat
melanjutkan run terputus tanpa mengulang langkah yang sudah selesai.

**Independent Test**: Uji terkontrol untuk (a) JSON/skema rusak → 2x retry lalu gagal eksplisit,
(b) 429/timeout → backoff + fallback ke `gemini-2.5-flash-lite`, (c) batas calls/tokens/seconds
terlampaui → `budget_exceeded`, (d) interupsi setelah `root_cause` lalu `resume_run` langsung
masuk `fix_proposer`.

### Tests for User Story 4 (TDD — tulis dulu, pastikan FAIL) ⚠️

- [X] T032 [P] [US4] Write unit tests for `RunBudget` (max calls, max tokens, max duration raising `BudgetExceededError`) in `tests/unit/test_budget.py`
- [X] T033 [P] [US4] Write unit tests for `ResilientLLMRunner` (2x schema retry with validation error feedback, 429/timeout exponential backoff, fallback model switch, primary+fallback exhaustion) in `tests/unit/test_resilient_llm.py`
- [X] T034 [P] [US4] Write unit tests for `RunStore` persistence and terminal-status rejection on resume in `tests/unit/test_run_store.py`
- [X] T035 [P] [US4] Write integration test for mid-run interruption after `root_cause` and `resume_run` skipping completed steps in `tests/integration/test_run_resume.py`

### Implementation for User Story 4

- [X] T036 [P] [US4] Implement immutable `RunBudget` tracker (`BudgetConfig` / `BudgetUsage`) in `src/reconagent/agents/budget.py`
- [X] T037 [US4] Implement `ResilientLLMRunner` (budget guard, exponential backoff, fallback model, 2x schema validation retry) in `src/reconagent/agents/llm.py` (depends on T036)
- [X] T038 [US4] Integrate `ResilientLLMRunner` and `BudgetExceededError` clean transition (`status = "budget_exceeded"`) into `src/reconagent/agents/root_cause.py`, `src/reconagent/agents/fix_proposer.py`, and `src/reconagent/agents/graph.py` (depends on T037)
- [X] T039 [US4] Implement per-step snapshot persistence and `resume_run` entry routing (skipping completed steps, rejecting terminal/unknown `run_id`) in `src/reconagent/agents/graph.py` and `src/reconagent/agents/service.py` (depends on T038)
- [X] T040 [US4] Add CLI command `recon run resume <RUN_ID>` per `contracts/cli.md` in `src/reconagent/cli/run.py` (depends on T039)

**Checkpoint**: Ketahanan error, batas anggaran, dan resume run terputus bekerja penuh.

---

## Phase 7: User Story 5 - Jejak eksekusi lengkap (*observability*) dan evaluasi gerbang fase (Priority: P2)

**Goal**: Setiap run terekam utuh sebagai satu trace Langfuse (`trace_id`, `trace_url`, langkah,
prompt, query, token, durasi, retry, fallback) tanpa kebocoran secret, dan perintah
`recon gate-agents` menjalankan evaluasi lintas skenario berlabel secara jujur.

**Independent Test**: Jalankan satu run dengan `RecordingTracer` dan pastikan semua span/generasi
serta peristiwa retry/fallback terekam dengan 0 secret; jalankan `recon gate-agents --seeds 42`
pada DuckDB + `FakeLLMClient` dan periksa laporan `AgentGateReport` termasuk pencatatan kegagalan.

### Tests for User Story 5 (TDD — tulis dulu, pastikan FAIL) ⚠️

- [X] T041 [P] [US5] Write unit tests for `Tracer` instrumentation (spans, generations, retry/fallback metadata, `trace_url`, secret redaction, non-fatal outage) in `tests/unit/test_tracing.py`
- [X] T042 [P] [US5] Write integration tests for CLI `recon run` (`start`/`resume`/`show`/`list`) and `recon gate-agents` (pass and exit code 3 on failure) in `tests/integration/test_cli_run.py`

### Implementation for User Story 5

- [X] T043 [US5] Instrument `src/reconagent/agents/graph.py`, `src/reconagent/agents/llm.py`, `src/reconagent/agents/root_cause.py`, `src/reconagent/agents/fix_proposer.py`, and `src/reconagent/agents/verifier.py` with `Tracer` spans/generations and persist `trace_id`/`trace_url` on `RunRecord`
- [X] T044 [US5] Implement Phase 2 agent gate runner (`AgentGateReport`, 6 anomalies × N seeds + N clean runs, honest failure recording) in `src/reconagent/gate/agent_runner.py`
- [X] T045 [US5] Add CLI command `recon gate-agents` per `contracts/cli.md` in `src/reconagent/cli/run.py` and register in `src/reconagent/cli/main.py` (depends on T044)

**Checkpoint**: Observability dan evaluasi gerbang Fase 2 siap digunakan lokal dan di CI.

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Tes live (opt-in), dokumentasi & Credits lomba, sinkronisasi Constitution Check, dan
validasi akhir lint + cakupan ≥ 80%.

- [X] T046 [P] Add opt-in live end-to-end smoke test (`@pytest.mark.live`: 1 clean + 1 anomaly run against real Neon, BigQuery sandbox, Gemini API, Langfuse) in `tests/live/test_live_agents.py`
- [X] T047 [P] Update `README.md` (Phase 2 status, CLI usage, env vars, and Credits for `langgraph`, `google-genai`, `langfuse`, Gemini models) and add `gate-agents` target in `Makefile`
- [X] T048 [P] Update Constitution Check status in `specs/002-agents-and-guardrails/plan.md` to reflect Constitution v1.1.0 (`✅ Lolos`)
- [X] T049 Run full verification suite (`uv run ruff check src tests`, `uv run pytest`, and `specs/002-agents-and-guardrails/quickstart.md` offline checks) and confirm ≥ 80% coverage with 0 lint errors

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: Mulai langsung.
- **Phase 2 (Foundational)**: Bergantung pada Phase 1 — **MEMBLOKIR** seluruh User Story.
- **Phase 3 (US1 — MVP)**: Bergantung pada Phase 2.
- **Phase 4 (US2 — Verifier Loop)**: Bergantung pada Phase 3 (memperluas edge & prompt Root Cause/Verifier).
- **Phase 5 (US3 — Guardrails)**: Dapat dimulai paralel setelah Phase 2 selesai (atau tepat setelah US1 untuk uji integrasi end-to-end).
- **Phase 6 (US4 — Resilience & Resume)**: Bergantung pada Phase 3 (mengintegrasikan `ResilientLLMRunner` & checkpoint resume ke graf).
- **Phase 7 (US5 — Observability & Gate)**: Bergantung pada Phase 3 & Phase 6 (merekam retry/fallback ke trace & menjalankan gate).
- **Phase 8 (Polish)**: Bergantung pada seluruh User Story yang ditargetkan.

### Parallel Opportunities

```bash
# Phase 2 (Foundational) — model domain & adaptor paralel:
T004 (errors.py) | T005 (config.py) | T006 (domain/agents.py) | T007 (domain/runs.py) | T008 (ports.py)
T011 (postgres.sql) | T012 (gemini.py) | T013 (run_store.py) | T014 (langfuse_tracer.py)

# Phase 3 (US1) — seluruh tes TDD paralel sebelum implementasi:
T015 (test_verifier_sim.py) | T016 (test_run_result_schema.py) | T017 (test_agent_graph.py)

# Phase 5 (US3) — seluruh uji guardrail negatif & arsitektur paralel:
T028 (test_sql_guard_fix.py) | T029 (test_agent_isolation.py) | T030 (test_guardrail_enforcement.py)

# Phase 6 (US4) — seluruh tes ketahanan paralel:
T032 (test_budget.py) | T033 (test_resilient_llm.py) | T034 (test_run_store.py) | T035 (test_run_resume.py)
```

## Implementation Strategy

### MVP First (Phase 1 + Phase 2 + US1)
1. Selesaikan Phase 1 (Setup) & Phase 2 (Foundational).
2. Selesaikan Phase 3 (US1): run end-to-end lokal untuk data bersih dan 6 anomali hingga `awaiting_approval` dengan simulasi Verifier deterministik.
3. **STOP & VALIDATE**: Jalankan `uv run pytest` dan pastikan seluruh tes US1 lulus.

### Incremental Delivery
1. Tambah **US2** (loop umpan balik Verifier & eskalasi manual maks 2x) → verifikasi independen.
2. Tambah **US3** (rangkaian uji negatif guardrail & isolasi arsitektur) → verifikasi 100% penolakan.
3. Tambah **US4** (budget guard, retry/backoff, model cadangan, resume `run_id`) → verifikasi pemulihan.
4. Tambah **US5** (Langfuse tracing & `recon gate-agents`) → verifikasi laporan gerbang Fase 2.
5. Tutup dengan **Phase 8** (live test, README Credits, ruff + coverage ≥ 80%).
