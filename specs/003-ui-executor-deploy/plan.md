# Implementation Plan: UI Persetujuan, Executor, Reporter, dan Live Demo (Fase 3)

**Branch**: `003-ui-executor-deploy` (dikerjakan di `main`; ekstensi git Spec Kit tidak dipasang) |
**Date**: 2026-12-14 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-ui-executor-deploy/spec.md`

## Summary

Fase 3 menutup siklus ReconAgent setelah status `awaiting_approval` dari Fase 2. Isinya:

- halaman demo **Streamlit** yang menjalankan operasi panjang di satu worker thread dan menampilkan
  linimasa dengan membaca `RunStore` secara berkala;
- **Executor** deterministik yang hanya menulis setelah persetujuan manusia, memakai
  compare-and-set status di Postgres, sidik koreksi, dan sidik staging. Executor menulis lewat CTAS
  atau *load job append* ke `stg_pos_transactions`, membangun ulang `fact_sales_daily` dengan SQL
  pipeline yang sudah ada, lalu merekonsiliasi ulang;
- **Reporter** yang membuat GitHub Issue dari template deterministik;
- perlindungan demo publik: kunci satu operasi, kuota run per jam, reset, dan putar ulang rekaman;
- benchmark resmi `make bench` → `bench/results.json`;
- deploy ke **Hugging Face Spaces (Docker)** dengan workflow keepalive dan `recon health`.

> **Perubahan hosting (2026-12-15, constitution v1.2.3)**: Space Docker di Hugging Face kini berbayar dan Render
> meminta kartu, sehingga demo di-host di **Streamlit Community Cloud** (gratis tanpa kartu, Python 3.12,
> secret di Secrets app, tidur saat sepi). Workflow `deploy-space`, `deploy/space-README.md` dan `render.yaml`
> tidak dipakai; deploy terjadi otomatis dari push ke `main`. Teks "Hugging Face" di bagian lain adalah rencana awal.

Detail keputusan ada di [research.md](research.md) R1–R11.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**:
- Dari Fase 1–2: Typer, Pydantic v2 + pydantic-settings, psycopg 3, google-cloud-bigquery,
  sqlglot, LangGraph, google-genai, langfuse.
- Baru (stack baku constitution): `streamlit>=1.40` (UI; `st.fragment(run_every=...)`), `httpx`
  (GitHub REST; sebelumnya hanya transitif, kini eksplisit).
- Hanya di workflow deploy: `huggingface_hub` (lewat `uvx --from huggingface_hub hf upload`, bukan dependensi aplikasi).
- Dev: pytest, pytest-cov, duckdb, jsonschema, ruff.

**Storage**:
- Neon Postgres: schema `recon` diperluas (kolom `origin`, status dan step baru, tabel
  `recon.demo_lock`); `pos` tetap baca-saja bagi agen; `truth` tetap terisolasi.
- BigQuery sandbox `recon_wh`: Executor menulis `stg_pos_transactions` (CTAS atau *load append*)
  dan membangun ulang `fact_sales_daily` dengan `FACT_SQL` pipeline.
- File: `bench/results.json` (hasil resmi) dan `app/replay/*.json` (rekaman run).

**Testing**: pytest dalam beberapa lapis.
- Unit: transisi status, sidik, validasi ulang Executor, render issue, kuota dan kunci.
- Integration: Executor end-to-end di DuckDB untuk 6 anomali + pasangan; uji negatif guardrail;
  Reporter dengan `httpx.MockTransport`; bench mini dengan `FakeLLMClient`.
- UI: `streamlit.testing.v1.AppTest` dengan layanan demo tiruan.
- Contract: `bench-results.schema.json`, `replay-run.schema.json`, `run-result` 1.1, sinkronisasi
  tabel README.
- Architecture: agen tidak bisa meraih `WarehouseWriter`; `bench_auto` hanya dari `bench`.
- Live: marker `live`.
- Ambang `--cov-fail-under=80`.

**Target Platform**: container Linux di Hugging Face Spaces (port 7860); CLI lintas platform untuk
operator (Windows pengembangan, Linux CI).

**Project Type**: single project, library + CLI (`recon`) + aplikasi Streamlit tipis di `app/`.

**Performance Goals**: alur demo lengkap < 3 menit (SC-001); linimasa diperbarui ≤ 2 detik setelah
langkah selesai; putar ulang tampil < 10 detik (SC-007); halaman tampil < 60 detik dari kondisi
tidur (SC-006).

**Constraints**: biaya Rp0; BigQuery sandbox tanpa DML; kuota Gemini free tier dilindungi batas 6
run/jam; satu operasi pengubah status pada satu waktu; tidak ada secret di halaman, log, trace,
issue, atau repo; fitur dibekukan 27 Des 2026; demo hidup sampai 8 Jan 2027.

**Scale/Scope**: satu lingkungan demo bersama, puluhan pengunjung juri, satu worker; benchmark
35 skenario (30 anomali + 5 bersih).

Tidak ada NEEDS CLARIFICATION tersisa.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Prinsip | Status | Bukti di desain |
| --- | --- | --- |
| I. Agen hanya-baca, tulis lewat gerbang manusia (v1.2.1) | ✅ | Executor (kode, bukan LLM) adalah satu-satunya jalur tulis koreksi. Executor menolak run yang belum `approved` (CAS di Postgres). Sumber persetujuan hanya `ui`, `cli`, dan `bench_auto`; yang terakhir hanya dibuat modul benchmark (tes arsitektur). Suntik anomali dan reset demo memakai jalur ETL pipeline tetap tanpa SQL LLM, sesuai poin pipeline di Prinsip I v1.2.1. Executor juga memvalidasi ulang tiap aksi dengan `sqlglot` (`validate_fix_sql`/`validate_select`), dan hanya menulis `stg_pos_transactions` lewat CTAS atau *load job*. `fact_sales_daily` dibangun ulang dengan konstanta `FACT_SQL` milik pipeline (bukan SQL dari LLM); ini langkah ETL yang sama seperti pemuatan Fase 1, bukan koreksi. Agen tetap hanya menerima reader (tes arsitektur). Reporter tidak memakai kredensial data tulis. |
| II. Angka deterministik | ✅ | Selisih sebelum/sesudah berasal dari `profiler`+`diff`. Issue dan UI mengambil angka dari `DiffResult`/`ExecutionRecord`; teks model diberi label "Penjelasan agen". Reporter tidak memakai LLM (R5). |
| III. Kontrak terstruktur & ketahanan | ✅ | Model baru Pydantic `Frozen`. Status dan transisi eksplisit (`ALLOWED_TRANSITIONS`). Error Executor menjadi `execution_failed` dengan alasan; kegagalan Reporter dicatat sebagai `report.failed`. Kunci punya masa berlaku agar demo tidak macet. |
| IV. Observability | ✅ | Langkah `approval`/`executor`/`rereconcile`/`reporter` menjadi `StepRecord` dan span di trace yang sama. UI menampilkan linimasa dan tautan trace; trace demo/bench dibuat publik (R10). |
| V. Bukti jujur | ✅ | `make bench` → `bench/results.json` ditulis setelah tiap skenario, kegagalan ikut tercatat, ada `--resume`. Tes kontrak memastikan tabel README sama dengan file. Target diberi label. Rekaman putar ulang berasal dari run nyata dan berlabel "Rekaman". |
| VI. Test-first ≥ 80% | ✅ | Tes ditulis lebih dulu per user story (lihat lapisan di Technical Context), termasuk tes negatif wajib: eksekusi tanpa persetujuan, target non-staging, koreksi berubah, data basi, persetujuan ganda. |
| VII. Sederhana, gratis, sesuai aturan | ✅ | Tanpa layanan baru: kunci dan kuota memakai Postgres, keepalive memakai GitHub Actions. Hanya dua dependensi baru, keduanya stack baku atau sudah transitif. Fungsi < 50 baris; ambang memakai konstanta/env. Credits README diperbarui (Streamlit, httpx, Hugging Face). |
| Batasan keamanan | ✅ | Secret di env, HF Secrets, dan GitHub Secrets. Varian `*_JSON` masuk `Settings.secrets()` agar disamarkan. Validasi saat start dengan pesan berisi nama variabel saja. Input UI divalidasi (`InjectRequest`, `DecisionRequest`). Kuota run per jam diterapkan. Token GitHub hanya *Issues: write* untuk satu repo. Teks model di issue di-*escape*. |
| Alur kerja & gerbang | ✅ | Fitur beku 27 Des; gerbang 29 Des = quickstart §6. Urutan pemotongan bila terlambat: Reporter → keepalive → putar ulang. Kode yang menyentuh Executor, kredensial, dan input UI wajib melalui review keamanan. |

**Re-check setelah Phase 1 dan `/speckit-analyze`**: analisis menemukan bahwa persetujuan otomatis
benchmark, persetujuan lewat CLI, dan penulisan oleh suntik/reset bertentangan dengan teks
constitution v1.1.0. Ketiganya diselesaikan lewat amandemen constitution v1.2.0 dan klarifikasi v1.2.1 (2026-12-14; pembangunan ulang `fact_sales_daily` setelah koreksi termasuk jalur ETL pipeline),
bukan dengan menafsirkan ulang. Ada dua tafsiran lain yang dicatat (bukan pelanggaran):

1. Pembangunan ulang `fact_sales_daily` oleh Executor memakai SQL pipeline yang tetap. Ini selaras
   dengan "Executor menjalankan SQL ke dataset staging, lalu rekonsiliasi ulang" di spesifikasi
   induk.
2. Reporter tidak memakai LLM walaupun spesifikasi induk menyebut "LLM + API". Keputusan ini lebih
   ketat terhadap Prinsip II dan menghemat kuota (R5).

## Project Structure

### Documentation (this feature)

```text
specs/003-ui-executor-deploy/
├── plan.md                         # file ini
├── research.md                     # R1–R11
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cli.md                      # perintah baru recon
│   ├── ui.md                       # elemen & pesan halaman demo
│   ├── issue-body.md               # template GitHub Issue
│   ├── bench-results.schema.json   # bench/results.json
│   └── replay-run.schema.json      # app/replay/*.json
├── checklists/requirements.md
└── tasks.md                        # dibuat /speckit-tasks
```

### Source Code (repository root)

```text
src/reconagent/
├── domain/
│   ├── runs.py              # + status baru, origin, field approval/execution/report, ALLOWED_TRANSITIONS
│   ├── execution.py         # BARU: StagingFingerprint, ApprovalDecision, ExecutionRecord, AppliedAction, ReportTicket
│   ├── demo.py              # BARU: InjectRequest, DecisionRequest, DemoLock, DemoQuota
│   └── bench.py             # BARU: BenchScenarioResult, BenchSummary, BenchResults
├── adapters/
│   ├── bigquery.py          # + append_rows (load WRITE_APPEND); build_client dari JSON info
│   ├── run_store.py         # + transition (CAS), count_demo_runs, origin
│   ├── demo_lock.py         # BARU: Postgres + Memory lock
│   ├── github_issues.py     # BARU: klien httpx (create, search marker)
│   └── ddl/postgres.sql     # + migrasi idempoten Fase 3
├── agents/service.py        # start_run(..., run_id=None, origin="cli"), sidik staging saat awaiting_approval
├── executor/                # BARU (satu-satunya jalur tulis)
│   ├── approval.py          # approve/reject + sidik koreksi
│   ├── fingerprint.py       # sidik staging
│   ├── apply.py             # staging_ctas & backfill_batch
│   └── service.py           # execute_run: klaim → validasi → tulis → fact → rekonsiliasi ulang
├── reporter/                # BARU
│   ├── render.py            # render_issue (deterministik, escape, redact)
│   └── service.py           # report_run (klaim pending, cari marker, buat issue)
├── demo/                    # BARU: layanan yang dipakai UI (tanpa Streamlit)
│   ├── service.py           # inject / start / decide / reset dengan kunci & kuota
│   ├── worker.py            # ThreadPoolExecutor(1) + pelepasan kunci di finally
│   └── replay.py            # muat & validasi app/replay/*.json
├── bench/                   # BARU
│   ├── runner.py            # 35 skenario, auto-approve bench_auto, resume, tulis atomik
│   └── report.py            # tabel Markdown untuk README
├── health.py                # BARU: pemeriksaan untuk `recon health`
├── config.py                # + GitHub, demo, *_JSON credentials, langfuse project id
└── cli/
    ├── run.py               # + approve, reject, report, export
    ├── demo.py              # BARU: reset, unlock
    ├── bench.py             # BARU: bench, bench report
    └── health.py            # BARU

app/
├── streamlit_app.py         # halaman tipis: memanggil reconagent.demo.*
├── components/              # timeline.py, results.py, execution.py (render saja)
└── replay/                  # rekaman run nyata (*.json)

deploy/space-README.md       # front matter HF Space (sdk: docker, app_port: 7860)
Dockerfile
docs/runbook.md              # pemulihan demo
.github/workflows/
├── ci.yml                   # + tes UI & bench mini
├── deploy-space.yml         # BARU, manual
└── keepalive.yml            # BARU, cron 6 jam

tests/
├── unit/          # test_transitions, test_fingerprint, test_approval, test_issue_render, test_demo_quota_lock, test_bench_report
├── integration/   # test_executor_flow, test_executor_guardrails, test_reporter, test_demo_service, test_bench_runner, test_cli_phase3
├── ui/            # test_streamlit_app (AppTest)
├── contract/      # test_bench_results_schema, test_replay_schema, test_run_result_v11, test_readme_bench
├── architecture/  # test_agent_isolation (+ executor/writer), test_bench_auto_only
└── live/          # test_live_executor
```

**Structure Decision**: tetap satu proyek Python. Logika UI ada di paket `reconagent.demo` agar
bisa diuji tanpa Streamlit. `app/` hanya merender, sehingga cakupan dan tes tetap berada di
`src/`. Executor dan Reporter berupa paket terpisah, sehingga tes arsitektur bisa membuktikan
bahwa `agents/` tidak pernah mengimpor `executor/` atau `WarehouseWriter`.

## Complexity Tracking

Tidak ada pelanggaran constitution yang perlu dibenarkan.
