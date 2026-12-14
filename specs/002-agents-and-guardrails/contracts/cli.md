# CLI Contract: Fase 2 (`recon run` & `recon gate-agents`)

Melengkapi kontrak CLI Fase 1 (`specs/001-data-foundation/contracts/cli.md`) dengan tetap memakai
opsi global `--json` dan `--debug` serta konvensi exit code yang sama:
- `0`: sukses
- `1`: operasi gagal (error layanan, error agen tak terpulihkan, ID run tidak ditemukan)
- `2`: kesalahan konfigurasi atau argumen (env wajib hilang, rentang tanggal tidak valid)
- `3`: gerbang tidak lulus (`recon gate-agents`)

## `recon run start`

Menjalankan satu run rekonsiliasi end-to-end (Profiler + Diff → Root Cause → Fix Proposer →
Verifier) hingga status akhir (`clean`, `awaiting_approval`, `needs_manual_investigation`,
`budget_exceeded`, atau `failed`). Tidak pernah mengubah data sumber maupun warehouse.

```bash
recon [--json] run start --start YYYY-MM-DD --end YYYY-MM-DD [--out PATH]
```

- `--start`, `--end` (wajib): rentang tanggal bisnis WIB (maks 90 hari).
- `--out` (opsional): tulis JSON `RunRecord` (sesuai `run-result.schema.json`) ke file.
- Output manusia (default): ringkasan `run_id`, status akhir, linimasa langkah + durasi,
  diagnosis penyebab & tingkat keyakinan, ringkasan usulan koreksi & hasil dry-run, pemakaian
  anggaran (panggilan LLM, token, detik), serta `trace_url` (jika ada).
- Exit code: `0` untuk status selesai terkendali (`clean`, `awaiting_approval`,
  `needs_manual_investigation`, `budget_exceeded`); `1` untuk status `failed`.

## `recon run resume`

Melanjutkan run yang terputus (`running` atau `failed`) dari langkah terakhir yang belum selesai
menggunakan `run_id`.

```bash
recon [--json] run resume <RUN_ID> [--out PATH]
```

- Menolak dengan exit code `1` dan pesan jelas bila `<RUN_ID>` tidak ditemukan atau sudah berstatus
  terminal (`clean`, `awaiting_approval`, `needs_manual_investigation`, `budget_exceeded`).

## `recon run show`

Menampilkan status tersimpan, linimasa langkah, diagnosis, usulan koreksi, dan tautan trace untuk
satu `run_id`.

```bash
recon [--json] run show <RUN_ID>
```

- Exit code `1` bila `<RUN_ID>` tidak ditemukan.

## `recon run list`

Menampilkan daftar run terakhir yang tersimpan di `recon.runs`.

```bash
recon [--json] run list [--limit 20]
```

## `recon gate-agents`

Menjalankan evaluasi gerbang Fase 2 lintas skenario berlabel (6 jenis anomali × N seed + N skenario
bersih), membandingkan diagnosis terhadap label kebenaran, dan menulis laporan jujur (termasuk
seluruh kegagalan) ke file JSON.

```bash
recon [--json] gate-agents --seeds 42,43,44,45,46 --out bench/phase2-gate-results.json
```

- `--seeds`: daftar seed dipisahkan koma (default `42`).
- `--out`: path file JSON laporan `AgentGateReport`.
- Exit code: `0` jika lulus ambang gerbang (≥ 80% diagnosis benar, ≥ 80% verifikasi lolos, 0 alarm
  palsu), `3` jika tidak lulus.
