---

description: "Task list for Fase 1 — Fondasi Data Rekonsiliasi"
---

# Tasks: Fondasi Data Rekonsiliasi (Fase 1)

**Input**: Design documents from `specs/001-data-foundation/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: WAJIB. Constitution Prinsip VI mewajibkan TDD dan cakupan ≥ 80%. Setiap tugas tes
ditulis dan dijalankan sampai **gagal** sebelum tugas implementasi pasangannya dikerjakan.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1–US4)
- Kutipan `data-model.md Entity.field` menunjuk definisi kanonik batasan field; jangan
  menyalin ulang aturannya.

## Path Conventions

Single project: `src/reconagent/`, `tests/` di root repo (lihat struktur di [plan.md](plan.md)).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Inisialisasi proyek Python dan tooling

- [ ] T001 Buat `pyproject.toml` (Python 3.12, layout `src/`, entry point `recon = reconagent.cli.main:app`) dengan dependency typer, pydantic, pydantic-settings, psycopg[binary], google-cloud-bigquery, sqlglot dan dependency dev pytest, pytest-cov, duckdb, jsonschema, ruff; jalankan `uv sync` untuk membuat `uv.lock`
- [ ] T002 Konfigurasi ruff dan pytest di `pyproject.toml`: marker `live`, default `-m "not live"`, `--cov=reconagent --cov-fail-under=80`, `testpaths = ["tests"]`
- [ ] T003 [P] Buat kerangka paket kosong dengan `__init__.py` di `src/reconagent/` dan subpaket `domain/`, `synth/`, `anomalies/`, `pipeline/`, `profiler/`, `diff/`, `diff/hints/`, `gate/`, `truth/`, `adapters/`, `cli/`, serta folder `tests/unit/`, `tests/integration/`, `tests/contract/`, `tests/architecture/`, `tests/live/`
- [ ] T004 [P] Buat `.env.example` berisi semua variabel dari `specs/001-data-foundation/contracts/cli.md` bagian Konfigurasi, dengan nilai contoh non-rahasia
- [ ] T005 [P] Tambahkan `out/` dan `*.service-account.json` ke `.gitignore`; buat `bench/.gitkeep` (hasil `bench/` sengaja di-commit untuk bukti jujur)
- [ ] T006 [P] Buat `Makefile` dengan target `test` (`uv run pytest`), `lint` (`uv run ruff check .`), `gate` (`uv run recon gate --seeds 42,43,44,45,46 --out bench/gate-results.json`)
- [ ] T007 [P] Buat workflow CI `.github/workflows/ci.yml`: setup uv, `uv sync`, `ruff check`, `pytest` (tanpa marker live, dengan ambang cakupan 80%), lalu langkah terpisah **benchmark mini** `uv run pytest tests/integration/test_gate.py --no-cov` (gerbang 1 seed di DuckDB, constitution: CI wajib menjalankan benchmark mini), pada push dan pull request ke `main`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Konfigurasi, model domain, adapter penyimpanan, guardrail SQL, dan kerangka CLI yang dipakai semua story

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

### Tests (tulis dulu, pastikan gagal)

- [ ] T008 [P] Tes settings di `tests/unit/test_config.py`: variabel `RECON_*` terbaca dari env, default `RECON_BQ_DATASET=recon_wh` dan `RECON_BQ_MAX_SCAN_BYTES=100000000`, variabel wajib yang hilang menghasilkan error yang menyebut nama variabelnya
- [ ] T009 [P] Tes validasi model domain di `tests/unit/test_domain_models.py`: semua model frozen; aturan `data-model.md SourceTransaction` (amount), `GenerationConfig.days`, `GenerationConfig.min_txn_per_day` dan `GenerationConfig.max_txn_per_day`, `ScenarioSpec.anomalies` (≤ 2, tipe unik), `ProfileRequest` (start ≤ end, rentang ≤ 90 hari), `HourlyCell.hour_wib`, `Hint.hint_type`, `AnomalySpec.anomaly_type`
- [ ] T010 [P] Tes negatif dan positif `sql_guard` di `tests/unit/test_sql_guard.py`: `SELECT` dan `WITH … SELECT` lolos; `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `DROP`, `CREATE`, multi-statement (`SELECT 1; DELETE …`), dan SQL yang tidak dapat di-parse ditolak dengan error bertipe khusus
- [ ] T011 [P] Tes adapter BigQuery dengan client tiruan di `tests/unit/test_bigquery_adapter.py`: dry-run selalu dipanggil sebelum **setiap** query, termasuk CTAS milik writer; query reader maupun writer dengan `total_bytes_processed` > batas ditolak tanpa dieksekusi; `maximum_bytes_billed` diset pada setiap query; reader menolak SQL non-SELECT; error sementara (429, 5xx, timeout) diulang maksimal 3 kali dengan backoff eksponensial lalu gagal dengan pesan jelas, sedangkan error permanen (400, 403) tidak diulang; writer memakai `WRITE_TRUNCATE` dan fallback ke `destination` bila DDL CTAS ditolak (load job bukan query, tidak di-dry-run)
- [ ] T012 [P] Tes arsitektur di `tests/architecture/test_no_truth_access.py`: modul di `reconagent.profiler` dan `reconagent.diff` tidak mengimpor `reconagent.truth` maupun `reconagent.cli.scenario` (pindai AST semua file)
- [ ] T013 [P] Tes redaksi log di `tests/unit/test_log.py`: DSN, password, dan path kredensial tidak pernah muncul di output log

