# Research: Agen Rekonsiliasi dan Guardrail (Fase 2)

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md) · **Date**: 2026-12-11

Setiap keputusan ditulis dengan format Decision / Rationale / Alternatives considered.

## R1. SDK LLM dan Strategi Model Cadangan (Gemini API Free Tier)

- **Decision**: Gunakan SDK resmi Google `google-genai>=1.0` di balik `LLMClient` Protocol tipis
  (bukan `langchain-google-genai`). Model utama `gemini-2.5-flash` dengan model cadangan lebih
  ringan `gemini-2.5-flash-lite`; keduanya dapat dikonfigurasi lewat `RECON_GEMINI_MODEL` dan
  `RECON_GEMINI_FALLBACK_MODEL`.
- **Rationale**: `google-genai` mendukung output JSON terstruktur (`response_mime_type` +
  `response_schema`), metadata token akurat (`usage_metadata`), serta kode error 429/timeout yang
  eksplisit. Membungkusnya dengan Protocol membuat tes unit/integrasi 100% deterministik memakai
  `FakeLLMClient` (Prinsip VI) tanpa menarik lapisan abstraksi LangChain yang tidak perlu (Prinsip
  VII KISS). Dua model free-tier berbeda memberi kuota *rate limit* terpisah sehingga fallback saat
  429 benar-benar efektif.
- **Alternatives considered**: `langchain-google-genai` (menambah ketergantungan dan menyembunyikan
  detail retry/token); `google-generativeai` (SDK lama/deprecated).

## R2. Orkestrasi Multi-Agen dengan LangGraph

- **Decision**: Gunakan `langgraph>=0.3` (`StateGraph`) dengan state bertipe eksplisit (`ReconState`)
  dan lima node: `profiler_diff`, `root_cause`, `fix_proposer`, `verifier`, serta node terminal
  ringan untuk penetapan status akhir (`clean`, `awaiting_approval`, `needs_manual_investigation`,
  `budget_exceeded`, `failed`). Edge kondisional:
  - `profiler_diff` → `END` (`clean`) jika `discrepancy_count == 0`, selain itu → `root_cause`.
  - `verifier` → `END` (`awaiting_approval`) jika lolos; → `root_cause` jika ditolak dan
    `verifier_retries < 2`; → `END` (`needs_manual_investigation`) jika ditolak dan
    `verifier_retries >= 2`.
  - Setiap node yang menangkap `BudgetExceededError` langsung menuju status `budget_exceeded`.
- **Rationale**: Sesuai stack baku constitution (`LangGraph`), memvisualisasikan loop berbatas
  Verifier → Root Cause secara eksplisit, dan menjaga logika tiap agen tetap murni serta mudah
  dites per node.
- **Alternatives considered**: Loop `while` manual (menyimpang dari stack constitution); checkpointer
  biner LangGraph saja (sulit dibaca langsung oleh CLI, UI Fase 3, dan juri — lihat R3).

## R3. Persistensi Status Run dan Mekanisme Resume

- **Decision**: Tambahkan schema Postgres `recon` berisi tiga tabel terstruktur: `recon.runs`,
  `recon.steps`, dan `recon.findings`, diakses lewat `RunStore` Protocol (`PostgresRunStore` untuk
  Neon, `MemoryRunStore` / `DuckDBRunStore` untuk tes lokal). Setelah tiap node selesai,
  orkestrator menyimpan status langkah dan snapshot state JSON ke `RunStore`. Perintah
  `recon run resume <run_id>` memuat state terakhir, menolak jika status sudah terminal, dan
  melanjutkan graf tepat dari node berikutnya yang belum selesai.
- **Isolasi kredensial (Prinsip I)**: Agen (Root Cause, Fix Proposer, Verifier) tetap HANYA
  menerima `SourceReader` (`recon_reader`, `default_transaction_read_only = on`, tanpa akses
  `truth`) dan `WarehouseReader` (SA baca saja). `RunStore` hanya dipanggil oleh kode orkestrator
  deterministik dengan query terparameterisasi pada schema `recon.*` (memakai `recon_writer`,
  tanpa menambah DSN baru di `.env`).
- **Rationale**: Tabel relasional yang terbaca manusia memudahkan `recon run show`, resume
  deterministik, dan linimasa UI Streamlit di Fase 3 tanpa menambah kerumitan konfigurasi kredensial
  bagi juri.
- **Alternatives considered**: Role Postgres ketiga `recon_state` (menambah env var dan langkah
  setup Neon tanpa manfaat signifikan karena `RunStore` tidak pernah mengeksekusi SQL dari LLM);
  file JSON lokal saja (tidak tahan restart container di Hugging Face Space pada Fase 3).

## R4. Format Usulan Koreksi, Batasan BigQuery Sandbox, dan Kasus `failed_batch`

