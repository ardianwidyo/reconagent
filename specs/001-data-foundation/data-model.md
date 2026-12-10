# Data Model: Fondasi Data Rekonsiliasi (Fase 1)

**Feature**: [spec.md](spec.md) · **Research**: [research.md](research.md)

Semua angka uang dan liter memakai `Decimal`/`NUMERIC`, tidak pernah float (R4). Tipe ditulis
sebagai tipe logis; pemetaan dialek ada di kolom terakhir bila berbeda.

## 1. Sistem sumber (Postgres, schema `pos`)

### `pos.outlet`

| Kolom | Tipe | Aturan |
| --- | --- | --- |
| `outlet_code` | text PK | Format `NF-001` … `NF-020` |
| `legacy_code` | text null, unique | Kode lama (mis. `OLD-07`) untuk 2 outlet; dipakai anomali mapping |
| `name` | text | Fiktif, mis. "Nusa Fuel Cempaka" |
| `region` | text | Salah satu dari 4 wilayah fiktif |

### `pos.product`

| Kolom | Tipe | Aturan |
| --- | --- | --- |
| `product_code` | text PK | `N90`, `N92`, `NDSL` |
| `name` | text | `Nusa 90`, `Nusa 92`, `Nusa Diesel` |
| `price_per_liter` | decimal(12,2) | Berpecahan tetap (R5), > 0 |

### `pos.pos_transactions`

| Kolom | Tipe | Aturan |
| --- | --- | --- |
| `transaction_id` | text PK | `{outlet}-{yyyymmdd}-{seq:05d}`, unik |
| `outlet_code` | text FK → outlet | |
| `pos_outlet_code` | text | Kode yang dikirim mesin POS. Untuk outlet berkode lama, ±30% transaksi setiap hari (terminal POS lama, dipilih deterministik dari seed) memakai `legacy_code`, sisanya `outlet_code`; outlet lain selalu `outlet_code`. Dengan begitu anomali mapping tidak pernah mengosongkan satu outlet-tanggal |
| `product_code` | text FK → product | |
| `txn_ts` | timestamptz | Disimpan UTC; tanggal bisnis = tanggal WIB |
| `liters` | decimal(12,3) | 5.000–60.000 |
| `price_per_liter` | decimal(12,2) | Salinan harga produk saat transaksi |
| `amount` | decimal(16,2) | `ROUND(liters * price_per_liter, 2)` |

Indeks: `(outlet_code, txn_ts)`.

### `pos.generation_meta` (satu baris)

| Kolom | Tipe | Aturan |
| --- | --- | --- |
| `seed` | integer | |
| `start_date`, `days` | date, integer | |
| `row_count` | integer | |
| `checksum` | text | SHA-256 heksadesimal atas baris terurut (lihat §5) |
| `generated_at` | timestamptz | |

## 2. Label kebenaran (Postgres, schema `truth`, hanya `recon_writer`)

### `truth.scenario`

| Kolom | Tipe | Aturan |
| --- | --- | --- |
| `scenario_id` | text PK | Opaque, `scn_` + 8 heksadesimal; tidak memuat nama anomali agar tidak membocorkan jawaban lewat warehouse |
| `label` | text | Nama terbaca, mis. `s42-duplicate+rounding` atau `s42-clean`; hanya di schema `truth` |
| `seed` | integer | Seed data sumber |
| `anomaly_seed` | integer | Seed pemilihan baris terdampak |
| `source_checksum` | text | Harus sama dengan `pos.generation_meta.checksum` saat dibuat |
| `created_at` | timestamptz | |

### `truth.scenario_anomaly`

| Kolom | Tipe | Aturan |
| --- | --- | --- |
| `scenario_id` | text FK | |
| `anomaly_type` | enum | `duplicate`, `timezone_shift`, `late_arrival`, `failed_batch`, `outlet_mapping`, `rounding` |
| `affected_outlets` | text[] | |
| `affected_dates` | date[] | |
| `expected_liters_delta` | decimal | Warehouse − sumber, total |
| `expected_amount_delta` | decimal | Warehouse − sumber, total |
| `details` | jsonb | Mis. jumlah struk didobelkan, pasangan outlet tertukar |

Aturan: maksimal 2 baris per skenario; tipe anomali tidak boleh sama dalam satu skenario.

## 3. Warehouse (BigQuery dataset `recon_wh`)

### `recon_wh.dim_outlet_map`

| Kolom | Tipe | Aturan |
| --- | --- | --- |
| `pos_outlet_code` | STRING | Kode dari POS (termasuk kode lama) |
| `outlet_code` | STRING | Outlet tujuan di warehouse; anomali mapping mengubah satu baris |

### `recon_wh.stg_pos_transactions`