### Implementation

- [ ] T014 Implementasi settings di `src/reconagent/config.py` dengan pydantic-settings (prefix `RECON_`, baca `.env`), satu fungsi per kebutuhan perintah (`require_writer()`, `require_reader()`, …) yang memvalidasi variabel wajib sesuai tabel di `contracts/cli.md`
- [ ] T015 [P] Model master di `src/reconagent/domain/master.py`: `Outlet` (`data-model.md pos.outlet.outlet_code`, `pos.outlet.legacy_code`, `pos.outlet.region`) dan `Product` (`data-model.md pos.product.product_code`, `pos.product.price_per_liter`)
- [ ] T016 [P] Model transaksi di `src/reconagent/domain/transactions.py`: `SourceTransaction` (`data-model.md pos.pos_transactions.transaction_id`, `.pos_outlet_code`, `.txn_ts`, `.liters`, `.price_per_liter`, `.amount`) dan `StagingRow` (`data-model.md recon_wh.stg_pos_transactions.batch_id`, `.business_date`, `.load_date`, `.scenario_id`)
- [ ] T017 [P] Model skenario di `src/reconagent/domain/scenario.py`: `GenerationConfig` (`data-model.md GenerationConfig.days`, `GenerationConfig.min_txn_per_day`, `GenerationConfig.max_txn_per_day`), `AnomalyType` enum (`data-model.md truth.scenario_anomaly.anomaly_type`), `AnomalySpec` (`data-model.md AnomalySpec.anomaly_type`), `ScenarioSpec` (`data-model.md ScenarioSpec.anomalies`), `AnomalyLabel`, `GroundTruth`, dan pembuat ID `new_scenario_id()` (`data-model.md truth.scenario.scenario_id`)
- [ ] T018 [P] Model temuan di `src/reconagent/domain/findings.py`: `ProfileRequest` (`data-model.md ProfileRequest.start_date/end_date`), `ProfileCell`, `HourlyCell` (`data-model.md HourlyCell.hour_wib`), `Profile`, `EvidenceQuery` (`data-model.md EvidenceQuery.sql`, `.dialect`), `Discrepancy` (`data-model.md Discrepancy.delta`), `Hint` (`data-model.md Hint.hint_type`), `DiffResult` dengan serialisasi Decimal-sebagai-string sesuai `contracts/diff-result.schema.json`
- [ ] T019 Implementasi `src/reconagent/adapters/sql_guard.py` (sqlglot: tepat satu statement, bertipe SELECT) sampai T010 lulus
- [ ] T020 Definisikan protokol penyimpanan di `src/reconagent/adapters/ports.py`: `SourceReader`, `SourceWriter`, `WarehouseReader`, `WarehouseWriter`, `TruthStore` (metode minimal yang dibutuhkan pipeline, Profiler, dan gate)
- [ ] T021 [P] Tulis DDL Postgres di `src/reconagent/adapters/ddl/postgres.sql`: schema `pos` (tabel `outlet`, `product`, `pos_transactions`, `generation_meta` sesuai `data-model.md` §1) dan `truth` (`scenario`, `scenario_anomaly` sesuai §2), role `recon_writer` dan `recon_reader` (SELECT saja pada `pos`, tanpa USAGE pada `truth`), indeks `(outlet_code, txn_ts)`
- [ ] T022 [P] Tulis DDL BigQuery di `src/reconagent/adapters/ddl/bigquery.sql`: dataset `recon_wh`, tabel `dim_outlet_map`, `stg_pos_transactions`, `load_meta` sesuai `data-model.md` §3
- [ ] T023 Implementasi adapter Postgres di `src/reconagent/adapters/postgres.py`: koneksi reader/writer terpisah dari DSN masing-masing, `COPY` untuk muat transaksi, query reader selalu lewat `sql_guard`, error koneksi sementara diulang lewat helper retry bersama di `src/reconagent/adapters/retry.py` (maksimal 3 percobaan, backoff eksponensial, konstanta bernama, hanya untuk error sementara), error yang tetap gagal dibungkus dengan pesan "sisi sumber"
- [ ] T024 Implementasi adapter BigQuery di `src/reconagent/adapters/bigquery.py`: reader (dry-run + batas byte + `maximum_bytes_billed`, `sql_guard`), writer (load job NDJSON `WRITE_TRUNCATE` dengan Decimal sebagai string; `CREATE OR REPLACE TABLE AS SELECT` yang juga melewati dry-run + batas byte + `maximum_bytes_billed`, dengan fallback `destination`), error sementara diulang lewat helper `src/reconagent/adapters/retry.py` yang sama, error yang tetap gagal dibungkus dengan pesan "sisi warehouse", sampai T011 lulus
- [ ] T025 Implementasi backend tes `src/reconagent/adapters/duckdb_backend.py` yang memenuhi keempat protokol di `ports.py` dan `TruthStore` memakai satu koneksi DuckDB in-memory (schema `pos`, `truth`, `recon_wh`)
- [ ] T026 Implementasi penyimpanan label di `src/reconagent/truth/store.py`: simpan/baca `truth.scenario` (`data-model.md truth.scenario.scenario_id`, `.label`, `.source_checksum`) dan `truth.scenario_anomaly` (`data-model.md truth.scenario_anomaly.anomaly_type`, maksimal 2 baris dengan tipe unik)
- [ ] T027 [P] Implementasi logging terstruktur ke stderr dengan redaksi secret di `src/reconagent/log.py` (sengaja bukan `logging.py` agar tidak tertukar dengan modul standar Python) sampai T013 lulus
- [ ] T028 Implementasi kerangka CLI di `src/reconagent/cli/main.py`: app Typer `recon`, opsi global `--json`, pemetaan exception ke exit code 0/1/2/3 sesuai `contracts/cli.md`, pesan error ramah pengguna tanpa stack trace kecuali `--debug`
- [ ] T029 Implementasi `recon db init` di `src/reconagent/cli/db.py` yang menjalankan DDL T021–T022 secara idempoten: bagian Postgres (schema, role, grant) memakai `RECON_PG_ADMIN_DSN` yang hanya dibutuhkan perintah ini; bagian BigQuery membuat tabel di dataset `recon_wh` yang sudah dibuat manual (quickstart Prasyarat) memakai kredensial writer, dan gagal dengan pesan jelas bila dataset belum ada
- [ ] T030 Fixture bersama di `tests/conftest.py`: backend DuckDB baru per tes, `GenerationConfig` kecil (20 outlet, 3 hari, 20–40 transaksi per outlet per hari) agar tes cepat

