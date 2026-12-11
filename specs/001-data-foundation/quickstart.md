# Quickstart: Validasi Fase 1 (Fondasi Data)

Panduan menjalankan dan memvalidasi fitur ini dari awal. Detail perintah ada di
[contracts/cli.md](contracts/cli.md); bentuk data ada di [data-model.md](data-model.md).

## Prasyarat

- Python 3.12 dan `uv`.
- Akun Neon (free) dengan satu database. Isi di `.env` tiga DSN: `RECON_PG_ADMIN_DSN` (pemilik
  database, dari console Neon), serta `RECON_PG_WRITER_DSN` dan `RECON_PG_READER_DSN` dengan user
  `recon_writer` / `recon_reader` dan password panjang pilihan Anda (Neon menolak password lemah).
  `recon db init` membuat kedua role memakai password dari DSN tersebut.
- Project Google Cloud **tanpa billing** dengan BigQuery sandbox aktif:
  1. Buat dataset `recon_wh` lewat console BigQuery (lokasi `asia-southeast2` atau `US`).
  2. Buat dua service account: loader dan reader. Di tingkat project beri keduanya
     *BigQuery Job User*; di tingkat dataset `recon_wh` beri loader *BigQuery Data Editor* dan
     reader *BigQuery Data Viewer*.
  3. Unduh key JSON keduanya ke luar repo, lalu isi path-nya di `.env`.
- File `.env` (tidak di-commit) berisi variabel di [contracts/cli.md](contracts/cli.md#konfigurasi).
  Salin dari `.env.example`.

## 1. Tes tanpa jaringan (wajib hijau sebelum tes live)

```powershell
uv sync
uv run pytest tests/unit tests/integration tests/contract --cov=reconagent --cov-fail-under=80
```

Diharapkan: semua lulus, cakupan ≥ 80%. Termasuk tes negatif `sql_guard` (DML, multi-statement,
DDL ditolak) dan tes arsitektur (paket `profiler`/`diff` tidak mengimpor `truth`).

## 2. Siapkan infrastruktur

```powershell
uv run recon db init
```

Diharapkan: schema `pos`, `truth`, dataset `recon_wh` beserta tabelnya ada; menjalankan ulang
tidak mengubah apa pun.

## 3. Data bersih (User Story 1)

```powershell
uv run recon data generate --seed 42 --json
uv run recon data load --json
uv run recon diff --start 2026-11-01 --end 2026-11-30 --out out/clean.json
```

Diharapkan:

- `row_count` ≈ 165 ribu, `checksum` 64 heksadesimal.
- Menjalankan `data generate --seed 42` lagi mencetak checksum yang sama tanpa menulis ulang.
- `out/clean.json` memiliki `totals.discrepancy_count = 0` dan `hints = []` (SC-003).

## 4. Satu anomali (User Story 2 dan 3)

```powershell
uv run recon anomaly inject late_arrival --json
uv run recon diff --start 2026-11-01 --end 2026-11-30 --out out/late.json
uv run recon scenario show
```

Diharapkan: `out/late.json` memuat dua selisih (outlet O kurang di H, lebih di H+1, nilai sama) dan
petunjuk `date_shift_pair`; `scenario show` menampilkan outlet dan tanggal yang sama.
Ulangi untuk lima tipe lainnya dan cocokkan dengan tabel petunjuk di
[contracts/cli.md](contracts/cli.md#recon-gate---seeds-4243444546---out-benchgate-resultsjson).

## 5. Dua anomali sekaligus

```powershell
uv run recon anomaly inject duplicate rounding --json
uv run recon diff --start 2026-11-01 --end 2026-11-30
uv run recon data reset
```

Diharapkan: petunjuk `duplicate_ids` dan `small_widespread` muncul bersamaan; setelah reset, diff
kembali nol.

## 6. Gerbang fase (User Story 4, SC-001 s.d. SC-003)

```powershell
uv run recon gate --seeds 42,43,44,45,46 --out bench/gate-results.json
```

Diharapkan: exit code 0; ringkasan `detected 30/30`, `expected hints ≥ 28/30`,
`false alarms 0/5`; durasi per skenario < 2 menit (SC-006).

## 7. Tes live (opsional, butuh kredensial)

```powershell
uv run pytest -m live
```

Menjalankan alur 3–5 terhadap Neon dan BigQuery sungguhan untuk satu seed.

## Pemeriksaan keamanan cepat

- `git status` tidak menampilkan `.env` atau file kredensial JSON.
- `recon profile` dengan `RECON_PG_READER_DSN` mencoba `SELECT * FROM truth.scenario` lewat tes
  live → ditolak `permission denied`.
