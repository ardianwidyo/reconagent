# CLI Contract: Fase 3

Perintah baru dan perintah yang diperluas pada `recon`. Konvensi Fase 1–2 tetap berlaku:
`--json` sebelum subperintah menghasilkan JSON; exit code `0` ok, `1` operasi gagal, `2`
konfigurasi atau argumen salah, `3` gerbang tidak lolos.

## `recon run approve <run_id>`

Menyetujui run `awaiting_approval` dari terminal (setara tombol "Setujui"; dicatat dengan `source = "cli"`), lalu
menjalankan Executor dan, bila dikonfigurasi, Reporter.

| Opsi | Default | Keterangan |
| --- | --- | --- |
| `--no-report` | mati | Lewati Reporter (`report.status = "skipped"`) |

Output JSON: `RunRecord` 1.1 lengkap (sesuai
[`../../002-agents-and-guardrails/contracts/run-result.schema.json`](../../002-agents-and-guardrails/contracts/run-result.schema.json)
yang diperluas dengan field Fase 3).

Exit `1` bila status bukan `awaiting_approval`, sidik koreksi berbeda, data basi, atau eksekusi
gagal. Pesan error menyebut alasannya.

## `recon run reject <run_id> [--reason TEXT]`

Menandai run `rejected`. Tidak menulis data. Exit `1` bila status bukan `awaiting_approval`.

## `recon run report <run_id>`

Membuat atau mencoba ulang GitHub Issue untuk run `resolved` atau `unresolved`. Bila issue sudah
ada, perintah tidak membuat issue baru dan hanya mencetak tautannya.

## `recon run export <run_id> --out app/replay/<name>.json`

Mengekspor run akhir (`resolved`/`unresolved`) menjadi file putar ulang sesuai
[replay-run.schema.json](replay-run.schema.json). Exit `1` bila status tidak sesuai atau isi run
memuat secret terdaftar.

## `recon demo reset`

Mengambil kunci demo, memuat ulang skenario bersih (staging dan `fact_sales_daily`), lalu
melepas kunci. Exit `1` bila kunci sedang dipegang operasi lain (pesan menyebut operasi dan
`expires_at`).

## `recon demo unlock`

Melepas kunci demo secara paksa (darurat; dicatat di log). Hanya untuk operator.

## `recon bench`

| Opsi | Default | Keterangan |
| --- | --- | --- |
| `--seeds` | `42,43,44,45,46` | Daftar seed, dipisah koma |
| `--out` | `bench/results.json` | File hasil, ditulis atomik setelah tiap skenario |
| `--resume` | mati | Lewati `scenario_key` yang sudah ada di `--out` |
| `--with-reporter` | mati | Buat issue untuk tiap run yang dieksekusi |

Menjalankan 6 anomali × seed + 1 data bersih × seed. Output JSON sesuai
[bench-results.schema.json](bench-results.schema.json). Exit `0` bila benchmark selesai,
**berapa pun angkanya** (benchmark melaporkan, tidak menggagalkan). Exit `1` hanya bila benchmark
tidak bisa berjalan, misalnya konfigurasi hilang.

`make bench` = `uv run recon bench --seeds 42,43,44,45,46 --out bench/results.json --resume`.

## `recon bench report --in bench/results.json`

Mencetak tabel Markdown hasil (metrik agregat + daftar skenario gagal) untuk disalin ke README di
antara penanda `<!-- bench:start -->` dan `<!-- bench:end -->`. Nilai target diberi label
"target".

## `recon health`

Memeriksa konfigurasi wajib, koneksi Postgres baca, tabel `stg_pos_transactions` dan
`fact_sales_daily` di BigQuery (ada dan jumlah barisnya > 0), serta status kunci demo.

Output JSON: `{"healthy": bool, "checks": [{"name": str, "ok": bool, "detail": str}]}`. Exit `1`
bila ada pemeriksaan yang gagal. `detail` tidak pernah memuat secret.