**Checkpoint**: Foundation ready — `uv run pytest` hijau untuk T008–T013, `uv run recon --help` berjalan

---

## Phase 3: User Story 1 — Membangkitkan data bersih yang identik di kedua sisi (Priority: P1) 🎯 MVP

**Goal**: Data sintetis Nusa Fuel deterministik di sumber dan salinan bersih yang cocok persis di warehouse

**Independent Test**: Generate seed 42 dua kali setelah reset → checksum identik; seed 43 → berbeda; setelah `data load`, total per tanggal-outlet-produk sumber = warehouse (quickstart §3)

### Tests for User Story 1 ⚠️

- [ ] T031 [P] [US1] Tes generator di `tests/unit/test_generator.py`: seed sama → transaksi identik, seed beda → berbeda; 20 outlet dengan 2 kode lama, dan pada kedua outlet itu sebagian transaksi setiap hari (bukan semuanya) memakai `pos_outlet_code` = kode lama sesuai `data-model.md pos.pos_transactions.pos_outlet_code`; 3 produk berharga pecahan (R5); setiap outlet punya transaksi setiap hari; ~10% transaksi di jam 00–07 WIB; liter dalam rentang `data-model.md pos.pos_transactions.liters`; format `pos.pos_transactions.transaction_id` unik
- [ ] T032 [P] [US1] Tes checksum di `tests/unit/test_checksum.py`: serialisasi kanonik sesuai `data-model.md` §5, tidak bergantung urutan input, berubah bila satu nilai berubah
- [ ] T033 [P] [US1] Tes transform bersih di `tests/unit/test_transform_clean.py`: satu `StagingRow` per transaksi, `business_date` = tanggal WIB, `load_date` = `business_date`, `batch_id` sesuai `data-model.md recon_wh.stg_pos_transactions.batch_id`, outlet kode lama dipetakan via `dim_outlet_map` ke outlet benar, input tidak dimutasi
- [ ] T034 [US1] Tes integrasi di `tests/integration/test_clean_pipeline.py` (DuckDB): generate → load → agregat `fact_sales_daily` sama persis dengan agregat sumber per tanggal-outlet-produk; `load_meta.source_checksum` = checksum sumber; generate ulang seed sama tanpa `--force` idempoten, seed lain tanpa `--force` ditolak

