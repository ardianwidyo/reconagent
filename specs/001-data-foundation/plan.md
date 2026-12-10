# Implementation Plan: Fondasi Data Rekonsiliasi (Fase 1)

**Branch**: `001-data-foundation` (dikerjakan di `main`; ekstensi git Spec Kit tidak dipasang) |
**Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-data-foundation/spec.md`

## Summary

Membangun fondasi data ReconAgent: generator data sintetis Nusa Fuel yang deterministik
(Postgres/Neon sebagai sumber), pipeline ETL harian ke BigQuery sandbox dengan titik suntik enam
anomali berlabel, serta Profiler dan Diff deterministik yang menghasilkan daftar selisih dan
petunjuk statistik dengan query bukti. Semuanya dijalankan lewat CLI `recon`, dengan perintah
`recon gate` sebagai bukti gerbang 16 Desember (30/30 terdeteksi, 0 alarm palsu).

Pendekatan teknis utama (detail di [research.md](research.md)): anomali sebagai fungsi murni di
jalur ETL Python; BigQuery ditulis hanya via load job dan `CREATE OR REPLACE TABLE AS SELECT`
karena sandbox tidak mendukung DML; query ditulis sekali dan ditranspile sqlglot ke Postgres,
BigQuery, dan DuckDB (untuk tes); label kebenaran di schema Postgres yang tidak bisa dibaca role
Profiler/Diff.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: Typer (CLI), Pydantic v2 + pydantic-settings, psycopg 3,
google-cloud-bigquery, sqlglot. Dev: pytest, pytest-cov, duckdb, jsonschema, ruff.

**Storage**: Neon Postgres free (schema `pos`, `truth`); BigQuery sandbox dataset `recon_wh`

**Testing**: pytest; lapis unit / integration (DuckDB) / contract (JSON Schema) / live (marker
`live`, butuh kredensial); `--cov-fail-under=80`

**Target Platform**: CLI lintas platform (Windows untuk pengembangan, Linux untuk CI GitHub
Actions dan nantinya container Hugging Face Space)

**Project Type**: Single project, library + CLI

**Performance Goals**: generate + load + inject 30 hari < 10 menit (SC-005); profile + diff
< 2 menit per skenario (SC-006); gerbang 35 skenario < 70 menit

**Constraints**: biaya Rp0 (tanpa billing GCP); BigQuery tanpa DML/streaming; dry-run setiap
query, maks 100 MB pindaian per query; aritmetika Decimal tanpa float; kredensial hanya dari
environment

**Scale/Scope**: 20 outlet × 3 produk × 30 hari ≈ 165 ribu transaksi (≈16 MB); 6 jenis anomali;
5 seed gerbang

Tidak ada item NEEDS CLARIFICATION yang tersisa; semua pilihan diputuskan di
[research.md](research.md) R1–R13.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Prinsip | Status | Bukti di desain |
| --- | --- | --- |
| I. Agen hanya-baca, tulis lewat gerbang manusia | ✅ Lolos | Belum ada agen di Fase 1. Profiler/Diff memakai role/SA baca saja (R3, R7); semua query lewat `sql_guard` SELECT-only (R9); dry-run + batas byte (R8). Penulisan hanya oleh perkakas penyiapan data (generator/loader/injector), bukan jalur koreksi. |
| II. Angka deterministik, LLM hanya menalar | ✅ Lolos | Seluruh selisih dan petunjuk dihitung kode (R11); Diff tidak menyimpulkan penyebab (FR-021); setiap angka punya query bukti. |
| III. Kontrak terstruktur dan ketahanan error | ✅ Lolos | Model Pydantic frozen; output Diff dikunci JSON Schema; error dilaporkan dengan sisi dan langkah yang gagal (FR-027); exit code terdefinisi. Retry/backoff LLM belum relevan. |
| IV. Observability | ✅ Lolos (sebagian ditunda) | Log terstruktur tanpa secret di stderr. Trace Langfuse baru berlaku saat ada run agen (Fase 2). |
| V. Bukti jujur dan dapat direproduksi | ✅ Lolos | Data sintetis seed tetap + checksum (R12, data-model §5); `recon gate` menulis semua hasil termasuk yang gagal; label kebenaran terpisah dan ID skenario opaque. |
| VI. Test-first, cakupan ≥ 80% | ✅ Lolos | DuckDB membuat Profiler/Diff dapat dites tanpa jaringan (R2, R13); tes negatif guardrail dan tes arsitektur anti-intip direncanakan. |
| VII. Sederhana, gratis, sesuai aturan lomba | ✅ Lolos | Satu paket, tanpa layanan baru di luar stack baku; DuckDB hanya dependency dev; semua komponen gratis. |
| Batasan Teknologi dan Keamanan | ✅ Lolos | Stack baku; secret via `.env`/Secrets; kredensial baca/tulis terpisah. |

**Re-check setelah Phase 1 design**: ✅ tetap lolos. Satu temuan diperbaiki saat desain:
`scenario_id` awalnya memuat nama anomali dan disimpan di warehouse (membocorkan jawaban ke
agen), diganti ID opaque `scn_xxxxxxxx` + tabel `load_meta` (data-model §2–3).

**Risiko lintas fase (bukan pelanggaran Fase 1)**: Prinsip I mengizinkan koreksi berupa
`INSERT`/`DELETE`/`MERGE`, tetapi BigQuery sandbox menolak DML (R1). Sebelum Fase 3 diperlukan
amandemen constitution, misalnya Executor menerapkan koreksi sebagai
`CREATE OR REPLACE TABLE ... AS SELECT` pada tabel staging.

## Project Structure

### Documentation (this feature)

```text
specs/001-data-foundation/
├── plan.md              # File ini
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   ├── cli.md                      # Kontrak perintah `recon`
│   └── diff-result.schema.json     # Kontrak output Diff untuk Fase 2
├── checklists/
│   └── requirements.md
└── tasks.md             # Dibuat oleh /speckit-tasks
```

### Source Code (repository root)

```text
pyproject.toml
Makefile                      # make test / make gate (CI & juri, Linux)
.env.example
src/reconagent/
├── config.py                 # pydantic-settings, validasi env saat start
├── log.py                    # logging terstruktur + redaksi secret (bukan logging.py)
├── domain/                   # model Pydantic frozen
│   ├── master.py             # Outlet, Product
│   ├── transactions.py       # SourceTransaction, StagingRow
│   ├── scenario.py           # AnomalySpec, ScenarioSpec, GroundTruth
│   └── findings.py           # Profile, Discrepancy, Hint, EvidenceQuery, DiffResult
├── synth/
│   ├── generator.py          # transaksi deterministik dari seed
│   ├── distributions.py      # jam, volume, jumlah transaksi
│   └── checksum.py
├── anomalies/
│   ├── registry.py           # tipe → fungsi
│   ├── duplicate.py, timezone_shift.py, late_arrival.py,
│   ├── failed_batch.py, outlet_mapping.py, rounding.py
├── pipeline/
│   ├── extract.py            # baca batch dari Postgres
│   ├── transform.py          # batch → StagingRow (+ anomali)
│   └── load.py               # load job staging, CTAS fact, load_meta
├── profiler/
│   ├── queries.py            # SQL netral + transpile sqlglot
│   └── profiler.py
├── diff/
│   ├── diff.py               # susun DiffResult dari compare + hints
│   ├── compare.py            # selisih per tanggal-outlet-produk
│   ├── thresholds.py         # konstanta bernama
│   ├── evidence.py
│   └── hints/                # satu modul per jenis petunjuk
├── gate/
│   ├── runner.py
│   └── report.py
├── truth/
│   └── store.py              # baca/tulis schema truth (role writer saja)
├── adapters/
│   ├── ports.py              # protokol SourceReader/Writer, WarehouseReader/Writer, TruthStore
│   ├── retry.py              # retry error sementara, backoff eksponensial, maks 3 percobaan
│   ├── sql_guard.py          # SELECT-only (dipakai ulang agen Fase 2)
│   ├── postgres.py           # koneksi reader/writer terpisah
│   ├── bigquery.py           # dry-run + batas byte, reader/writer terpisah
│   ├── duckdb_backend.py     # backend tes (diimpor hanya oleh tests)
│   └── ddl/                  # DDL Postgres & BigQuery
└── cli/
    ├── main.py               # app Typer `recon`
    ├── db.py, data.py, anomaly.py, scenario.py, analyze.py, gate.py

tests/
├── unit/                     # synth, anomalies, hints, sql_guard, checksum, config
├── integration/              # pipeline → profiler → diff di DuckDB, termasuk gate mini
├── contract/                 # DiffResult vs contracts/diff-result.schema.json
├── architecture/             # profiler/diff tidak mengimpor truth
└── live/                     # Neon + BigQuery sungguhan (marker `live`)

bench/                        # gate-results.json (hasil `recon gate`)
```

**Structure Decision**: satu paket Python `reconagent` dengan layout `src/`, diorganisasi per
domain (synth, anomalies, pipeline, profiler, diff, gate). Agen LLM Fase 2 akan masuk ke
`src/reconagent/agents/` dan memakai ulang `adapters/sql_guard.py`, `domain/findings.py`, dan
kontrak `DiffResult`. UI Streamlit Fase 3 ditempatkan di `app/`.

## Complexity Tracking

Tidak ada pelanggaran constitution yang perlu dibenarkan.
