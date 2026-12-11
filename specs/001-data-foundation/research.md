# Research: Fondasi Data Rekonsiliasi (Fase 1)

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md) · **Date**: 2026-12-10

Setiap keputusan ditulis dengan format Decision / Rationale / Alternatives considered.

## R1. Cara menulis ke BigQuery sandbox

- **Decision**: Muat staging dengan **load job** (`WRITE_TRUNCATE`) dari NDJSON di memori, lalu
  susun `fact_sales_daily` dengan **query job** `CREATE OR REPLACE TABLE ... AS SELECT`. Bila DDL
  ditolak di sandbox, fallback ke query job dengan `destination` + `WRITE_TRUNCATE`.
- **Rationale**: Dokumentasi resmi menyatakan sandbox **tidak mendukung DML dan streaming insert**
  (error `billingNotEnabled`). Load job dan query job biasa didukung dan gratis. `WRITE_TRUNCATE`
  membuat setiap pemuatan idempoten, sehingga "reset" = memuat ulang skenario bersih.
- **Alternatives considered**: `INSERT`/`MERGE` (tidak didukung sandbox); streaming insert
  (tidak didukung, dan bentrok dengan DML); Storage Write API (lebih rumit, tidak perlu untuk
  volume ini).
- **Dampak ke fase berikutnya (RISIKO)**: Constitution Prinsip I mengizinkan koreksi berupa
  `INSERT`/`DELETE`/`MERGE`, padahal sandbox menolak DML. Sebelum Fase 3 perlu keputusan:
  (a) Executor menerjemahkan koreksi menjadi `CREATE OR REPLACE TABLE ... AS SELECT` pada tabel
  staging, atau (b) mengaktifkan billing (butuh kartu kredit, melanggar target Rp0). Keputusan (a)
  memerlukan amandemen constitution (PATCH/MINOR). Dicatat di sini agar tidak terlupa.
- Sumber: <https://docs.cloud.google.com/bigquery/docs/sandbox>,
  <https://docs.cloud.google.com/bigquery/docs/data-manipulation-language>.

## R2. Satu set SQL untuk tiga dialek (Postgres, BigQuery, tes lokal)

- **Decision**: Query Profiler dan query bukti dibangun oleh satu modul (`profiler/queries.py`);
  hanya ekspresi waktu WIB yang berbeda per dialek, dan setiap hasil divalidasi dengan **sqlglot**
  (rencana awal transpile otomatis dibatalkan karena penanganan zona waktunya tidak andal). Tes unit
  dan integrasi lokal memakai
  **DuckDB in-memory** (dependency dev saja) sebagai pengganti kedua sisi.
- **Rationale**: sqlglot sudah wajib di stack (validasi SQL). DuckDB membuat tes Profiler/Diff
  cepat, deterministik, tanpa jaringan dan tanpa kuota, sehingga cakupan 80% realistis.
- **Alternatives considered**: hitung agregat di Python (menarik ratusan ribu baris lewat
  jaringan, dan "query bukti" tidak lagi mencerminkan hitungan sebenarnya); emulator BigQuery
  pihak ketiga (tidak resmi, berat); testcontainers Postgres (butuh Docker di Windows, lambat).

## R3. Akses Postgres (Neon)

- **Decision**: `psycopg` v3 (`psycopg[binary]`), muat data sumber dengan `COPY ... FROM STDIN`.
  Dua role: `recon_writer` (generator) dan `recon_reader` (Profiler/Diff, hanya `SELECT` pada
  schema `pos`; tanpa akses ke schema `truth`).
- **Rationale**: COPY memuat ~165 ribu baris dalam hitungan detik. Pemisahan role menegakkan
  Prinsip I dan FR-014/FR-026 di tingkat database, bukan hanya konvensi kode.
- **Alternatives considered**: SQLAlchemy ORM (abstraksi berlebih untuk beberapa query);
  `executemany` INSERT (jauh lebih lambat di koneksi jarak jauh).

## R4. Aritmetika uang dan liter

- **Decision**: Python `Decimal` di seluruh kode; `NUMERIC(12,3)` liter, `NUMERIC(12,2)` harga per
  liter, `NUMERIC(16,2)` nilai rupiah di Postgres; `NUMERIC` di BigQuery. Nilai dikirim ke
  BigQuery sebagai string desimal. `amount = ROUND(liters * price, 2)` dihitung sekali di
  generator dan disalin apa adanya oleh pipeline bersih.