### Implementation for User Story 1

- [ ] T035 [P] [US1] Implementasi distribusi di `src/reconagent/synth/distributions.py`: bobot jam WIB, jumlah transaksi per outlet-hari, volume liter; semua memakai `random.Random` yang diberikan, konstanta bernama
- [ ] T036 [P] [US1] Implementasi checksum di `src/reconagent/synth/checksum.py` sampai T032 lulus
- [ ] T037 [US1] Implementasi generator di `src/reconagent/synth/generator.py`: master outlet/produk tetap (nama fiktif), transaksi deterministik per (seed, outlet, tanggal), `amount` sesuai `data-model.md pos.pos_transactions.amount`, `pos_outlet_code` sesuai `data-model.md pos.pos_transactions.pos_outlet_code`, sampai T031 lulus
- [ ] T038 [P] [US1] Implementasi extract di `src/reconagent/pipeline/extract.py`: baca master dan transaksi per batch (outlet, tanggal WIB) dari `SourceReader`
- [ ] T039 [US1] Implementasi transform bersih di `src/reconagent/pipeline/transform.py`: fungsi murni batch → `StagingRow` dan pembangun `dim_outlet_map` default, dengan titik kait daftar anomali (kosong untuk saat ini), sampai T033 lulus
- [ ] T040 [US1] Implementasi load di `src/reconagent/pipeline/load.py`: tulis `dim_outlet_map` dan `stg_pos_transactions` (WRITE_TRUNCATE), bangun `fact_sales_daily` via CTAS, tulis `load_meta` (`data-model.md recon_wh.load_meta.scenario_id`, `.source_checksum`)
- [ ] T041 [US1] Implementasi orkestrasi `load_scenario(spec)` di `src/reconagent/pipeline/__init__.py`: extract → transform → load, buat `scenario_id` opaque dan simpan label skenario bersih ke `TruthStore` (`data-model.md truth.scenario.label`), sampai T034 lulus
- [ ] T042 [US1] Implementasi `recon data generate`, `recon data load`, `recon data reset` di `src/reconagent/cli/data.py` sesuai `contracts/cli.md` (idempotensi, `--force`, output `--json`; simpan `data-model.md pos.generation_meta.seed`, `pos.generation_meta.start_date`, `pos.generation_meta.days`, `pos.generation_meta.row_count`, `pos.generation_meta.checksum`)
- [ ] T043 [US1] Tes live di `tests/live/test_live_clean.py` (marker `live`): `db init` → generate seed 42 (7 hari) → load ke Neon dan BigQuery sungguhan → total sama; role reader gagal membaca `truth.scenario` dengan `permission denied`

**Checkpoint**: US1 berfungsi sendiri — data bersih dapat dibangkitkan ulang identik dan dimuat cocok persis

---

## Phase 4: User Story 2 — Menyuntikkan anomali berlabel (Priority: P1)

**Goal**: Enam jenis anomali dapat disuntik (sendiri atau dua sekaligus) pada jalur ETL dengan label kebenaran tersimpan

**Independent Test**: Suntik tiap anomali pada data bersih → warehouse berubah sesuai tabel R6, sumber tidak berubah, label tersimpan; reset → warehouse kembali bersih (quickstart §4–5)

### Tests for User Story 2 ⚠️

