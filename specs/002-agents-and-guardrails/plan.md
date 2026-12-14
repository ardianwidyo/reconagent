# Implementation Plan: Agen Rekonsiliasi dan Guardrail (Fase 2)

**Branch**: `002-agents-and-guardrails` (dikerjakan di `main`; ekstensi git Spec Kit tidak dipasang) |
**Date**: 2026-12-11 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-agents-and-guardrails/spec.md`

## Summary

Membangun lapisan multi-agen dan guardrail keamanan ReconAgent di atas fondasi data Fase 1:
orkestrasi **LangGraph** (`profiler_diff` → `root_cause` → `fix_proposer` → `verifier` dengan loop
maksimal 2 kali), pemanggilan **Gemini API** (`google-genai`) yang tahan error (validasi skema
Pydantic dengan 2x retry, *exponential backoff* untuk 429/timeout, model cadangan lebih ringan, dan
batas anggaran per run), validasi SQL ketat (`sqlglot` read-only untuk investigasi, staging-only
CTAS / `backfill_batch` untuk usulan koreksi + *dry-run* batas byte), simulasi Verifier
deterministik tanpa mutasi data, persistensi status/resume di Postgres (`recon.runs`,
`recon.steps`, `recon.findings`), serta tracing **Langfuse** per `run_id`.

Semuanya dijalankan lokal lewat CLI `recon run` dan `recon gate-agents` hingga status akhir
`awaiting_approval` (atau `clean`, `needs_manual_investigation`, `budget_exceeded`, `failed`),
tanpa mengubah satu baris pun data sumber maupun warehouse.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**:
- Dari Fase 1: Typer, Pydantic v2 + pydantic-settings, psycopg 3, google-cloud-bigquery, sqlglot.
- Baru di Fase 2 (sesuai stack baku constitution): `langgraph>=0.3`, `google-genai>=1.0`,
  `langfuse>=2.50`.
- Dev: pytest, pytest-cov, duckdb, jsonschema, ruff.

**Storage**:
- Neon Postgres free: schema `pos` (baca-saja bagi agen), `truth` (terisolasi, tak terbaca agen),
  dan schema baru `recon` (`runs`, `steps`, `findings` untuk persistensi orkestrator).
- BigQuery sandbox dataset `recon_wh` (baca-saja + dry-run bagi agen).

**Testing**: pytest; lapis unit (SQL guard, budget, retry/fallback, schema retry, simulasi
Verifier) / integration (LangGraph penuh dengan `FakeLLMClient` + DuckDB untuk 6 anomali + bersih
+ multi-anomali + loop Verifier + resume) / contract (`run-result.schema.json`) / architecture
(anti-intip `truth` & anti-tulis di `agents/`) / live (marker `live`); `--cov-fail-under=80`.

**Target Platform**: CLI lintas platform (Windows pengembangan, Linux CI & container Fase 3).

**Project Type**: Single project, library + CLI (`recon`).

**Performance Goals**: median run end-to-end lokal < 2 menit pada kondisi layanan normal (SC-007);
batas default per run: 15 panggilan LLM, 50.000 token, 180 detik.

**Constraints**: biaya Rp0 (Gemini AI Studio free tier, Neon free, BigQuery sandbox tanpa DML,
Langfuse Hobby); agen 100% hanya-baca (0 baris termutasi di Fase 2); semua angka selisih dan
simulasi pascakoreksi dihitung secara deterministik oleh kode; tidak ada secret di log/trace.

**Scale/Scope**: 6 jenis anomali (sendiri maupun berpasangan) + data bersih; evaluasi gerbang
30 skenario anomali (6 × 5 seed) + 5 skenario bersih.

Tidak ada item NEEDS CLARIFICATION tersisa; seluruh keputusan teknis diselesaikan di
[research.md](research.md) R1–R9.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Prinsip | Status | Bukti di desain |
| --- | --- | --- |
| I. Agen hanya-baca, tulis lewat gerbang manusia | ✅ Lolos (Constitution v1.1.0) | Seluruh agen hanya menerima `SourceReader` (`recon_reader`, read-only) dan `WarehouseReader` (SA baca); run berhenti di `awaiting_approval` tanpa eksekusi tulis. `sql_guard` menegakkan `SELECT`-only untuk investigasi dan staging-only `CREATE OR REPLACE TABLE {dataset}.stg_pos_transactions AS SELECT ...` (plus `backfill_batch` `SELECT` sumber) sesuai Constitution v1.1.0 untuk kompatibilitas BigQuery sandbox tanpa DML (R4, R5). |
| II. Angka deterministik, LLM hanya menalar | ✅ Lolos | Selisih berasal dari Profiler/Diff Fase 1; Verifier mengeksekusi ulang query bukti dan menyimulasikan agregat pascakoreksi terhadap `Profile.source` dengan `diff.compare` deterministik (R6). |
| III. Kontrak terstruktur dan ketahanan error | ✅ Lolos | Model Pydantic frozen; validasi skema retry maks 2x dengan umpan balik error; 429/timeout *exponential backoff* + fallback ke `gemini-2.5-flash-lite`; batas anggaran (`budget_exceeded`); loop Verifier maks 2x (`needs_manual_investigation`); persistensi & resume di `recon.*` (R2, R3, R7). |
| IV. Observability di setiap run | ✅ Lolos | Satu trace Langfuse per `run_id` mencakup prompt, tool/query, token, latensi, retry, fallback, dan `trace_url`; redaksi secret mencakup `gemini_api_key` dan `langfuse_secret_key` (R8). |
| V. Bukti jujur dan dapat direproduksi | ✅ Lolos | Data sintetis seed tetap; `recon gate-agents` mencatat semua skenario termasuk yang gagal apa adanya; agen tetap tidak bisa membaca schema `truth`. |
| VI. Test-first, cakupan ≥ 80% | ✅ Lolos | TDD; `FakeLLMClient` + DuckDB + `RecordingTracer` menjamin tes unit/integrasi deterministik tanpa jaringan; tes negatif guardrail (query tulis, target non-staging, batas byte) dan tes arsitektur anti-intip. |
| VII. Sederhana, gratis, sesuai aturan lomba | ✅ Lolos | Hanya 3 dependency baru sesuai stack baku (`langgraph`, `google-genai`, `langfuse`), semuanya Rp0; Protocol tipis tanpa wrapper berlebih; model immutable; batas ukuran fungsi/file dijaga; Credits README diperbarui. |
| Batasan Teknologi dan Keamanan | ✅ Lolos | Stack baku terpenuhi; validasi env wajib saat start; kredensial baca/tulis terpisah; semua input/output LLM divalidasi di batas sistem. |

**Re-check setelah Phase 1 design**: ✅ tetap konsisten. Temuan desain yang diselesaikan pada Phase
0–1:
1. Anomali `failed_batch` menghapus seluruh baris satu batch dari warehouse sehingga tidak bisa
   dipulihkan hanya lewat query warehouse; ditangani bersih oleh `FixKind = "backfill_batch"` +
   simulasi Verifier baca-saja (R4, R6).
2. `WarehouseReader` diperluas dengan metode `dry_run(sql) -> int` agar Fix Proposer dan Verifier
   bisa menguji biaya pindaian tanpa menarik data (R9).

## Project Structure

### Documentation (this feature)

```text
specs/002-agents-and-guardrails/
├── plan.md                         # File ini
├── research.md                     # Keputusan teknis R1–R9
├── data-model.md                   # Model Pydantic, state machine, DDL schema recon
├── quickstart.md                   # Panduan validasi offline & live lokal
├── contracts/
│   ├── cli.md                      # Kontrak perintah `recon run` & `recon gate-agents`
│   └── run-result.schema.json      # Kontrak JSON output RunRecord (untuk CLI & Fase 3)
├── checklists/
│   └── requirements.md
└── tasks.md                        # Dibuat oleh /speckit-tasks
```

### Source Code (penambahan & perubahan di `src/reconagent/`)

```text
src/reconagent/
├── config.py                       # + env Gemini, Langfuse, RunBudget; perluas secrets()
├── errors.py                       # + BudgetExceededError, AgentOutputError, LLMError, RunStateError
├── domain/
│   ├── agents.py                   # RootCauseFinding, FixProposal, VerificationVerdict, Budget*
│   └── runs.py                     # RunRecord, StepRecord, AgentGateReport
├── adapters/
│   ├── ports.py                    # + WarehouseReader.dry_run, LLMClient, RunStore, Tracer protocols
│   ├── sql_guard.py                # + window/tz functions di validate_select; + validate_fix_sql
│   ├── bigquery.py                 # + BigQueryReader.dry_run
│   ├── duckdb_backend.py           # + DuckDBWarehouseReader.dry_run
│   ├── ddl/postgres.sql            # + schema recon (runs, steps, findings)
│   ├── run_store.py                # PostgresRunStore + MemoryRunStore (untuk tes)
│   ├── gemini.py                   # GeminiLLMClient (google-genai)
│   └── langfuse_tracer.py          # LangfuseTracer + NoopTracer
├── agents/
│   ├── __init__.py
│   ├── budget.py                   # RunBudget tracker (calls, tokens, elapsed)
│   ├── llm.py                      # ResilientLLMRunner (budget, backoff, fallback, schema retry)
│   ├── prompts.py                  # Prompt terstruktur untuk Root Cause & Fix Proposer
│   ├── root_cause.py               # Node Root Cause Agent (read-only query loop)
│   ├── fix_proposer.py             # Node Fix Proposer (staging_ctas / backfill_batch + dry-run)
│   ├── verifier.py                 # Node Verifier (re-run bukti + simulasi nol-selisih)
│   ├── graph.py                    # LangGraph StateGraph + checkpoint/resume per langkah
│   └── service.py                  # Facade start_run / resume_run / get_run / list_runs
├── gate/
│   └── agent_runner.py             # Evaluasi gerbang Fase 2 (30 anomali + 5 bersih)
└── cli/
    ├── main.py                     # + subcommand `run` & command `gate-agents`
    └── run.py                      # Implementasi CLI `recon run start/resume/show/list` & `gate-agents`