- **Rationale**: tanpa float, data bersih cocok persis sehingga ambang selisih Rp1/0,001 liter
  (FR-019) tidak menghasilkan alarm palsu.
- **Alternatives considered**: float + toleransi relatif (menyamarkan anomali pembulatan yang
  memang kecil); integer sen (membingungkan saat dibaca juri).

## R5. Harga per liter dan anomali pembulatan

- **Decision**: Tiga produk fiktif dengan harga berpecahan tetap (mis. `Nusa 90` Rp10.150,75,
  `Nusa 92` Rp12.480,30, `Nusa Diesel` Rp6.920,85). Anomali pembulatan: warehouse menghitung
  `ROUND(ROUND(price, 0) * liters, 2)`.
- **Rationale**: pecahan yang tetap per produk menghasilkan bias satu arah (±0,15–0,30 per liter),
  sehingga selisih per outlet-hari kira-kira Rp1.000–2.000: di atas ambang Rp1, tetapi < 0,1%
  dari omzet, cocok dengan pola "kecil merata".
- **Alternatives considered**: harga bulat (pembulatan tidak berefek); pecahan acak per
  transaksi (bias saling meniadakan, sulit dideteksi secara stabil).

## R6. Lokasi penyuntikan anomali

- **Decision**: Anomali adalah **fungsi murni** pada jalur ETL di Python:
  `extract (Postgres) → transform (+anomali) → load (BigQuery)`. Setiap anomali menerima baris
  batch dan `random.Random(seed)` khusus, lalu mengembalikan daftar baris baru plus label
  kebenaran; tidak ada mutasi.
- **Rationale**: anomali di ETL meniru dunia nyata (sumber benar, pipeline salah), memenuhi
  FR-011 (sumber tidak berubah), dan mudah dites unit tanpa database.
- **Alternatives considered**: mengubah tabel BigQuery setelah dimuat (butuh DML, tidak
  didukung sandbox); mengubah data sumber (melanggar FR-011).

Pemetaan efek per anomali di sisi staging:

| Anomali | Transformasi pada batch |
| --- | --- |
| Transaksi dobel | Pilih ~2% transaksi di ~3 outlet; baris diduplikasi dengan `transaction_id` sama |
| Pergeseran timezone | `business_date = DATE(txn_ts AT UTC)` untuk semua batch (bukan WIB) |
| Data terlambat | Satu batch (outlet O, tanggal H): `business_date = H+1`, `load_date = H+1` |
| Batch gagal dimuat | Satu batch (outlet O, tanggal H) dibuang seluruhnya |
| Mapping master salah | Baris dengan kode lama (±30% transaksi outlet itu per hari) dipetakan ke outlet lain di tabel mapping ETL; outlet asal tidak pernah kosong |
| Pembulatan | `amount = ROUND(ROUND(price,0) * liters, 2)` untuk semua baris |

## R7. Penyimpanan label kebenaran

- **Decision**: Schema Postgres `truth`, tabel `scenario` dan `scenario_anomaly`, hanya dapat
  diakses `recon_writer`. Gerbang uji membaca label dengan role writer; Profiler/Diff memakai
  `recon_reader`, yang tidak punya `USAGE` pada schema itu. Tambahan: tes arsitektur memastikan
  paket `profiler` dan `diff` tidak mengimpor modul `truth`.
- **Rationale**: FR-014 ditegakkan oleh izin database dan oleh tes, bukan sekadar disiplin.
  Postgres juga akan menjadi state store di Fase 2, jadi tidak ada layanan baru.
- **Alternatives considered**: file JSON lokal (tidak ikut ke live demo di Fase 3, mudah terbaca
  komponen lain); tabel BigQuery (dapat dibaca service account agen).

## R8. Pembatas byte pindaian BigQuery

- **Decision**: Setiap query BigQuery dijalankan dulu dengan `dry_run=True`; tolak bila
  `total_bytes_processed > RECON_BQ_MAX_SCAN_BYTES` (default 100 MB). Query sungguhan juga diberi
  `maximum_bytes_billed` dengan nilai yang sama sebagai pengaman kedua.
- **Rationale**: Prinsip I. Data 30 hari ~16 MB, jadi 100 MB memberi ruang 6× tanpa membuka
  peluang query liar.
- **Alternatives considered**: hanya `maximum_bytes_billed` (gagal setelah query dikirim, pesan
  kurang jelas); tanpa batas (melanggar constitution).

## R9. Validasi SQL