- [ ] T044 [P] [US2] Tes anomali dobel di `tests/unit/anomalies/test_duplicate.py`: ~2% transaksi di ~3 outlet diduplikasi dengan `transaction_id` sama; label memuat jumlah struk dan delta; deterministik untuk `anomaly_seed` sama; input tidak dimutasi
- [ ] T045 [P] [US2] Tes anomali timezone di `tests/unit/anomalies/test_timezone_shift.py`: hanya transaksi 00.00–07.00 WIB yang `business_date`-nya berpindah ke tanggal sebelumnya
- [ ] T046 [P] [US2] Tes anomali terlambat di `tests/unit/anomalies/test_late_arrival.py`: tepat satu batch outlet-tanggal mendapat `business_date` dan `load_date` H+1
- [ ] T047 [P] [US2] Tes anomali batch gagal di `tests/unit/anomalies/test_failed_batch.py`: tepat satu batch outlet-tanggal hilang; label mencatat outlet, tanggal, delta negatif
- [ ] T048 [P] [US2] Tes anomali mapping di `tests/unit/anomalies/test_outlet_mapping.py`: satu baris `dim_outlet_map` untuk kode lama menunjuk outlet lain; total jaringan tidak berubah; outlet asal tetap punya baris di setiap tanggal (tidak pernah kosong)
- [ ] T049 [P] [US2] Tes anomali pembulatan di `tests/unit/anomalies/test_rounding.py`: `amount` dihitung dari harga yang dibulatkan; selisih per outlet-hari ≥ Rp1 dan ≤ 0,1% nilai sumber
- [ ] T050 [P] [US2] Tes registry di `tests/unit/anomalies/test_registry.py`: keenam tipe `data-model.md truth.scenario_anomaly.anomaly_type` terdaftar; dua tipe sama ditolak; kombinasi dua tipe berbeda diterapkan berurutan dan kedua label dihasilkan
- [ ] T051 [US2] Tes integrasi di `tests/integration/test_inject.py` (DuckDB): untuk setiap tipe, inject → data sumber dan checksumnya tidak berubah, warehouse berubah, label di `truth` sesuai, `stg_pos_transactions.scenario_id` opaque (tidak memuat nama anomali); reset → agregat warehouse = sumber lagi

### Implementation for User Story 2

- [ ] T052 [P] [US2] Implementasi `src/reconagent/anomalies/duplicate.py` sampai T044 lulus
- [ ] T053 [P] [US2] Implementasi `src/reconagent/anomalies/timezone_shift.py` sampai T045 lulus
- [ ] T054 [P] [US2] Implementasi `src/reconagent/anomalies/late_arrival.py` sampai T046 lulus
- [ ] T055 [P] [US2] Implementasi `src/reconagent/anomalies/failed_batch.py` sampai T047 lulus
- [ ] T056 [P] [US2] Implementasi `src/reconagent/anomalies/outlet_mapping.py` sampai T048 lulus
- [ ] T057 [P] [US2] Implementasi `src/reconagent/anomalies/rounding.py` sampai T049 lulus
- [ ] T058 [US2] Implementasi registry di `src/reconagent/anomalies/registry.py` (tipe → fungsi murni `(rows, outlet_map, rng) -> (rows, outlet_map, AnomalyLabel)`) sampai T050 lulus
- [ ] T059 [US2] Sambungkan anomali ke `src/reconagent/pipeline/transform.py` dan `load_scenario` di `src/reconagent/pipeline/__init__.py`: hitung `expected_liters_delta`/`expected_amount_delta` (`data-model.md truth.scenario_anomaly.expected_liters_delta`, `.expected_amount_delta`) dan simpan `GroundTruth` (`data-model.md truth.scenario.anomaly_seed`) sampai T051 lulus
- [ ] T060 [US2] Implementasi `recon anomaly list` dan `recon anomaly inject` di `src/reconagent/cli/anomaly.py` sesuai `contracts/cli.md` (output tanpa detail label)
- [ ] T061 [US2] Implementasi `recon scenario show` di `src/reconagent/cli/scenario.py` (role writer, default skenario aktif dari `load_meta`)

**Checkpoint**: US1 dan US2 berfungsi — skenario berlabel dapat dibuat dan direset

---

## Phase 5: User Story 3 — Profiler dan Diff menemukan selisih beserta petunjuknya (Priority: P1)

**Goal**: Profiler (agregat kedua sisi) dan Diff (selisih + 6 jenis petunjuk + query bukti) yang deterministik dan hanya-baca

**Independent Test**: Dengan fixture profil buatan tangan, setiap pemeriksa petunjuk mendeteksi polanya dan diam pada data bersih; end-to-end di DuckDB, setiap anomali menghasilkan petunjuk khasnya dan data bersih menghasilkan nol selisih (quickstart §3–4)