```

### Tests (penambahan di `tests/`)

```text
tests/
├── unit/
│   ├── test_sql_guard_fix.py       # Guardrail negatif: write SQL, non-staging, DDL, byte cap
│   ├── test_budget.py              # Batas calls, tokens, duration -> BudgetExceededError
│   ├── test_resilient_llm.py       # Schema retry (max 2x), 429/timeout backoff, fallback model
│   ├── test_verifier_sim.py        # Simulasi staging_ctas, backfill_batch, multi-anomali
│   └── test_run_store.py           # Persistensi & validasi status terminal saat resume
├── integration/
│   ├── fake_llm.py                 # FakeLLMClient & RecordingTracer deterministik
│   ├── test_agent_graph.py         # End-to-end 6 anomali + bersih + multi-anomali (DuckDB)
│   ├── test_verifier_loop.py       # Loop Verifier -> Root Cause (lolos & eskalasi 2x)
│   ├── test_run_resume.py          # Interupsi tengah run + resume tanpa ulang langkah selesai
│   └── test_cli_run.py             # CLI `recon run` & `recon gate-agents`
├── contract/
│   └── test_run_result_schema.py   # Validasi RunRecord terhadap run-result.schema.json
├── architecture/
│   └── test_agent_isolation.py     # Pastikan `agents/` tidak mengakses `truth` atau writer
└── live/
    └── test_live_agents.py         # Marker `live`: 1 run bersih + 1 run anomali ke layanan nyata