- **Decision**: Modul `sql_guard` memakai sqlglot: parse, pastikan tepat satu statement, dan
  bertipe `SELECT` (atau `WITH ... SELECT`). Semua query Profiler dan query bukti melewatinya.
  Perintah tulis milik perkakas penyiapan data (generator, loader) memakai jalur adapter terpisah
  yang tidak tersedia bagi Profiler/Diff.
- **Rationale**: dipakai ulang langsung oleh agen di Fase 2; tes negatif sudah bisa ditulis
  sekarang (Prinsip VI).
- **Alternatives considered**: regex (mudah dikelabui dengan komentar atau multi-statement).

## R10. CLI, konfigurasi, dan packaging

- **Decision**: `uv` + `pyproject.toml`, layout `src/reconagent/`. CLI **Typer** dengan entry point
  `recon`. Konfigurasi lewat **pydantic-settings** dari environment/`.env` (prefix `RECON_`),
  divalidasi saat start. `Makefile` tipis (`make gate`, `make test`) untuk juri dan CI Linux;
  di Windows, perintah utamanya `uv run recon ...`.
- **Rationale**: uv sudah terpasang dan cepat; Typer memberi bantuan CLI otomatis; validasi
  settings memenuhi FR-025.
- **Alternatives considered**: argparse (lebih banyak boilerplate); Poetry (lebih lambat, tidak
  menambah nilai).

## R11. Algoritma petunjuk Diff (deterministik)

Semua ambang adalah konstanta bernama di `diff/thresholds.py`.

| Petunjuk | Aturan |
| --- | --- |
| `duplicate_ids` | Jumlah `transaction_id` dengan count > 1 di staging > 0 |
| `hour_concentration` | ≥ 80% dari total |selisih rupiah| per jam berada di jam 00–06 WIB |
| `date_shift_pair` | (outlet, produk, H) negatif dan (outlet, produk, H+1) positif dengan nilai absolut sama persis |
| `missing_batch` | outlet-tanggal punya transaksi di sumber, 0 baris di warehouse |
| `offsetting_outlets` | Total jaringan per tanggal-produk sama, dan ada dua outlet dengan selisih berlawanan tanda dan nilai absolut sama |
| `small_widespread` | ≥ 50% outlet-hari memiliki selisih kecil (≥ Rp1 dan ≤ 0,1% dari nilai sumbernya); outlet-hari dengan selisih besar akibat anomali lain tidak membatalkan petunjuk |

Timezone **tidak** menghasilkan pasangan bernilai sama: selisih hari D adalah
`dini_hari(D+1) − dini_hari(D)`, kecil dan tersebar di semua outlet; pembedanya adalah
`hour_concentration`. Data terlambat menghasilkan satu `date_shift_pair` dengan nilai = total satu
hari outlet itu, dan sekaligus `missing_batch` pada hari H (outlet-tanggal itu memang kosong).
Kombinasi petunjuk yang boleh dan tidak boleh muncul per anomali ada di
[contracts/cli.md](contracts/cli.md). Penafsiran pola adalah tugas Root Cause Agent (Fase 2),
bukan Diff (FR-021).

## R12. Data volume dan distribusi

- **Decision**: 20 outlet, 3 produk, 30 hari (default mulai 2026-11-01), 150–400 transaksi per
  outlet per hari (≈165 ribu baris). Distribusi jam WIB berbobot dengan ~10% transaksi di
  00.00–07.00. Volume liter per transaksi 5–60 liter (motor/mobil/truk).
- **Rationale**: cukup untuk pola statistik yang jelas; sekitar 16 MB di warehouse, jauh di bawah
  10 GiB penyimpanan sandbox dan 0,5 GB Neon free.
- **Alternatives considered**: 90 hari (tidak menambah nilai demo, memperlambat gerbang uji).

## R13. Pengujian

- **Decision**: `pytest` + `pytest-cov` (ambang `--cov-fail-under=80`). Tiga lapis:
  `tests/unit` (generator, anomali, hints, sql_guard; tanpa I/O), `tests/integration`
  (pipeline + Profiler + Diff end-to-end pada DuckDB), `tests/live` (Neon + BigQuery sungguhan,
  ditandai `@pytest.mark.live`, hanya jalan bila kredensial ada). `tests/contract` memvalidasi
  output Diff terhadap JSON Schema di `contracts/`.
- **Rationale**: tes cepat dan deterministik di CI tanpa secret; tes live membuktikan
  integrasi sungguhan sebelum gerbang 16 Desember.
- **Alternatives considered**: hanya tes live (lambat, menghabiskan kuota, rapuh di CI).
