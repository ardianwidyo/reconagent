# Tasks: UI Persetujuan, Executor, Reporter, dan Live Demo (Fase 3)

**Input**: Design documents from `/specs/003-ui-executor-deploy/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/cli.md`,
`contracts/ui.md`, `contracts/issue-body.md`, `contracts/bench-results.schema.json`,
`contracts/replay-run.schema.json`, `quickstart.md`, `.specify/memory/constitution.md` (v1.2.1)

**Tests**: Wajib TDD (Constitution Prinsip VI). Urutannya: tulis tes, pastikan gagal,
implementasi, tes lulus, lalu refactor. Cakupan minimum 80% (`--cov-fail-under=80`). Tes negatif
guardrail Executor wajib ada.

**Organization**: Tugas dikelompokkan per user story, urut prioritas: US1, US2, US4, US5 (P1),
lalu US3 (P2) dan US6 (P3). Batas fitur beku: 27 Desember 2026.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: bisa dikerjakan paralel (file berbeda, tidak bergantung pada tugas yang belum selesai)
- **[Story]**: `[US1]`–`[US6]`; tidak dipakai di Setup, Foundational, dan Polish

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: dependensi baru, variabel lingkungan, kerangka paket, dan *test doubles*.

- [X] T001 Add `streamlit>=1.40` and `httpx` (explicit, previously transitive) to `[project].dependencies` in `pyproject.toml`, then run `uv sync` and commit the updated `uv.lock`
- [X] T002 [P] Document Phase 3 variables in `.env.example`: `RECON_GITHUB_TOKEN`, `RECON_GITHUB_REPO`, `RECON_DEMO_RUNS_PER_HOUR` (6), `RECON_DEMO_LOCK_SECONDS` (300), `RECON_LANGFUSE_PROJECT_ID`, `RECON_BQ_READER_CREDENTIALS_JSON`, `RECON_BQ_WRITER_CREDENTIALS_JSON` (research.md R4–R6, R10)
- [X] T003 [P] Create empty packages `src/reconagent/executor/__init__.py`, `src/reconagent/reporter/__init__.py`, `src/reconagent/demo/__init__.py`, `src/reconagent/bench/__init__.py`, and app folders `app/components/__init__.py`, `app/replay/.gitkeep`, `tests/ui/__init__.py`
- [X] T004 [P] Add a `FakeGitHub` helper built on `httpx.MockTransport` (records created issues, supports marker search, can be set to fail) in `tests/integration/fake_github.py`, and a DuckDB `writer_and_reader` fixture that loads a scenario for Executor tests in `tests/integration/conftest.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: error types, konfigurasi, perluasan model run, migrasi skema, *compare-and-set* di
`RunStore`, `append_rows` di warehouse, dan `start_run` yang menerima `run_id`/`origin`.

**⚠️ CRITICAL**: tidak ada pekerjaan user story yang dimulai sebelum fase ini selesai.

- [X] T005 [P] Add error types `ExecutionError`, `StaleApprovalError`, `ReporterError`, `DemoBusyError`, `QuotaExceededError` (all subclasses of `ReconError`, messages free of secrets) in `src/reconagent/errors.py`
- [X] T006 [P] Write config tests in `tests/unit/test_config.py`: `*_CREDENTIALS_JSON` and path for the same role are mutually exclusive, JSON and GitHub token values appear in `Settings.secrets()`, and `require_executor()`/`require_reporter()`/`require_demo()` name only the missing variables
- [X] T007 Extend `Settings` in `src/reconagent/config.py` with `github_token: SecretStr`, `github_repo` (pattern `owner/name`), `demo_runs_per_hour` (≥1, default 6), `demo_lock_seconds` (≥60, default 300), `langfuse_project_id`, `bq_reader_credentials_json`/`bq_writer_credentials_json: SecretStr`, plus `require_executor()`, `require_reporter()`, `require_demo()` and the `secrets()` additions (depends on T006)
- [X] T008 [P] Write unit tests for Phase 3 domain models and the transition table in `tests/unit/test_phase3_domain.py` and `tests/unit/test_transitions.py`: every arrow in data-model.md §1 is allowed, every other pair is rejected, `ExecutionRecord` resolved⇔zero discrepancies, `ReportTicket` created requires number+URL, and Phase 2 snapshots (`schema_version` "1.0") still validate
- [X] T009 [P] Create `src/reconagent/domain/execution.py` implementing data-model.md `StagingFingerprint.scenario_id`, `StagingFingerprint.row_count`, `StagingFingerprint.amount_sum`, `StagingFingerprint.computed_at`, `ApprovalDecision.decision`, `ApprovalDecision.source`, `ApprovalDecision.proposal_sha256`, `ApprovalDecision.reason`, `ApprovalDecision.decided_at`, `ExecutionRecord.status`, `ExecutionRecord.applied_actions`, `ExecutionRecord.before_totals`, `ExecutionRecord.after_diff`, `ExecutionRecord.failure_reason`, `ExecutionRecord.started_at`, `ExecutionRecord.finished_at`, `AppliedAction.kind`, `AppliedAction.target_table`, `AppliedAction.sql_sha256`, `AppliedAction.rows_written`, `AppliedAction.duration_ms`, `ReportTicket.status`, `ReportTicket.issue_number`, `ReportTicket.issue_url`, `ReportTicket.attempts`, `ReportTicket.error_message`, `ReportTicket.updated_at` (depends on T008)
- [X] T010 Extend `src/reconagent/domain/runs.py` implementing data-model.md `RunRecord.schema_version`, `RunRecord.origin`, `RunRecord.status` (new values), `RunRecord.staging_fingerprint`, `RunRecord.approval`, `RunRecord.execution`, `RunRecord.report`, and `StepRecord.step_name` (new values `approval`, `executor`, `rereconcile`, `reporter`); add `ALLOWED_TRANSITIONS` and extend `TERMINAL_RUN_STATUSES` (depends on T009)
- [X] T011 [P] Add the idempotent Phase 3 migration to `src/reconagent/adapters/ddl/postgres.sql` (research.md R11): `recon.runs.origin` column, replaced `CHECK` constraints for status and `step_name`, index `(origin, created_at)`, table `recon.demo_lock` implementing data-model.md `DemoLock.id`, `DemoLock.holder`, `DemoLock.operation`, `DemoLock.run_id`, `DemoLock.acquired_at`, `DemoLock.expires_at` with its single seed row, and grants for `recon_writer` only; extend `tests/unit/test_db_init.py` to run the script twice without error
- [X] T012 [P] Extend the `RunStore` protocol with `transition(run_id, expected_status, new_record, snapshot) -> RunRecord` and `count_demo_runs(since) -> tuple[int, datetime | None]`, and `WarehouseWriter` with `append_rows(table, rows) -> int` in `src/reconagent/adapters/ports.py`
- [X] T013 Write run-store tests in `tests/unit/test_run_store.py`: `transition` succeeds only from the expected status, two concurrent transitions yield exactly one winner (threads with `MemoryRunStore`), `origin` persists, and `count_demo_runs` counts only `origin='demo'` within the window (depends on T010, T012)
- [X] T014 Implement `transition` (single `UPDATE ... WHERE run_id=%s AND status=%s RETURNING`), the `origin` column write, and `count_demo_runs` in `PostgresRunStore`, plus equivalent lock-protected logic in `MemoryRunStore`, in `src/reconagent/adapters/run_store.py` (depends on T013)
- [X] T015 Implement `BigQueryWriter.append_rows` (load job `WRITE_APPEND`, schema from `bq_schema.TABLE_SCHEMAS`), let `build_client` accept service-account info from `*_CREDENTIALS_JSON` via `from_service_account_info` (research.md R3–R4), and add `append_rows` to the DuckDB writer; cover both in `src/reconagent/adapters/bigquery.py`, `src/reconagent/adapters/duckdb_backend.py`, `src/reconagent/cli/context.py`, and `tests/unit/test_bigquery_adapter.py` (depends on T007, T012)
- [X] T016 Let `start_run(deps, request, *, run_id=None, origin="cli")` accept a caller-supplied `run_id` and store `origin` (Phase 2 behaviour unchanged when omitted) in `src/reconagent/agents/service.py` and `src/reconagent/agents/graph.py`; add a regression case to `tests/integration/test_agent_graph.py` (depends on T010)
- [X] T017 [P] Extend `specs/002-agents-and-guardrails/contracts/run-result.schema.json` additively for `RunRecord` 1.1 (new statuses, `origin`, `staging_fingerprint`, `approval`, `execution`, `report`, new step names) and add the 1.1 cases to `tests/contract/test_run_result_schema.py` (depends on T010)
- [X] T018 Add `resume_trace(trace_id, trace_url)` to the `Tracer` protocol (re-attaches to an existing trace without emitting a new `run:` span) in `src/reconagent/adapters/ports.py`, implement it in `NoopTracer` and `LangfuseTracer` in `src/reconagent/adapters/langfuse_tracer.py`, and test it in `tests/unit/test_tracing.py` (depends on T012)

**Checkpoint**: fondasi siap; user story bisa dimulai.

---

## Phase 3: User Story 1 - Alur demo end-to-end di antarmuka web (Priority: P1) 🎯 MVP

**Goal**: pengunjung menyuntik anomali, menjalankan rekonsiliasi, melihat linimasa langsung, dan
menyetujui atau menolak di halaman Streamlit. Persetujuan dicatat (`approved`); penolakan
menghasilkan `rejected`.

**Independent Test**: dengan layanan tiruan dan DuckDB, buka halaman lewat `AppTest`, suntik satu
anomali, lalu jalankan run. Linimasa harus bertambah, hasil tampil sesuai contracts/ui.md baris
4–6, tombol keputusan aktif hanya pada `awaiting_approval`, dan Tolak menghasilkan `rejected`
tanpa perubahan data.

### Tests for User Story 1 (TDD: tulis dulu, pastikan FAIL) ⚠️

- [X] T019 [P] [US1] Write unit tests for approval in `tests/unit/test_approval.py`: canonical `proposal_sha256` is stable and changes when any action SQL changes, approve/reject only from `awaiting_approval`, `reason` is trimmed and stripped of control characters and rejected above 500 characters, `decide` accepts only `source="ui"`, CLI approve/reject records `source="cli"`, and `bench_auto` is refused outside the benchmark (data-model.md `ApprovalDecision.source`)
- [X] T020 [P] [US1] Write unit tests for UI input models in `tests/unit/test_demo_requests.py`: `InjectRequest` accepts 1–2 unique known anomaly types only, and `DecisionRequest` rejects malformed `run_id` and over-long `reason`
- [X] T021 [P] [US1] Write integration tests for `DemoService` in `tests/integration/test_demo_service.py` (DuckDB + `FakeLLMClient` + `MemoryRunStore`): `start` returns a `run_id` before the run finishes, the run is stored with `origin="demo"`, the date range comes from `generation_meta`, the staging fingerprint is attached on `awaiting_approval`, reject → `rejected` with source data unchanged, approve → `approved`, and the truth label is shown only for `LABEL_VISIBLE_STATUSES` (hidden during `awaiting_approval`, `approved`, `executing`)
- [X] T022 [P] [US1] Write `AppTest` UI tests in `tests/ui/test_streamlit_app.py` with a fake `DemoService`: sections and enable rules from contracts/ui.md rows 1–6 and 9, required messages for `clean`, `needs_manual_investigation`, `budget_exceeded`, `failed`, a missing trace, an empty or missing warehouse ("Data demo belum dimuat atau sudah kedaluwarsa. Tekan Reset demo."), `?run=` restoring the view, and numbers rendered from `DiffResult` rather than from model text

### Implementation for User Story 1

- [X] T023 [P] [US1] Create `src/reconagent/domain/demo.py` with `InjectRequest` and `DecisionRequest` implementing data-model.md `InjectRequest.anomalies`, `DecisionRequest.run_id`, `DecisionRequest.decision`, `DecisionRequest.reason`
- [X] T024 [P] [US1] Implement `compute_staging_fingerprint(warehouse_reader) -> StagingFingerprint` (read-only `load_meta` + `COUNT(*)`/`SUM(amount)` over `stg_pos_transactions`, data-model.md `StagingFingerprint.row_count`, `StagingFingerprint.amount_sum`) in `src/reconagent/executor/fingerprint.py`
- [X] T025 [US1] Implement `proposal_sha256(proposal)`, `attach_fingerprint(store, record, warehouse_reader)`, `approve(store, run_id, source, now)` and `reject(store, run_id, reason, now)` in `src/reconagent/executor/approval.py`, using `RunStore.transition` and recording an `approval` `StepRecord` (data-model.md `ApprovalDecision.source`, `ApprovalDecision.proposal_sha256`, `ApprovalDecision.reason`) (depends on T019, T024)
- [X] T026 [P] [US1] Implement the single shared worker (`ThreadPoolExecutor(max_workers=1)`, `submit(fn) -> Future`, exceptions logged with context and never swallowed) in `src/reconagent/demo/worker.py`
- [X] T027 [US1] Implement `DemoService` (`inject`, `start`, `decide` accepting only `source="ui"`, `view(run_id)` returning the run, steps, and the truth label only for `LABEL_VISIBLE_STATUSES`) in `src/reconagent/demo/service.py`; `start` creates the `run_id`, submits `start_run(..., origin="demo")` to the worker, then calls `attach_fingerprint` on `awaiting_approval` (depends on T020, T021, T023, T025, T026)
- [X] T028 [US1] Make `recon run start` call `attach_fingerprint` when the run ends in `awaiting_approval`, add `recon run reject <run_id> [--reason]` (recorded with `source="cli"`) per contracts/cli.md, and show `approval`, `execution`, and `report` in `recon run show/list` (FR-034), in `src/reconagent/cli/run.py`; extend `tests/integration/test_cli_run.py`
- [X] T029 [P] [US1] Implement render-only components `app/components/timeline.py` (steps, status, duration, model, retry/fallback) and `app/components/results.py` (discrepancy table from `DiffResult`, cause and confidence, hypotheses labelled "Penjelasan agen", evidence SQL, fix SQL, dry-run, estimated rows, trace link or "Jejak eksekusi belum tersedia")
- [X] T030 [US1] Implement `app/streamlit_app.py`: build `DemoService` via `st.cache_resource`, show a configuration-error page listing only missing variable names, read and write `?run=`, poll with `@st.fragment(run_every=2)` while the run is not terminal, show the "data belum dimuat" message when the warehouse is empty or missing, wire the inject/run/approve/reject buttons with the enable rules and messages of contracts/ui.md (depends on T022, T027, T029)

**Checkpoint**: US1 bisa didemokan lokal sampai `approved`/`rejected`.

---

## Phase 4: User Story 2 - Eksekusi koreksi tersetujui ke staging dan rekonsiliasi ulang (Priority: P1)

**Goal**: run `approved` dieksekusi tepat sekali hanya ke `stg_pos_transactions`,
`fact_sales_daily` dibangun ulang, lalu rekonsiliasi ulang menghasilkan
`resolved`/`unresolved`/`execution_failed`.

**Independent Test**: di DuckDB, setujui run untuk keenam anomali dan satu pasangan anomali:
semuanya `resolved` dengan 0 selisih dan data sumber tidak berubah. Seluruh uji negatif ditolak
tanpa menulis apa pun.

### Tests for User Story 2 (TDD: tulis dulu, pastikan FAIL) ⚠️

- [X] T031 [P] [US2] Write unit tests for action application in `tests/unit/test_executor_apply.py`: `staging_ctas` re-validates then calls `execute_ctas`; `backfill_batch` re-validates the SELECT, requires a `transaction_id` column, drops IDs already in staging, builds rows with `transform.to_staging`, and calls `append_rows`; any non-staging target or non-allowed statement raises before any write
- [X] T032 [P] [US2] Write integration tests for the happy path in `tests/integration/test_executor_flow.py`: all 6 single anomalies and one pair (e.g. `failed_batch` + `outlet_mapping`) reach `resolved` with `after_diff.totals.discrepancy_count == 0`; a deliberately partial proposal reaches `unresolved` with the remaining cells stored; `executor` and `rereconcile` steps are recorded; `pos.*` checksum is unchanged
- [X] T033 [P] [US2] Write guardrail negative tests in `tests/integration/test_executor_guardrails.py` (SC-003): execution refused for `awaiting_approval`, `rejected`, and other terminal runs; tampered `fix_proposal` after approval → `execution_failed`; stale fingerprint after reset → `execution_failed` with "data berubah sejak verifikasi"; two concurrent `execute_run` calls apply the fix once; a warehouse error mid-way → `execution_failed` with message; 0 rows changed in source and non-staging tables in every case
- [X] T034 [P] [US2] Extend `tests/architecture/test_agent_isolation.py`: modules under `src/reconagent/agents/` never import `reconagent.executor`, `WarehouseWriter`, `BigQueryWriter`, or `append_rows`; `src/reconagent/agents/` and `src/reconagent/reporter/` never import a writer, and warehouse writers are constructed only in `src/reconagent/cli/context.py` (the executor and demo dependency factories), never inside `agents/`

### Implementation for User Story 2

- [X] T035 [US2] Implement `apply_actions(proposal, source_reader, warehouse_writer, dataset) -> tuple[AppliedAction, ...]` in `src/reconagent/executor/apply.py` (research.md R3; data-model.md `AppliedAction.rows_written`, `AppliedAction.sql_sha256`) (depends on T031)
- [X] T036 [US2] Implement `execute_run(deps, run_id) -> RunRecord` in `src/reconagent/executor/service.py`: claim `approved → executing` via `transition` first, then verify `proposal_sha256` and fingerprint (every failure ends `executing → execution_failed`), apply actions, rebuild with `pipeline.load.FACT_SQL`, re-run `profiler.profile` + `diff.run_diff` with read credentials, and finish as `resolved`/`unresolved`/`execution_failed` (data-model.md `ExecutionRecord.status`, `ExecutionRecord.before_totals`, `ExecutionRecord.after_diff`, `ExecutionRecord.failure_reason`); emit `executor`/`rereconcile` steps and tracer spans on the run's trace via `Tracer.resume_trace` (depends on T032, T033, T035)
- [X] T037 [US2] Add `ExecutorDependencies` (source reader, warehouse reader, warehouse writer, store, tracer, dataset) and its factory, the only place a warehouse writer is built for corrections, in `src/reconagent/cli/context.py` (depends on T036)
- [X] T038 [US2] Wire approval to execution: `DemoService.decide("approve")` submits `execute_run` to the worker, and `recon run approve <run_id> [--no-report]` approves with `source="cli"` then executes per contracts/cli.md, in `src/reconagent/demo/service.py` and `src/reconagent/cli/run.py`; extend `tests/integration/test_cli_run.py` (depends on T037)
- [X] T039 [US2] Add `app/components/execution.py` (before vs after discrepancies, applied actions, final status, `execution_failed` and stale-data messages from contracts/ui.md row 7) and render it in `app/streamlit_app.py`; extend `tests/ui/test_streamlit_app.py`

**Checkpoint**: alur inti "setujui → selisih nol" berfungsi lokal (puncak demo).

---

## Phase 5: User Story 4 - Live demo publik yang aman dari habisnya kuota (Priority: P1)

**Goal**: demo publik tanpa login dengan kunci satu operasi, kuota run per jam, reset, putar ulang
rekaman, trace publik, dan deploy ke Hugging Face Space.

**Independent Test**: dua permintaan bersamaan hanya menjalankan satu, permintaan di atas kuota
ditolak dengan waktu coba lagi, reset mengembalikan selisih ke 0, putar ulang tampil tanpa layanan
model, dan container Docker berjalan lokal di port 7860.

### Tests for User Story 4 (TDD: tulis dulu, pastikan FAIL) ⚠️

- [X] T040 [P] [US4] Write unit tests for lock and quota in `tests/unit/test_demo_quota_lock.py`: `MemoryDemoLock` acquire/release/expiry, a second holder refused until `expires_at`, and `DemoQuota.retry_after` = oldest run in window + 1 hour
- [X] T041 [P] [US4] Write integration tests in `tests/integration/test_demo_locking.py`: concurrent inject/start/approve/reset → one runs, others get `DemoBusyError` with operation and expiry; the lock is released after success and after an exception; quota exceeded → `QuotaExceededError`; reset → clean data and `diff` shows 0 discrepancies
- [X] T042 [P] [US4] Write tests for replay in `tests/unit/test_replay.py` and `tests/contract/test_replay_schema.py`: valid files load, invalid or non-`resolved`/`unresolved` files are rejected at startup, loading performs no LLM or database call, loading and rendering one replay finishes in under 10 seconds (SC-007), and exported files validate against `contracts/replay-run.schema.json`
- [X] T043 [P] [US4] Extend `tests/ui/test_streamlit_app.py` for the busy message, quota message, Reset and Replay buttons, replay banner, and cold-start note (contracts/ui.md rows 10 and Pesan wajib)
- [X] T044 [P] [US4] Extend `tests/unit/test_tracing.py`: traces of `origin` `demo`/`bench` are created with `public=True`, the URL uses `{host}/project/{project_id}/traces/{trace_id}` when `RECON_LANGFUSE_PROJECT_ID` is set, and the Phase 2 format remains otherwise (research.md R10)

### Implementation for User Story 4

- [X] T045 [P] [US4] Add `DemoLock` and `DemoQuota` to `src/reconagent/domain/demo.py` implementing data-model.md `DemoLock.operation`, `DemoLock.expires_at`, `DemoQuota.limit`, `DemoQuota.used`, `DemoQuota.retry_after`
- [X] T046 [US4] Implement `PostgresDemoLock` (conditional `UPDATE ... WHERE id = 1 AND (holder IS NULL OR expires_at < now()) RETURNING`) and `MemoryDemoLock` with `acquire`, `release`, `status`, `force_release` in `src/reconagent/adapters/demo_lock.py` (depends on T040, T045)
- [X] T047 [US4] Integrate lock, quota, and `reset()` (clean `load_scenario` per research.md R6) into `DemoService`, releasing the lock in the worker's `finally`, in `src/reconagent/demo/service.py` (depends on T041, T046)
- [X] T048 [US4] Write tests and implement `sweep_orphaned_runs(store, now)` in `src/reconagent/demo/service.py` and `tests/integration/test_demo_locking.py`: runs still `running` past `max_run_seconds` + `demo_lock_seconds` become `failed`, runs still `approved` or `executing` past the same window are claimed through `transition` and become `execution_failed`, both with "proses terhenti; jalankan ulang"; called on app start and before each lock acquire (spec Edge Case "Run aktif menggantung") (depends on T047)
- [X] T049 [P] [US4] Implement `load_replays(directory) -> tuple[ReplayRun, ...]` with schema validation in `src/reconagent/demo/replay.py` implementing data-model.md `ReplayRun.schema_version`, `ReplayRun.exported_at`, `ReplayRun.run` (depends on T042)
- [X] T050 [US4] Add `recon run export <run_id> --out` (only `resolved`/`unresolved`, refuses content matching `Settings.secrets()`) in `src/reconagent/cli/run.py`, and `recon demo reset` / `recon demo unlock` in new `src/reconagent/cli/demo.py` registered in `src/reconagent/cli/main.py` (depends on T047, T049)
- [X] T051 [US4] Implement public traces and the project-scoped URL in `src/reconagent/adapters/langfuse_tracer.py`, passing `origin` from `start_run` (depends on T044)
- [X] T052 [US4] Wire Reset, Replay, busy and quota states, and the cold-start note into `app/streamlit_app.py` (depends on T043, T047, T049)
- [X] T053 [P] [US4] Create `Dockerfile` (`python:3.12-slim`, `uv sync --frozen --no-dev`, non-root UID 1000, `EXPOSE 7860`, `streamlit run app/streamlit_app.py --server.port 7860 --server.address 0.0.0.0`) and `.dockerignore` excluding `.env*`, `out/`, `bench/`, `.venv/`, tests, and agent folders
- [X] T054 [P] [US4] Create `deploy/space-README.md` (front matter `sdk: docker`, `app_port: 7860`, short description, link to the GitHub repo) and `.github/workflows/deploy-space.yml` (`workflow_dispatch` only, uploads `Dockerfile`, `pyproject.toml`, `uv.lock`, `src/`, `app/`, and the Space README with `uvx --from huggingface_hub hf upload` using `secrets.HF_TOKEN`; never prints secrets)

**Checkpoint**: demo siap di-deploy ke Space dan aman dipakai bersama.

---

## Phase 6: User Story 5 - Benchmark resmi yang dapat diulang (Priority: P1)

**Goal**: `make bench` menjalankan 30 skenario anomali dan 5 run bersih sampai eksekusi, lalu
menulis `bench/results.json` secara jujur. README diisi dari file itu.

**Independent Test**: dengan DuckDB + `FakeLLMClient` untuk 1 seed, benchmark menghasilkan 7
skenario yang valid terhadap skema. `--resume` melewati skenario yang sudah selesai, satu skenario
yang dipaksa gagal tetap tercatat, dan tabel README sama dengan render file.

### Tests for User Story 5 (TDD: tulis dulu, pastikan FAIL) ⚠️

- [X] T055 [P] [US5] Write contract test validating `BenchResults` output against `specs/003-ui-executor-deploy/contracts/bench-results.schema.json` in `tests/contract/test_bench_results_schema.py`
- [X] T056 [P] [US5] Write unit tests for summary math and Markdown rendering in `tests/unit/test_bench_report.py`: detected/diagnosis/resolved/false-alarm counts, average calls and tokens, median duration, `recovered_from_error`, the `failed_or_errored` list, and targets labelled "target"
- [X] T057 [P] [US5] Write integration tests in `tests/integration/test_bench_runner.py`: 1 seed yields 7 scenarios with auto-approval recorded as `bench_auto`; a forced failure is recorded and the run continues; `--resume` skips existing `scenario_key`s; the file is written atomically after every scenario; Reporter is skipped by default
- [X] T058 [P] [US5] Write architecture test `tests/architecture/test_bench_auto_only.py`: the literal `bench_auto` appears only in `src/reconagent/bench/` and `src/reconagent/domain/`
- [X] T059 [P] [US5] Write `tests/contract/test_readme_bench.py`: when `bench/results.json` exists, the README block between `<!-- bench:start -->` and `<!-- bench:end -->` equals `render_markdown(results)`; skip with a clear reason otherwise

### Implementation for User Story 5

- [X] T060 [P] [US5] Create `src/reconagent/domain/bench.py` implementing data-model.md `BenchScenarioResult.detected`, `BenchScenarioResult.execution_status`, `BenchScenarioResult.remaining_discrepancies`, `BenchScenarioResult.remaining_amount_delta`, `BenchScenarioResult.resolved`, `BenchScenarioResult.recovered_from_error`, `BenchScenarioResult.scenario_key`, `BenchSummary.anomaly_total`, `BenchSummary.detected`, `BenchSummary.diagnosis_correct`, `BenchSummary.resolved`, `BenchSummary.clean_total`, `BenchSummary.false_alarms`, `BenchSummary.avg_llm_calls`, `BenchSummary.avg_tokens`, `BenchSummary.median_duration_seconds`, `BenchSummary.error_runs`, `BenchSummary.recovered_runs`, `BenchSummary.failed_or_errored`, and `BenchResults.schema_version`, `BenchResults.generated_at`, `BenchResults.git_commit`, `BenchResults.models`, `BenchResults.seeds`, `BenchResults.targets`, `BenchResults.summary`, `BenchResults.scenarios`
- [X] T061 [US5] Implement `run_bench(...)` in `src/reconagent/bench/runner.py`, reusing the scenario loop pattern from `gate/agent_runner.py`: load scenario → `start_run(origin="bench")` → `attach_fingerprint` → `approve(source="bench_auto")` → `execute_run` → record; atomic write (`os.replace`) after each scenario; resume by `scenario_key` (depends on T055, T057, T058, T060)
- [X] T062 [US5] Implement `summarize(scenarios) -> BenchSummary` and `render_markdown(results) -> str` in `src/reconagent/bench/report.py` (depends on T056, T060)
- [X] T063 [US5] Add `recon bench` and `recon bench report` per contracts/cli.md in new `src/reconagent/cli/bench.py`, register it in `src/reconagent/cli/main.py`, and add the `bench` target (`--resume`) to `Makefile` (depends on T061, T062)
- [X] T064 [P] [US5] Add the 1-seed DuckDB bench mini step (`uv run pytest tests/integration/test_bench_runner.py --no-cov`) and the UI tests to `.github/workflows/ci.yml`

**Checkpoint**: angka publik punya satu sumber yang bisa diulang.

---

## Phase 7: User Story 3 - Tiket GitHub Issue otomatis dari Reporter (Priority: P2)

**Goal**: setiap run `resolved`/`unresolved` mendapat tepat satu issue dengan isi sesuai
contracts/issue-body.md. Kegagalan hanya dicatat sebagai peringatan.

**Independent Test**: dengan `FakeGitHub`, eksekusi satu run menghasilkan satu issue berisi semua
bagian dan angka yang sama dengan `DiffResult`. Percobaan ulang tidak membuat duplikat, dan
kegagalan API tidak mengubah status koreksi.

### Tests for User Story 3 (TDD: tulis dulu, pastikan FAIL) ⚠️

- [X] T065 [P] [US3] Write snapshot tests for `render_issue` in `tests/unit/test_issue_render.py`: all sections from contracts/issue-body.md, run marker present, numbers equal `before_totals`/`after_diff`, model text escaped (`<`, `>`, `@`), secrets redacted, title ≤ 120 characters, body ≤ 60,000 characters with truncated SQL note
- [X] T066 [P] [US3] Write tests for the GitHub client and Reporter in `tests/integration/test_reporter.py` using `FakeGitHub`: creates one labelled issue and stores `ReportTicket` as `created`; a retry finds the marker instead of creating a duplicate; HTTP 4xx/5xx or timeout → `report.status="failed"` with the run status unchanged; skipped when not configured or disabled

### Implementation for User Story 3

- [X] T067 [P] [US3] Implement `GitHubIssues` (`create_issue`, `find_by_marker`; token in the `Authorization` header only, 10 s timeout, errors redacted) in `src/reconagent/adapters/github_issues.py`
- [X] T068 [P] [US3] Implement `render_issue(run) -> IssueDraft` per contracts/issue-body.md in `src/reconagent/reporter/render.py` (depends on T065)
- [X] T069 [US3] Implement `report_run(deps, run_id) -> RunRecord` (claim `pending`, search marker, create, store data-model.md `ReportTicket.status`, `ReportTicket.issue_number`, `ReportTicket.issue_url`, `ReportTicket.attempts`, `ReportTicket.error_message`; `reporter` step and span) in `src/reconagent/reporter/service.py` (depends on T066, T067, T068)
- [X] T070 [US3] Call `report_run` after `execute_run` in `DemoService` and in `recon run approve` (unless `--no-report`), add `recon run report <run_id>`, and honour `recon bench --with-reporter`, in `src/reconagent/demo/service.py`, `src/reconagent/cli/run.py`, and `src/reconagent/bench/runner.py` (depends on T069)
- [X] T071 [US3] Render the ticket section (issue link or "tiket gagal dibuat", contracts/ui.md row 8) in `app/components/execution.py` and extend `tests/ui/test_streamlit_app.py`

**Checkpoint**: cerita "deteksi → koreksi → tindak lanjut" lengkap.

---

## Phase 8: User Story 6 - Demo tetap hidup selama penjurian (Priority: P3)

**Goal**: pemeriksaan terjadwal membangunkan Space dan memastikan aplikasi serta data sehat sampai
8 Januari 2027.

**Independent Test**: `recon health --json` melaporkan `healthy: true` saat semua tersedia, dan
gagal dengan nama komponen saat tabel warehouse dihapus atau Postgres tidak terjangkau.

- [X] T072 [P] [US6] Write unit tests for health checks in `tests/unit/test_health.py`: each check (config, Postgres read, `stg_pos_transactions` and `fact_sales_daily` exist with rows > 0, demo lock not stuck past expiry) reports `ok`/`detail` without secrets, and any failure makes `healthy` false
- [X] T073 [US6] Implement `run_health_checks(settings) -> HealthReport` in `src/reconagent/health.py` and `recon health` (exit `1` when unhealthy) in new `src/reconagent/cli/health.py` registered in `src/reconagent/cli/main.py` (depends on T072)
- [X] T074 [P] [US6] Create `.github/workflows/keepalive.yml` (cron every 6 hours + `workflow_dispatch`; wake the Space URL, poll `/_stcore/health` with retries up to 5 minutes, then `uv run recon --json health` using GitHub Secrets; `permissions: contents: read`)
- [X] T075 [P] [US6] Write `docs/runbook.md`: reload data after sandbox expiry, `recon demo reset`/`unlock`, redeploy the Space, rotate the GitHub token, and what to do when the Gemini quota is exhausted

**Checkpoint**: demo terpantau selama periode penjurian.

---

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T076 [P] Add opt-in live tests (`@pytest.mark.live`): approve and execute one `duplicate` and one `failed_batch` run against real Neon/BigQuery, assert `resolved` and an unchanged source checksum, in `tests/live/test_live_executor.py`
- [X] T077 Run a security review (agent **security-reviewer**) over `src/reconagent/executor/`, `src/reconagent/reporter/`, `src/reconagent/adapters/github_issues.py`, `src/reconagent/config.py`, `src/reconagent/demo/`, and `app/`; fix every CRITICAL/HIGH finding before deploy
- [X] T078 [P] Update `README.md`: Phase 3 status, live demo link and cold-start note, the demo flow, new commands, new env vars, the `<!-- bench:start -->`/`<!-- bench:end -->` block, and Credits (Streamlit, httpx, Hugging Face Spaces, GitHub REST API)
- [X] T079 Deploy to the live host (operator; quickstart.md §5; hosting moved from the Hugging Face Space to Streamlit Community Cloud, see constitution v1.2.2 and the Render card requirement): set Secrets, walk the full flow from a private browser window without login, and record the flow time against SC-001 (< 3 minutes) in `docs/runbook.md`
- [ ] T080 Export one real `resolved` run to `app/replay/demo-<cause>.json` with `recon run export`, redeploy, and confirm replay works with the Gemini key removed (operator)
- [ ] T081 Run `make bench` against real services (operator), paste `recon bench report` output into `README.md`, and write a short honest analysis of every failed scenario (Prinsip V); confirm `tests/contract/test_readme_bench.py` passes
- [ ] T082 Compute the healthy-check ratio for 29 Dec 2026–8 Jan 2027 from the keepalive workflow history (`gh run list --workflow keepalive.yml --json conclusion`) and record it in `README.md` (SC-006)
- [ ] T083 Run the full verification suite (`uv run ruff check .`, `uv run pytest`, quickstart.md §1–§4) and confirm ≥ 80% coverage, 0 lint errors, and the 29 Dec gate in quickstart.md §6

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: mulai langsung.
- **Phase 2 (Foundational)**: bergantung pada Phase 1 dan **memblokir** semua user story.
- **Phase 3 (US1, MVP)**: bergantung pada Phase 2.
- **Phase 4 (US2, Executor)**: bergantung pada Phase 2 dan `executor/approval.py` + `fingerprint.py`
  dari US1 (T024, T025). Tes Executor tidak butuh UI, jadi T031–T036 bisa dimulai begitu T025
  selesai.
- **Phase 5 (US4, Live demo)**: bergantung pada US1 (`DemoService`, halaman) dan US2 (approve →
  execute) agar demo yang di-deploy lengkap.
- **Phase 6 (US5, Benchmark)**: bergantung pada US2 (`execute_run`). Tidak bergantung pada UI dan
  bisa berjalan paralel dengan US4.
- **Phase 7 (US3, Reporter)**: bergantung pada US2. Render dan klien (T065–T068) bisa dikerjakan
  paralel kapan saja setelah Phase 2.
- **Phase 8 (US6, Keepalive)**: bergantung pada deploy dari US4.
- **Phase 9 (Polish)**: bergantung pada semua story yang ditargetkan. T079–T082 dikerjakan
  operator dengan layanan nyata.

### Kontingensi (constitution & spec Assumptions)

Bila 27 Desember terancam meleset, potong dengan urutan: **US3** (Reporter), lalu **US6**
(keepalive), lalu putar ulang (T042, T049, T080). US1, US2, US4 (tanpa replay), dan US5 tidak
dipotong.

### Parallel Opportunities

```bash
# Phase 2: model, DDL, dan port paralel
T005 (errors.py) | T006 (test_config.py) | T008 (test_phase3_domain.py) | T009 (domain/execution.py)
T011 (postgres.sql) | T012 (ports.py) | T017 (run-result schema)