- **Decision**: Usulan koreksi (`FixProposal`) mendukung dua jenis operasi aman khusus area staging:
  1. `staging_ctas`: pernyataan `CREATE OR REPLACE TABLE {dataset}.stg_pos_transactions AS <SELECT>`
     untuk lima anomali yang datanya sudah ada di staging (`duplicate`, `timezone_shift`,
     `late_arrival`, `outlet_mapping`, `rounding`).
  2. `backfill_batch`: untuk anomali `failed_batch` (di mana baris satu batch outlet-tanggal hilang
     total dari warehouse dan hanya ada di Postgres `pos.pos_transactions`), usulan memuat
     `source_extract_sql` (query `SELECT` baca-saja ke `pos.pos_transactions` untuk pasangan
     `(outlet_code, business_date)` yang hilang) disertai target reload ke
     `{dataset}.stg_pos_transactions`.
  Untuk skenario multi-anomali (2 anomali sekaligus), `FixProposal` dapat memuat daftar langkah
  koreksi terurut (misalnya `backfill_batch` + `staging_ctas`).
- **Rationale**:
  - BigQuery sandbox **tidak mendukung DML** (`INSERT`/`DELETE`/`MERGE`) dan `BigQuery Data Viewer`
    (SA baca-saja milik agen) tidak punya izin `bigquery.tables.updateData` untuk dry-run DML.
    Sebaliknya, bagian `<SELECT>` dari `staging_ctas` dapat di-*dry-run* langsung memakai SA baca
    dan disimulasikan oleh Verifier tanpa menulis satu baris pun.
  - Pemeriksaan kode Fase 1 (`src/reconagent/anomalies/failed_batch.py`) membuktikan baris yang
    hilang memang tidak ada di `stg_pos_transactions`, sehingga koreksi SQL warehouse saja tidak
    mungkin memulihkan `failed_batch`; `backfill_batch` menyelesaikan 6 dari 6 anomali secara utuh.
- **Dampak Constitution (Tercatat di Constitution Check)**: Prinsip I v1.0.0 menyebut usulan koreksi
  `INSERT`/`DELETE`/`MERGE`. Sesuai catatan di `ReconAgent-spec.md` baris 201 dan Fase 1
  `research.md` R1, constitution perlu diamandemen (via `/speckit-constitution`) agar Prinsip I
  secara eksplisit mengizinkan pola `CREATE OR REPLACE TABLE ... AS SELECT` (staging-only) dan
  `backfill_batch` (reload staging) untuk kompatibilitas BigQuery sandbox Rp0.
- **Alternatives considered**: Memaksa DML `DELETE`/`UPDATE`/`MERGE` (gagal di BigQuery sandbox
  dengan `billingNotEnabled` dan gagal di SA baca); mengabaikan `failed_batch` (melanggar target
  6/6 anomali).

## R5. Validasi SQL Guard untuk Query Agen dan Usulan Koreksi

- **Decision**: Perluas `src/reconagent/adapters/sql_guard.py`:
  - `validate_select`: tetap allowlist ketat single `SELECT` tanpa komentar/write/DDL/fungsi
    berbahaya, ditambah dukungan fungsi jendela baca-saja (`exp.RowNumber`, `exp.Window`) dan
    ekspresi zona waktu (`exp.AtTimeZone`, `exp.Interval`, `exp.Anonymous` diblokir tetap) agar
    query deduplikasi dan konversi WIB lulus validasi.
  - `validate_fix_sql(sql, dialect, dataset)`: hanya menerima tepat satu pernyataan
    `CREATE OR REPLACE TABLE {dataset}.stg_pos_transactions AS <SELECT>` di mana target tabel
    **wajib** `stg_pos_transactions` pada schema `dataset`, dan `<SELECT>` di dalamnya wajib lolos
    `validate_select(..., schemas=(dataset,))`. Semua pernyataan lain (termasuk target
    `fact_sales_daily`, `pos.*`, `truth.*`, `DROP`, `TRUNCATE`, `DELETE`, multi-statement) ditolak
    dengan `SqlGuardError`.
- **Rationale**: Menegakkan Prinsip I di lapisan AST (`sqlglot`) sebelum query menyentuh adapter
  mana pun, sehingga baik uji unit maupun uji negatif mudah dibuktikan 100%.
- **Alternatives considered**: Regex allowlist (rapuh terhadap komentar/subquery tersembunyi).

## R6. Simulasi Verifier Deterministik Tanpa Mutasi Data

- **Decision**: Verifier menjalankan tiga pemeriksaan deterministik wajib yang tidak dapat
  diabaikan oleh LLM:
  1. **Verifikasi bukti**: mengeksekusi ulang setiap `EvidenceQuery` di `RootCauseFinding` lewat
     `SourceReader`/`WarehouseReader` (lolos `validate_select` + batas byte dry-run) dan memastikan
     query valid serta mengembalikan baris bukti.
  2. **Validasi & dry-run koreksi**: memvalidasi setiap aksi di `FixProposal` lewat
     `validate_fix_sql` / `validate_select`, menjalankan `dry_run()` untuk memastikan ukuran
     pindaian ≤ batas byte, dan memastikan `estimated_affected_rows > 0`.
  3. **Simulasi pascakoreksi nol-selisih**:
     - Untuk `staging_ctas`: membungkus `<SELECT>` koreksi sebagai CTE baca-saja
       (`WITH fixed_stg AS (<SELECT>) SELECT business_date, outlet_code, product_code, COUNT(*) ...`)
       lalu membandingkannya dengan `Profile.source` memakai fungsi deterministik `diff.compare`
       dari Fase 1.
     - Untuk `backfill_batch`: menjalankan `source_extract_sql` secara baca-saja di `SourceReader`,
       menjumlahkan agregatnya ke `Profile.warehouse` di memori, lalu membandingkannya dengan
       `Profile.source` memakai `diff.compare`.
     - Verifikasi hanya berstatus `approved` jika jumlah selisih pascasimulasi tepat **0**.
