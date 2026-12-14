# Quickstart: Validasi Fase 3

Panduan ini membuktikan Fase 3 berjalan end-to-end. Detail perintah ada di
[contracts/cli.md](contracts/cli.md), elemen halaman di [contracts/ui.md](contracts/ui.md), dan
model data di [data-model.md](data-model.md).

## 0. Prasyarat

- Penyiapan Fase 1–2 sudah selesai (`specs/001-data-foundation/quickstart.md`,
  `specs/002-agents-and-guardrails/quickstart.md`): Neon, BigQuery sandbox, Gemini, dan Langfuse.
- Variabel baru di `.env` (lihat `.env.example`):
  - `RECON_GITHUB_TOKEN`: *fine-grained token*, hanya repo ini, izin **Issues: Read and write**.
  - `RECON_GITHUB_REPO`: `owner/reconagent`.
  - Opsional: `RECON_DEMO_RUNS_PER_HOUR` (6), `RECON_DEMO_LOCK_SECONDS` (300),
    `RECON_LANGFUSE_PROJECT_ID`.
  - Khusus Space: `RECON_BQ_READER_CREDENTIALS_JSON` dan `RECON_BQ_WRITER_CREDENTIALS_JSON`
    (isi JSON) sebagai pengganti path file.
- Jalankan migrasi skema: `uv run recon db init`.

## 1. Tes offline (tanpa jaringan)

```bash
uv sync
uv run ruff check .
uv run pytest            # termasuk Executor, Reporter (HTTP tiruan), UI AppTest, bench mini
```

Hasil yang diharapkan: semua tes lulus dan cakupan ≥ 80%. Tes negatif Executor (SC-003) ada di
`tests/integration/test_executor_guardrails.py`.

## 2. Alur Executor lewat CLI (layanan nyata)

```bash
uv run recon demo reset
uv run recon anomaly inject duplicate
uv run recon --json run start --start 2026-11-01 --end 2026-11-30 --out out/run.json
# status: awaiting_approval
uv run recon --json run approve <run_id>
```

Yang diharapkan:
- status akhir `resolved`; `execution.after_diff.totals.discrepancy_count == 0`;
- `report.status == "created"` dengan `issue_url` yang bisa dibuka;
- `uv run recon diff --start 2026-11-01 --end 2026-11-30` tidak menemukan selisih;
- data Postgres `pos.*` tidak berubah (checksum `generation_meta` sama seperti sebelumnya).

Ulangi untuk `failed_batch` (jalur `backfill_batch`) dan satu pasangan anomali, misalnya
`late_arrival timezone_shift`.

Uji negatif cepat:
- `recon run approve <run_id>` kedua kali → exit `1`, pesan "status bukan awaiting_approval".
- Jalankan run, lalu `recon demo reset`, lalu `recon run approve <run_id>` → `execution_failed`,
  alasan "data berubah sejak verifikasi".
- `recon run reject <run_id> --reason "uji"` → `rejected`; staging tidak berubah.

## 3. UI lokal

```bash
uv run streamlit run app/streamlit_app.py
```

Ikuti alur di [contracts/ui.md](contracts/ui.md): suntik 1 anomali → Jalankan rekonsiliasi →
linimasa bertambah selama run → Setujui → selisih sebelum/sesudah → tautan issue. Lalu:
- muat ulang halaman di tengah run: linimasa tetap tampil (`?run=` di URL);
- buka tab kedua saat run berjalan: tombol nonaktif dan pesan "Demo sedang dipakai" tampil;
- set `RECON_DEMO_RUNS_PER_HOUR=1`, jalankan dua run: run kedua ditolak dengan waktu coba lagi;
- kosongkan `RECON_GEMINI_API_KEY` lalu buka **Putar ulang run tersimpan**: rekaman tampil < 10 detik.

## 4. Benchmark resmi

```bash
make bench                       # recon bench ... --resume, menulis bench/results.json
uv run recon bench report --in bench/results.json
```

Yang diharapkan: file valid terhadap
[bench-results.schema.json](contracts/bench-results.schema.json), berisi 35 skenario. Bila
benchmark terhenti karena kuota, jalankan `make bench` lagi untuk melanjutkannya. Salin tabel ke
README di antara `<!-- bench:start -->` dan `<!-- bench:end -->`, lalu jalankan
`uv run pytest tests/contract/test_readme_bench.py --no-cov`. Tes ini harus lulus (SC-005).

## 5. Deploy dan pemeriksaan kesehatan

1. Buat Space Docker di Hugging Face dan isi Secrets `RECON_*` (gunakan varian `*_JSON` untuk
   kunci BigQuery).
2. Jalankan workflow **deploy-space** (manual) di GitHub Actions.
3. Buka URL Space di peramban privat tanpa login dan ulangi alur §3.
4. Ekspor satu run `resolved` untuk putar ulang:
   `uv run recon run export <run_id> --out app/replay/demo-duplicate.json`, lalu deploy ulang.
5. Jalankan workflow **keepalive** secara manual. Hasil yang diharapkan: hijau, dan
   `recon health --json` menampilkan `healthy: true`.

Pemulihan bila demo rusak: lihat `docs/runbook.md`.

## 6. Gerbang 29 Desember

Gerbang lolos bila: §1 hijau; §2 `resolved` untuk keenam jenis anomali; §3 berhasil di URL publik;
§4 menghasilkan `bench/results.json` lengkap; dan workflow keepalive hijau selama 24 jam terakhir.