# Phase 3 (US1): semua tes TDD paralel, lalu komponen tanpa ketergantungan
T019 | T020 | T021 | T022      lalu   T023 | T024 | T026 | T029

# Phase 4 (US2): tes paralel
T031 (test_executor_apply.py) | T032 (test_executor_flow.py) | T033 (test_executor_guardrails.py) | T034 (architecture)

# Setelah US2: US4 dan US5 paralel oleh dua pengembang/agen
US4: T040–T054                US5: T055–T064

# US3: render & klien paralel sejak Phase 2
T065 | T066 | T067 | T068
```

## Implementation Strategy

### MVP First (Phase 1 + 2 + US1 + US2)

1. Selesaikan Setup dan Foundational.
2. Selesaikan US1 (halaman demo sampai keputusan), lalu US2 (eksekusi sampai selisih nol).
3. **STOP dan validasi**: `uv run pytest` hijau dan quickstart.md §2–§3 berhasil lokal.

US1 saja sudah bisa didemokan sampai `approved`, tetapi nilai demo baru utuh setelah US2, jadi
keduanya membentuk MVP.

### Incremental Delivery

1. **US4**: kunci, kuota, reset, putar ulang, Docker, deploy, lalu cek URL publik.
2. **US5**: `make bench` dan tabel README (bisa paralel dengan US4).
3. **US3**: Reporter dan GitHub Issue.
4. **US6**: `recon health` dan keepalive.
5. **Polish**: review keamanan, live test, deploy final, benchmark nyata, README. Semua sebelum
   fitur beku 27 Des; 28–29 Des hanya untuk stabilisasi dan gerbang.