### Tests for User Story 3 ⚠️

- [ ] T062 [P] [US3] Tes kontrak di `tests/contract/test_diff_result_schema.py`: `DiffResult` hasil serialisasi lolos validasi `specs/001-data-foundation/contracts/diff-result.schema.json` (kasus kosong dan kasus dengan semua tipe petunjuk)
- [ ] T063 [P] [US3] Tes query Profiler di `tests/unit/test_profiler_queries.py`: setiap query netral berhasil ditranspile ke `postgres`, `bigquery`, `duckdb` dan lolos `sql_guard`
- [ ] T064 [P] [US3] Tes compare di `tests/unit/diff/test_compare.py`: delta = warehouse − sumber; ambang Rp1 / 0,001 liter (FR-019); sel hanya-di-satu-sisi dianggap nol di sisi lain; urutan berdasar |delta.amount|; setiap selisih punya dua `EvidenceQuery`
- [ ] T065 [P] [US3] Tes petunjuk `duplicate_ids` di `tests/unit/diff/hints/test_duplicate_ids.py`
- [ ] T066 [P] [US3] Tes petunjuk `hour_concentration` di `tests/unit/diff/hints/test_hour_concentration.py` (≥ 80% di jam 00–06, tidak terpicu pada sebaran merata)
- [ ] T067 [P] [US3] Tes petunjuk `date_shift_pair` di `tests/unit/diff/hints/test_date_shift_pair.py` (nilai absolut sama persis H dan H+1; tidak terpicu bila nilainya beda)
- [ ] T068 [P] [US3] Tes petunjuk `missing_batch` di `tests/unit/diff/hints/test_missing_batch.py`
- [ ] T069 [P] [US3] Tes petunjuk `offsetting_outlets` di `tests/unit/diff/hints/test_offsetting_outlets.py` (total jaringan sama, dua outlet berlawanan tanda)
- [ ] T070 [P] [US3] Tes petunjuk `small_widespread` di `tests/unit/diff/hints/test_small_widespread.py` (≥ 50% outlet-hari, setiap |selisih| ≤ 0,1%)
- [ ] T071 [US3] Tes integrasi di `tests/integration/test_profile_diff.py` (DuckDB, memakai pipeline US1–US2): data bersih → 0 selisih dan 0 petunjuk; untuk setiap anomali → selisih terdeteksi, petunjuk khas muncul, dan petunjuk terlarang tidak muncul, sesuai tabel petunjuk di `contracts/cli.md`; dua anomali pada outlet-tanggal yang sama tidak menghasilkan selisih ganda; checksum sumber ≠ `load_meta` → Profiler menolak; rentang di luar data → hasil kosong dengan pesan; anomali timezone/terlambat di tepi rentang ditandai sesuai Edge Cases di spec.md

### Implementation for User Story 3

- [ ] T072 [P] [US3] Implementasi query netral dan transpile sqlglot di `src/reconagent/profiler/queries.py`: agregat harian per tanggal-outlet-produk, agregat per jam WIB, hitung `transaction_id` duplikat di staging, sampai T063 lulus
- [ ] T073 [US3] Implementasi `src/reconagent/profiler/profiler.py`: cek checksum sumber vs `load_meta` (`data-model.md recon_wh.load_meta.source_checksum`), jalankan query lewat `SourceReader`/`WarehouseReader`, kumpulkan `scanned_bytes`, hasilkan `Profile`
- [ ] T074 [P] [US3] Konstanta ambang bernama di `src/reconagent/diff/thresholds.py` sesuai research.md R11 dan FR-019
- [ ] T075 [P] [US3] Implementasi pembuat query bukti di `src/reconagent/diff/evidence.py` (per sisi, dialek tujuan, parameter terikat, lolos `sql_guard`)
- [ ] T076 [US3] Implementasi `src/reconagent/diff/compare.py` sampai T064 lulus
- [ ] T077 [P] [US3] Implementasi `src/reconagent/diff/hints/duplicate_ids.py` sampai T065 lulus
- [ ] T078 [P] [US3] Implementasi `src/reconagent/diff/hints/hour_concentration.py` sampai T066 lulus
- [ ] T079 [P] [US3] Implementasi `src/reconagent/diff/hints/date_shift_pair.py` sampai T067 lulus
- [ ] T080 [P] [US3] Implementasi `src/reconagent/diff/hints/missing_batch.py` sampai T068 lulus
- [ ] T081 [P] [US3] Implementasi `src/reconagent/diff/hints/offsetting_outlets.py` sampai T069 lulus
- [ ] T082 [P] [US3] Implementasi `src/reconagent/diff/hints/small_widespread.py` sampai T070 lulus
- [ ] T083 [US3] Implementasi `src/reconagent/diff/diff.py`: jalankan compare dan semua pemeriksa petunjuk, susun `DiffResult` (`schema_version`, totals, `scenario_id` dari `load_meta`), sampai T062 dan T071 lulus
- [ ] T084 [US3] Implementasi `recon profile` dan `recon diff` di `src/reconagent/cli/analyze.py` sesuai `contracts/cli.md` (kredensial baca saja, `--out`, `--profile`)
- [ ] T085 [US3] Tes live di `tests/live/test_live_diff.py` (marker `live`): satu anomali di Neon + BigQuery sungguhan terdeteksi dengan petunjuk khasnya, dan dry-run melaporkan `scanned_bytes` di bawah batas