```

**Structure Decision**: Mempertahankan pola single-package bersih dari Fase 1 (`domain` → `adapters`
→ `agents` → `cli`) dengan pemisahan ketat antara kode deterministik dan adaptor eksternal lewat
Protocol di `adapters/ports.py`.

## Complexity Tracking

| Item | Alasan Diperlukan | Alternatif Lebih Sederhana yang Ditolak |
| --- | --- | --- |
| Amandemen Prinsip I: `staging_ctas` (`CREATE OR REPLACE TABLE ... AS SELECT`) + `backfill_batch` menggantikan DML `INSERT`/`DELETE`/`MERGE` | BigQuery sandbox menolak DML (`billingNotEnabled`) dan SA baca-saja tidak bisa dry-run DML; `failed_batch` kehilangan baris di warehouse sehingga butuh backfill baca-saja dari sumber. | Mengaktifkan billing GCP (butuh kartu kredit, melanggar target Rp0 Prinsip VII) atau meninggalkan `failed_batch` tanpa perbaikan (melanggar target 6/6 anomali). |
| `RunStore` relasional (`recon.runs`, `recon.steps`, `recon.findings`) terpisah dari LangGraph checkpointer biner | CLI `recon run show/list`, resume deterministik, dan UI linimasa Streamlit Fase 3 membutuhkan data status & temuan yang mudah dibaca dan di-query langsung. | Checkpointer biner LangGraph saja (buram untuk UI dan inspeksi juri). |