Kolom sama dengan `pos.pos_transactions` (outlet sudah dipetakan via `dim_outlet_map`), ditambah:

| Kolom | Tipe | Aturan |
| --- | --- | --- |
| `batch_id` | STRING | `{outlet_code}-{yyyymmdd}` (berdasar tanggal WIB asli) |
| `business_date` | DATE | Bersih: tanggal WIB dari `txn_ts`; diubah oleh anomali timezone/terlambat |
| `load_date` | DATE | Bersih: = `business_date` |
| `scenario_id` | STRING | Skenario yang sedang dimuat |

Tidak ada constraint unik pada `transaction_id` (BigQuery tidak menegakkannya), sehingga
anomali dobel dapat terlihat.

### `recon_wh.load_meta` (satu baris, ditimpa tiap pemuatan)

| Kolom | Tipe | Aturan |
| --- | --- | --- |
| `scenario_id` | STRING | Opaque, sama dengan `truth.scenario.scenario_id` |
| `source_checksum` | STRING | Checksum data sumber yang dimuat |
| `loaded_at` | TIMESTAMP | |

### `recon_wh.fact_sales_daily`

`CREATE OR REPLACE TABLE ... AS SELECT business_date, outlet_code, product_code,
COUNT(*) txn_count, SUM(liters) liters, SUM(amount) amount FROM stg_pos_transactions GROUP BY 1,2,3`.

## 4. Model domain (Pydantic, immutable `frozen=True`)

| Model | Field utama | Validasi |
| --- | --- | --- |
| `GenerationConfig` | seed, start_date, days, outlets=20, min_txn_per_day=150, max_txn_per_day=400 | `days` 1–90; `1 ≤ min_txn_per_day ≤ max_txn_per_day` |
| `SourceTransaction` | field `pos.pos_transactions` | `amount == round(liters*price, 2)` |
| `StagingRow` | SourceTransaction + batch_id, business_date, load_date, scenario_id | |
| `AnomalySpec` | anomaly_type, anomaly_seed, params opsional | enum valid |
| `ScenarioSpec` | seed, anomalies (0–2 AnomalySpec) | tipe unik, ≤ 2 |
| `GroundTruth` | scenario_id + daftar `AnomalyLabel` | |
| `ProfileRequest` | start_date, end_date | `start ≤ end`, rentang ≤ 90 hari |
| `ProfileCell` | business_date, outlet_code, product_code, txn_count, liters, amount | |
| `HourlyCell` | business_date, hour_wib (0–23), outlet_code, liters, amount | |
| `Profile` | request, source: list[ProfileCell], warehouse: list[ProfileCell], source_hourly, warehouse_hourly, duplicate_id_count, scanned_bytes | |
| `Discrepancy` | business_date, outlet_code, product_code, source (txn_count, liters, amount), warehouse (idem), delta (idem), evidence | `delta` = warehouse − sumber per ukuran; bentuk sama dengan `discrepancy` di skema kontrak |
| `Hint` | hint_type, entities, metrics (dict angka Decimal), evidence | `hint_type` ∈ 6 jenis R11 |
| `EvidenceQuery` | dialect (`postgres`/`bigquery`), sql, params | `sql` lolos `sql_guard` (SELECT saja) |
| `DiffResult` | run metadata, totals, discrepancies, hints | sesuai [contracts/diff-result.schema.json](contracts/diff-result.schema.json) |
| `GateScenarioResult` | scenario_id, injected types, detected (bool), expected_hints_found, duration_s | |
| `GateReport` | seeds, results, summary (counts), passed (bool) | |

## 5. Sidik jari data (checksum)

SHA-256 atas baris `pos_transactions` yang diurutkan berdasarkan `transaction_id`, setiap baris
diserialisasi sebagai `transaction_id|outlet_code|product_code|txn_ts_iso_utc|liters|price|amount`
dengan desimal dalam bentuk kanonik (tanpa nol tambahan yang berubah-ubah). Dihitung di Python
saat generate, disimpan di `generation_meta`, dan dicetak oleh CLI.

## 6. Transisi status skenario (aktif di warehouse)

```text
(kosong) --generate--> source_ready --load clean--> warehouse_clean
warehouse_clean --inject [a,b]--> warehouse_anomalous(scenario_id)
warehouse_anomalous --reset--> warehouse_clean
any --generate (seed baru)--> source_ready (warehouse dianggap usang sampai load)
```

Hanya satu skenario aktif di warehouse pada satu waktu; `stg_pos_transactions.scenario_id`
menunjukkan skenario mana yang sedang dimuat. Profiler menolak berjalan bila
`pos.generation_meta.checksum` tidak cocok dengan `recon_wh.load_meta.source_checksum`
(mencegah membandingkan data dari seed berbeda), tanpa perlu membaca schema `truth`.