**Checkpoint**: US1–US3 berfungsi — gerbang fase dapat dibuktikan manual per anomali

---

## Phase 6: User Story 4 — Uji gerbang fase dengan satu perintah (Priority: P2)

**Goal**: `recon gate` menjalankan semua skenario untuk beberapa seed, mencocokkan dengan label, dan menulis laporan jujur

**Independent Test**: `recon gate --seeds 42` di DuckDB menghasilkan file berisi 6 skenario anomali + 1 bersih dengan status deteksi; exit 3 bila ada yang gagal

### Tests for User Story 4 ⚠️

- [ ] T086 [P] [US4] Tes laporan di `tests/unit/test_gate_report.py`: ringkasan menghitung terdeteksi, petunjuk khas, alarm palsu; `passed` hanya bila SC-001, SC-002 (≥ 28/30, diskalakan untuk jumlah seed lain), SC-003 terpenuhi; skenario gagal tetap tercatat
- [ ] T087 [US4] Tes integrasi di `tests/integration/test_gate.py` (DuckDB, 1 seed, konfigurasi kecil): 7 skenario dijalankan, file JSON ditulis, exit code 0; dengan pemeriksa petunjuk yang sengaja dibuat gagal → exit code 3 dan kegagalan tercatat

### Implementation for User Story 4

- [ ] T088 [P] [US4] Implementasi `src/reconagent/gate/report.py` (`GateScenarioResult`, `GateReport` sesuai `data-model.md` §4, penulisan JSON) sampai T086 lulus
- [ ] T089 [US4] Implementasi `src/reconagent/gate/runner.py`: per seed generate → load bersih → diff → 6× inject → diff → bandingkan dengan `TruthStore`; catat durasi per skenario; satu skenario gagal tidak menghentikan yang lain; sampai T087 lulus
- [ ] T090 [US4] Implementasi `recon gate` di `src/reconagent/cli/gate.py` sesuai `contracts/cli.md` (exit 0/3, ringkasan ke stdout)

**Checkpoint**: Semua story berfungsi — gerbang 16 Desember dapat dibuktikan dengan satu perintah

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Dokumentasi, keamanan, kinerja, dan bukti gerbang

- [ ] T091 [P] Tulis `README.md` bagian Fase 1: masalah singkat, cara setup Neon dan BigQuery sandbox, perintah quickstart, dan bagian Credits (typer, pydantic, psycopg, google-cloud-bigquery, sqlglot, duckdb, pytest, ruff, uv)
- [ ] T092 Jalankan review keamanan (agent security-reviewer) atas `src/reconagent/adapters/`, `src/reconagent/config.py`, `src/reconagent/log.py`; perbaiki semua temuan CRITICAL/HIGH
- [ ] T093 Jalankan `uv run pytest` dan pastikan cakupan ≥ 80%; tambah tes unit di `tests/unit/` untuk modul di bawah ambang
- [ ] T094 Jalankan validasi [quickstart.md](quickstart.md) §1–7 terhadap Neon dan BigQuery sungguhan; catat waktu SC-005 dan SC-006 di `bench/phase1-timings.md`
- [ ] T095 Jalankan `make gate` (5 seed) terhadap layanan sungguhan dan siapkan `bench/gate-results.json` apa adanya, termasuk kegagalan, sebagai bukti gerbang 16 Desember; commit hanya setelah pemilik repo memintanya
- [ ] T096 [P] Perbarui `ReconAgent-spec.md` bagian risiko dengan temuan sandbox tanpa DML (research.md R1) dan rencana amandemen constitution sebelum Fase 3

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: tanpa dependensi
- **Foundational (Phase 2)**: setelah Setup — MEMBLOKIR semua story
- **US1 (Phase 3)**: setelah Foundational
- **US2 (Phase 4)**: setelah US1 (memakai generator, transform, dan `load_scenario`)
- **US3 (Phase 5)**: tes dan implementasi unit (T062–T070, T072–T082) dapat dimulai setelah Foundational secara paralel dengan US1/US2; T071, T073, T083–T085 butuh US1 dan US2
- **US4 (Phase 6)**: setelah US1–US3
- **Polish (Phase 7)**: setelah semua story; T095 adalah bukti gerbang 16 Desember

