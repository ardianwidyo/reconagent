# ReconAgent: sisa langkah sampai submit

Keadaan per 18 Desember 2026. Pengembangan (spec 001–003) sudah selesai dan di-push ke `main`.
Demo live: <https://reconagent-khr3qjwnzdxx6z6jstwvd9.streamlit.app/>

Batas waktu: **fitur beku 27 Des**, gerbang demo **29 Des**, submit **30 Des** (WIB), demo harus
tetap hidup sampai **8 Jan 2027**.

## Aturan untuk agen yang mengerjakan

1. Balas dalam bahasa Indonesia. Baca `.specify/memory/constitution.md` sebelum mengubah apa pun.
2. **Jangan menampilkan, menyalin, atau meng-commit isi `.env` atau Secrets.** Repo ini publik.
3. Commit dan push hanya bila pemilik repo meminta. Push ke `main` otomatis men-deploy demo live.
4. **Database lokal dan demo live adalah database yang sama.** Perintah berikut menimpa data sumber
   atau data demo, jadi jangan dijalankan tanpa persetujuan eksplisit:
   - `uv run pytest -m live` (mengganti data sumber dengan 7 hari)
   - `recon gate`, `recon gate-agents`, `recon bench`, `recon data generate --force`, `recon db init`
5. Data demo yang benar: seed 42, mulai 2026-11-01, 30 hari, 166.204 baris, 0 selisih. Pemulihan:
   - anomali masih tertinggal: `uv run recon demo reset`
   - data sumber tertimpa: `uv run recon data generate --seed 42 --days 30 --force`, lalu
     `uv run recon demo reset`
   - verifikasi: `uv run recon health` dan `uv run recon diff --start 2026-11-01 --end 2026-11-30`
6. Windows, tanpa `make` dan Docker: pakai `uv run ...`. `uv run pytest` memakan sekitar 13 menit.
7. Centang task hanya setelah hasilnya benar-benar diperiksa. Laporkan kegagalan apa adanya.

## Langkah (kerjakan berurutan)

### 1. Cek syarat peserta (pemilik repo)
- [ ] Baca <https://zyrelyx-global-ai-hackathon.devpost.com/rules>: negara domisili yang boleh
      ikut, zona waktu deadline, dan daftar wajib submission. Kalau tidak memenuhi syarat,
      langkah lain tidak perlu dilanjutkan.

### 2. Aktifkan Langfuse (sebelum 27 Des)
Kodenya sudah ada di `src/reconagent/adapters/langfuse_tracer.py`, tetapi run CLI yang diperiksa
tidak punya `trace_url`, jadi kemungkinan key belum dipasang.
- [ ] Pemilik repo membuat proyek di Langfuse Cloud (Hobby) dan mengisi sendiri di `.env` dan
      Streamlit Secrets: `RECON_LANGFUSE_PUBLIC_KEY`, `RECON_LANGFUSE_SECRET_KEY`,
      `RECON_LANGFUSE_HOST` (sesuai region proyek), `RECON_LANGFUSE_PROJECT_ID`.
- [ ] Jalankan satu alur penuh dari halaman demo. Hanya run `demo` dan `bench` yang dibuat publik.
- [ ] Buka tautan trace di jendela incognito. Bila gagal, cek log `tracing ... skipped` dan
      kecocokan pemanggilan dengan SDK `langfuse` 5.3.0 (`start_observation`,
      `set_trace_as_public`).
- [ ] **Sebelum tautan dibagikan**, periksa isi trace: tidak boleh ada DSN, host, key, atau teks
      error mentah. Ada catatan review bahwa `src/reconagent/agents/llm.py` dapat mengirim error
      mentah ke trace publik.
- [ ] Simpan 1–2 tautan trace publik di README.

### 3. Rapikan README
- [x] Tambah diagram arsitektur (Mermaid) yang mencakup agen: Profiler → Diff → Root Cause →
      Fix Proposer → Verifier → persetujuan manusia → Executor → rekonsiliasi ulang → Reporter.
      Bagian "How it works" sekarang hanya menggambarkan lapisan data. Cocokkan dengan
      `src/reconagent/agents/graph.py`, jangan dari ingatan.
- [x] Perbaiki kalimat pembuka "(in later phases) has agents diagnose them" yang sudah usang.
- [x] Pastikan ada: masalah, cara menjalankan, hasil benchmark, Credits (tambahkan Gemini sebagai
      asisten AI bila dipakai menulis kode).
- [x] Jangan mengubah angka di antara `<!-- bench:start -->` dan `<!-- bench:end -->` dengan
      tangan. Setiap metrik harus berasal dari `bench/results.json`.

### 4. Task Fase 1 yang belum dicentang (`specs/001-data-foundation/tasks.md`)
Berkas tes sudah ada di `tests/live/`, tetapi menjalankannya menimpa data demo (aturan 4).
- [ ] Tanyakan ke pemilik repo: jalankan di database terpisah (branch Neon dan dataset BigQuery
      lain), jalankan di database demo lalu pulihkan (aturan 5), atau biarkan tidak dicentang.
- [ ] T043, T085, T094, T095 dicentang hanya bila benar-benar dijalankan dan lulus.
      `bench/gate-results.json` belum di-commit; tanyakan dulu sebelum menyentuhnya.

### 5. Opsional, hanya sebelum 27 Des
- [x] `sql_guard`: celah scoping CTE ke katalog sistem.
- [x] Penulisan BigQuery yang diulang belum idempoten (`append_rows`).
- [x] CLI mengabaikan kunci demo.
- [ ] Run sering `budget_exceeded` saat Gemini lambat: set `RECON_MAX_RUN_SECONDS=300` di
      Streamlit Secrets (tanpa ubah kode).

Setiap perbaikan: tulis tes dulu, lalu `uv run ruff check .` dan `uv run pytest` (cakupan ≥ 80%).

### 6. Gerbang 29 Des (T083)
Acuan: `specs/003-ui-executor-deploy/quickstart.md` §6.
- [x] `uv run ruff check .` dan `uv run pytest` hijau.
- [ ] Alur demo penuh berhasil di URL live: inject, rekonsiliasi, setujui, tiket GitHub, reset.
- [x] `bench/results.json` lengkap.
- [x] Keepalive hijau 24 jam terakhir: `gh run list --workflow keepalive.yml --limit 8`.
- [ ] Centang T083 di `specs/003-ui-executor-deploy/tasks.md`.

Kalau demo live menampilkan "Oh no": buka Manage app → Logs, lalu Reboot app. Jangan memuat
seluruh `state_snapshot` banyak run sekaligus di jalur halaman demo; itu penyebab crash memori
sebelumnya (perbaikan: commit `1c98284`).

### 7. Video, Devpost, submit (30 Des)
- [ ] Video sekitar 3 menit: masalah, demo end-to-end, pemulihan error, hasil benchmark.
- [ ] Halaman Devpost: diagram, link demo, link repo, link trace, daftar library/API/model.
- [ ] Buka demo sekali sebelum submit supaya tidak dalam keadaan tidur.
- [ ] Submit paling lambat 30 Des malam WIB.

### 8. Selama penjurian
- [ ] Demo, data BigQuery (sandbox dapat menghapus tabel lama; cek kedaluwarsanya), Neon, dan
      keepalive tetap hidup sampai 8 Jan 2027.
- [ ] Setelah 8 Jan 2027 (T082): hitung rasio keepalive sehat untuk 29 Des–8 Jan dengan
      `gh run list --workflow keepalive.yml --limit 100 --json conclusion,createdAt` dan catat di
      README.