- **Rationale**: Menjamin Prinsip II (angka 100% deterministik, LLM tidak bisa berhalusinasi bahwa
  koreksi berhasil padahal selisih masih tersisa) dan Prinsip I (0 baris berubah di Fase 2).
- **Alternatives considered**: Meminta LLM menilai secara teks apakah SQL benar (rawan halusinasi,
  tidak menjamin selisih nol).

## R7. Ketahanan Error, Retry/Backoff, Fallback, dan Anggaran Run

- **Decision**: Satu modul `src/reconagent/agents/llm.py` (`ResilientLLMRunner`) membungkus semua
  panggilan LLM dengan tiga lapisan:
  1. **Budget Guard (`RunBudget`)**: melacak `llm_calls`, `total_tokens`, dan `elapsed_seconds`
     (default 15 panggilan, 50.000 token, 180 detik; dapat dikonfigurasi via `RECON_MAX_LLM_CALLS`,
     `RECON_MAX_TOKENS_PER_RUN`, `RECON_MAX_RUN_SECONDS`). Melebihi batas mana pun segera memicu
     `BudgetExceededError` sebelum panggilan berikutnya.
  2. **Retry & Fallback**: pada error 429 / timeout / 5xx, mengulang dengan *exponential backoff*
     (basis 1 detik, maks 3 percobaan, `sleep` dapat diinjeksi untuk tes instan). Bila tetap gagal,
     otomatis beralih ke model cadangan dan mencatat peristiwa fallback.
  3. **Schema Retry**: memvalidasi respons terhadap model Pydantic tujuan; bila gagal parse/validasi,
     mengulang maksimal 2 kali sambil mengirimkan pesan `ValidationError` ke model agar memperbaiki
     keluarannya. Bila masih gagal, melempar `AgentOutputError` secara eksplisit.
- **Rationale**: Memenuhi Prinsip III secara terpusat sehingga semua agen (Root Cause, Fix
  Proposer, Verifier) otomatis mewarisi perilaku ketahanan yang seragam.
- **Alternatives considered**: Menulis ulang logika retry di tiap agen (duplikasi, rawan celah).

## R8. Observability dengan Langfuse dan Redaksi Secret

- **Decision**: Gunakan `langfuse>=2.50` di balik `Tracer` Protocol (`LangfuseTracer` saat
  `RECON_LANGFUSE_PUBLIC_KEY` dan `RECON_LANGFUSE_SECRET_KEY` diisi; `NoopTracer` saat tidak
  diisi atau offline; `RecordingTracer` untuk tes). Satu `run_id` = satu trace dengan span per
  node, observasi generasi per panggilan LLM (prompt, output, token, latensi, retry, fallback),
  dan span alat per query (SQL, `scanned_bytes`, `row_count`). Kegagalan jaringan ke Langfuse
  ditangkap sebagai peringatan log terstruktur dan tidak menggagalkan run rekonsiliasi.
  `Settings.secrets()` diperluas mencakup `gemini_api_key` dan `langfuse_secret_key` agar `log.py`
  otomatis menyensor semuanya.
- **Rationale**: Memenuhi Prinsip IV dan syarat juri (tautan trace publik per run) sambil menjaga
  tes lokal offline tetap cepat dan aman dari kebocoran secret.
- **Alternatives considered**: OpenTelemetry collector terpisah (overkill untuk stack gratis Rp0).

## R9. Ekstensi `WarehouseReader` untuk Dry-Run Eksplisit

- **Decision**: Tambahkan metode `dry_run(sql: str) -> int` pada `WarehouseReader` Protocol di
  `src/reconagent/adapters/ports.py`. `BigQueryReader.dry_run(sql)` memvalidasi `sql` via
  `validate_select` lalu memanggil `_check_cost(sql)` dan mengembalikan estimasi byte.
  `DuckDBWarehouseReader.dry_run(sql)` memvalidasi `sql` via `validate_select`, menjalankan
  `EXPLAIN <sql>` untuk memastikan sintaks & kolom valid, dan mengembalikan estimasi byte (serta
  melempar `WarehouseError` bila melampaui `max_scan_bytes` yang disetel di tes).
- **Rationale**: Fix Proposer dan Verifier membutuhkan uji pra-eksekusi (`dry_run`) yang terpisah
  dari eksekusi penuh agar estimasi `scanned_bytes` tercatat rapi dan dapat diuji di DuckDB.
- **Alternatives considered**: Hanya mengandalkan dry-run internal di dalam `query()` (tidak bisa
  melakukan dry-run tanpa menarik baris hasil).