### Within Each User Story

- Tugas tes ditulis dan dipastikan GAGAL sebelum implementasinya
- Model → layanan murni → adapter/orkestrasi → CLI → tes live
- Story selesai dan checkpoint tervalidasi sebelum lanjut

### Parallel Opportunities

- Setup: T003–T007
- Foundational: semua tes T008–T013; model T015–T018; DDL T021–T022; logging T027
- US1: T031–T033, lalu T035–T036 dan T038
- US2: enam pasang tes/implementasi anomali (T044–T049, lalu T052–T057)
- US3: T062–T070 (tes), T072, T074–T075, enam pemeriksa petunjuk T077–T082
- US3 unit dapat dikerjakan agent lain (mis. Gemini/Antigravity) selagi US1–US2 dikerjakan Claude

---

## Parallel Example: User Story 3

```text
# Semua tes petunjuk sekaligus:
Task: "Tes petunjuk duplicate_ids di tests/unit/diff/hints/test_duplicate_ids.py"
Task: "Tes petunjuk hour_concentration di tests/unit/diff/hints/test_hour_concentration.py"
Task: "Tes petunjuk date_shift_pair di tests/unit/diff/hints/test_date_shift_pair.py"
Task: "Tes petunjuk missing_batch di tests/unit/diff/hints/test_missing_batch.py"
Task: "Tes petunjuk offsetting_outlets di tests/unit/diff/hints/test_offsetting_outlets.py"
Task: "Tes petunjuk small_widespread di tests/unit/diff/hints/test_small_widespread.py"

# Lalu implementasinya sekaligus:
Task: "Implementasi src/reconagent/diff/hints/duplicate_ids.py"
Task: "Implementasi src/reconagent/diff/hints/hour_concentration.py"
... (empat lainnya)
```

## Parallel Example: User Story 2

```text
Task: "Tes anomali dobel di tests/unit/anomalies/test_duplicate.py"
Task: "Tes anomali timezone di tests/unit/anomalies/test_timezone_shift.py"
Task: "Tes anomali terlambat di tests/unit/anomalies/test_late_arrival.py"
Task: "Tes anomali batch gagal di tests/unit/anomalies/test_failed_batch.py"
Task: "Tes anomali mapping di tests/unit/anomalies/test_outlet_mapping.py"
Task: "Tes anomali pembulatan di tests/unit/anomalies/test_rounding.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 Setup → Phase 2 Foundational
2. Phase 3 US1 → **STOP dan validasi**: quickstart §3 (data bersih, checksum identik, total cocok)

### Incremental Delivery (target gerbang 16 Desember)

| Tanggal | Target |
| --- | --- |
| 10–11 Des | Setup + Foundational |
| 12 Des | US1 (MVP) — data bersih di Neon dan BigQuery |
| 13 Des | US2 — enam anomali berlabel |
| 14–15 Des | US3 — Profiler, Diff, enam petunjuk |
| 15 Des | US4 — `recon gate` |
| 16 Des | Polish, `make gate` di layanan sungguhan, siapkan `bench/gate-results.json` untuk di-commit atas permintaan pemilik repo |

Bila tertinggal pada 14 Des: kerjakan US3 untuk empat anomali dulu (dobel, batch gagal, terlambat,
timezone), sesuai rencana potong ruang lingkup di spesifikasi proyek.

---

## Notes

- [P] = file berbeda, tanpa dependensi pada tugas yang belum selesai
- Label [USn] memetakan tugas ke user story di spec.md
- Siapkan satu commit per tugas atau kelompok logis dengan format `<type>(<scope>): <deskripsi>`, tetapi commit dan push hanya atas permintaan pemilik repo (constitution, Alur Kerja)
- Data immutable: fungsi anomali dan transform mengembalikan objek baru
- Fungsi < 50 baris, file < 800 baris, ambang memakai konstanta bernama
