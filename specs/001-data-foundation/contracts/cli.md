# Contract: CLI `recon` (Fase 1)

Entry point: `uv run recon <group> <command> [options]`. Semua perintah:

- membaca konfigurasi dari environment / `.env` (lihat tabel di bawah) dan gagal dengan exit code
  `2` serta pesan yang menyebut variabel yang hilang bila konfigurasi tidak lengkap;
- menulis log terstruktur ke stderr (tanpa secret) dan hasil ke stdout;
- mendukung `--json` untuk output mesin (stdout berisi satu dokumen JSON);
- exit code: `0` sukses, `1` gagal operasi (koneksi, query ditolak, validasi data),
  `2` konfigurasi/argumen salah, `3` gerbang uji tidak lolos.

## Konfigurasi

| Variabel | Wajib untuk | Keterangan |
| --- | --- | --- |
| `RECON_PG_ADMIN_DSN` | db init saja | DSN pemilik database (membuat schema, role, grant). Tidak dipakai perintah lain dan tidak perlu ada di live demo |
| `RECON_PG_WRITER_DSN` | data, anomaly, gate | DSN role `recon_writer` |
| `RECON_PG_READER_DSN` | profile, diff, gate | DSN role `recon_reader` (SELECT saja pada `pos`) |
| `RECON_BQ_PROJECT` | semua kecuali `data generate` | Project BigQuery sandbox |
| `RECON_BQ_DATASET` | idem | Default `recon_wh` |
| `RECON_BQ_WRITER_CREDENTIALS` | data load, anomaly, gate | Path JSON service account loader |
| `RECON_BQ_READER_CREDENTIALS` | profile, diff, gate | Path JSON service account baca |
| `RECON_BQ_MAX_SCAN_BYTES` | opsional | Default `100000000` |

## Perintah

### `recon db init`

Membuat schema `pos` dan `truth`, tabel, role, dan grant di Postgres (memakai
`RECON_PG_ADMIN_DSN`; password role diambil dari `RECON_PG_WRITER_DSN` dan
`RECON_PG_READER_DSN`), serta tabel di dataset BigQuery `recon_wh` (memakai kredensial writer).
Dataset harus sudah dibuat manual karena service account loader hanya punya akses tingkat
dataset; bila belum ada, perintah gagal dengan pesan yang menjelaskan langkahnya. Idempoten.

### `recon data generate --seed INT [--start-date YYYY-MM-DD] [--days INT] [--force]`

Membangkitkan master data dan transaksi sumber. Bila sudah ada data dengan seed/konfigurasi
lain, gagal kecuali `--force` (menimpa). Bila seed dan konfigurasi sama, tidak melakukan apa-apa
dan melaporkan checksum yang ada (idempoten).

Output `--json`: `{"seed", "start_date", "days", "row_count", "checksum", "duration_s"}`.

### `recon data load`

Memuat data sumber ke warehouse tanpa anomali (skenario bersih), menulis `load_meta`, dan
membuat label skenario bersih di `truth`.

Output: `{"scenario_id", "row_count", "source_checksum", "duration_s"}`.

### `recon anomaly list`

Menampilkan 6 jenis anomali beserta deskripsinya.

### `recon anomaly inject TYPE [TYPE] [--anomaly-seed INT]`

Memuat ulang warehouse dari sumber dengan 1–2 anomali (`TYPE` ∈ `duplicate`, `timezone_shift`,
`late_arrival`, `failed_batch`, `outlet_mapping`, `rounding`), menyimpan label kebenaran.
Default `--anomaly-seed` = seed data. Menolak dua tipe yang sama.

Output: `{"scenario_id", "anomalies": [...], "row_count", "duration_s"}` — **tanpa** detail
label kebenaran (lihat `recon scenario show`).

### `recon data reset`

Alias `recon data load`: warehouse kembali ke skenario bersih.

### `recon scenario show [SCENARIO_ID]`

Menampilkan label kebenaran skenario (default: skenario aktif). Memakai role writer. Perintah
ini untuk operator/benchmark, tidak pernah dipanggil Profiler, Diff, atau agen.

### `recon profile --start YYYY-MM-DD --end YYYY-MM-DD [--out PATH]`

Menjalankan Profiler dengan kredensial baca. Gagal (exit 1) bila checksum sumber ≠
`load_meta.source_checksum`, atau bila dry-run query melebihi `RECON_BQ_MAX_SCAN_BYTES`.

Output: dokumen `Profile` (lihat [data-model.md](../data-model.md) §4).

### `recon diff [--profile PATH | --start ... --end ...] [--out PATH]`

Menjalankan Diff atas profil tersimpan atau langsung (memanggil Profiler). Output sesuai
[diff-result.schema.json](diff-result.schema.json). Exit 0 baik ada maupun tidak ada selisih.

### `recon gate [--seeds 42,43,44,45,46] [--out bench/gate-results.json]`

Untuk setiap seed: generate → load bersih → profile+diff → untuk setiap 6 anomali: inject →
profile+diff → cocokkan dengan label. Menulis laporan `GateReport` ke file, mencetak ringkasan.
Exit `0` bila SC-001 (semua 30 terdeteksi), SC-002 (≥ 28 petunjuk khas) dan SC-003 (0 alarm
palsu) terpenuhi; selain itu exit `3`. Kegagalan per skenario tetap dicatat, tidak menghentikan
skenario lain.

Pemetaan petunjuk per anomali. SC-002 hanya menilai kolom "khas"; kolom "terlarang" diperiksa
oleh tes integrasi (T071) agar agen Fase 2 tidak menerima sinyal menyesatkan.

| Anomali | Petunjuk khas (wajib) | Boleh ikut muncul | Terlarang |
| --- | --- | --- | --- |
| (bersih) | — | — | semua |
| `duplicate` | `duplicate_ids` | — | `missing_batch`, `date_shift_pair`, `offsetting_outlets`, `small_widespread` |
| `timezone_shift` | `hour_concentration` | — | `duplicate_ids`, `missing_batch`, `offsetting_outlets` |
| `late_arrival` | `date_shift_pair` | `missing_batch` | `duplicate_ids`, `hour_concentration`, `small_widespread` |
| `failed_batch` | `missing_batch` | — | `duplicate_ids`, `date_shift_pair`, `offsetting_outlets`, `small_widespread` |
| `outlet_mapping` | `offsetting_outlets` | — | `duplicate_ids`, `missing_batch`, `date_shift_pair` |
| `rounding` | `small_widespread` | — | `duplicate_ids`, `missing_batch`, `date_shift_pair`, `offsetting_outlets` |
