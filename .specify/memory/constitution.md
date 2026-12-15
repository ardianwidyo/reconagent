# ReconAgent Constitution

## Core Principles

### I. Agen Hanya-Baca, Tulis Lewat Gerbang Manusia (NON-NEGOTIABLE)

- Agen berbasis LLM (Profiler, Diff, Root Cause, Fix Proposer, Verifier, Reporter) MUST hanya
  memakai kredensial baca untuk Neon Postgres dan BigQuery.
- Satu-satunya jalur tulis **koreksi** data bisnis adalah modul Executor (kode, bukan LLM), dan
  hanya ke tabel staging (melalui *load job* atau `CREATE OR REPLACE TABLE ... AS SELECT`,
  kompatibel dengan BigQuery sandbox tanpa DML). Executor MUST menolak koreksi yang belum punya
  keputusan persetujuan tercatat. Sumber persetujuan yang sah hanya: (a) manusia lewat UI;
  (b) operator manusia lewat CLI; (c) persetujuan otomatis khusus mode benchmark, yang MUST hanya
  dibuat oleh modul benchmark, MUST tidak pernah bisa dipicu dari UI publik, dan MUST ditandai
  `bench_auto` pada setiap run.
- Pemuatan data demo (generate, load, suntik anomali, reset ke kondisi bersih) dan pembangunan
  ulang ringkasan warehouse (`fact_sales_daily`) setelah Executor menerapkan koreksi adalah jalur
  ETL pipeline yang terpisah dari koreksi. Jalur ini MUST memakai transformasi pipeline yang tetap,
  MUST tidak pernah menjalankan SQL buatan LLM, dan MUST tidak pernah menulis `pos.*` maupun
  `truth.*` kecuali oleh generator data sintetis dan penyimpan label kebenaran.
- Penyimpanan status run orkestrator (schema `recon.*` di Postgres) MUST hanya ditulis oleh kode
  orkestrator deterministik dengan query terparameterisasi, tidak pernah dari SQL buatan LLM.
- Setiap SQL dari agen MUST divalidasi dengan `sqlglot`: query investigasi agen hanya `SELECT`;
  usulan koreksi hanya `CREATE OR REPLACE TABLE ... AS SELECT` dengan target tabel staging pada
  dataset warehouse (di mana isi `SELECT` di dalamnya tervalidasi hanya-baca) atau query `SELECT`
  ekstraksi batch sumber untuk `backfill_batch` ke tabel staging. Pernyataan lain (termasuk DML
  `INSERT`/`DELETE`/`MERGE`, DDL destruktif, atau target di luar staging) MUST ditolak sebelum
  diuji maupun dieksekusi.
- Setiap query BigQuery MUST di-*dry-run* lebih dulu; query yang memindai melebihi batas byte
  yang dikonfigurasi MUST ditolak.

Rasional: nilai utama ReconAgent adalah "otonom tapi aman". Satu penulisan tanpa persetujuan
merusak klaim itu dan berisiko merusak data. Persetujuan otomatis benchmark diperlukan agar metrik
"koreksi tuntas" bisa diukur ulang tanpa klik manual; penandaan `bench_auto` menjaga kejujuran
jejaknya. Pemakaian pola CTAS staging-only dan `backfill_batch`
menjaga keamanan tersebut sekaligus mematuhi batasan BigQuery sandbox gratis tanpa DML (biaya Rp0)
serta memungkinkan simulasi baca-saja oleh Verifier.

### II. Angka Deterministik, LLM Hanya Menalar

- Semua angka selisih, agregat, dan petunjuk statistik MUST dihitung oleh kode deterministik
  (Profiler dan Diff), bukan oleh LLM.
- LLM hanya MAY menalar penyebab, memilih dari kandidat penyebab yang sudah punya bukti, dan
  menyusun usulan SQL. Angka yang ditampilkan ke pengguna MUST berasal dari hasil query, bukan
  dari teks keluaran model.
- Klaim diagnosis MUST disertai query bukti yang bisa dijalankan ulang.

Rasional: LLM tidak andal untuk aritmetika dan konsisten tidaknya diagnosis bergantung pada
bukti yang sudah dihitung pasti.

### III. Kontrak Terstruktur dan Ketahanan Error

- Data antar-agen MUST memakai skema Pydantic. Output tidak valid diulang maksimal 2 kali dengan
  pesan error dikembalikan ke model; setelah itu langkah gagal secara eksplisit.
- Error 429 dan timeout MUST ditangani dengan *exponential backoff*, lalu pindah ke model
  cadangan bila tetap gagal.
- Setiap run MUST punya batas jumlah panggilan LLM, total token, dan waktu; melewati batas
  berarti run berhenti rapi dengan status `budget_exceeded`.
- Loop Verifier → Root Cause MUST dibatasi 2 kali; setelah itu status "perlu investigasi
  manual".
- Setiap run MUST punya `run_id` dan status per langkah di Postgres agar bisa dilanjutkan.
- Error DILARANG ditelan diam-diam: setiap kegagalan dicatat dengan konteks dan muncul di UI
  dengan pesan yang dapat dipahami pengguna.

Rasional: free tier Gemini sering kena rate limit; sistem harus tetap selesai atau gagal dengan
jelas, bukan menggantung.

### IV. Observability di Setiap Run

- Setiap run MUST menjadi satu trace Langfuse yang mencakup prompt, panggilan tool, token,
  latensi, retry, dan fallback.
- UI MUST menampilkan linimasa langkah agen dan tautan ke trace run tersebut.
- Log MUST terstruktur dan DILARANG memuat secret atau kredensial.

Rasional: juri menilai jejak agen; debugging multi-agen tanpa trace tidak praktis.

### V. Bukti Jujur dan Dapat Direproduksi (NON-NEGOTIABLE)

- Semua data demo dan benchmark MUST sintetis, dibuat oleh generator Python dengan *seed* tetap.
  Data klien nyata DILARANG dipakai (data free tier Gemini dapat dipakai Google).
- Setiap angka metrik yang dipublikasikan (README, Devpost, video) MUST berasal dari
  `bench/results.json` hasil `make bench` yang bisa dijalankan ulang juri.
- Hasil gagal MUST ikut dipublikasikan beserta analisis singkat. Memalsukan atau memilih-milih
  hasil benchmark DILARANG.
- Target pengembangan MUST selalu diberi label "target", tidak pernah disajikan sebagai hasil.

Rasional: aturan lomba melarang pemalsuan metrik, dan angka jujur lebih dipercaya juri.

### VI. Test-First dengan Cakupan Minimum 80%

- Fitur baru MUST mengikuti TDD: tulis tes → pastikan gagal → implementasi → tes lulus →
  refactor.
- Cakupan tes minimum 80% untuk kode Python di repo ini; CI MUST gagal bila di bawah ambang.
- Wajib ada tes unit (fungsi, validator SQL, skema), tes integrasi (Neon, BigQuery, graf
  LangGraph dengan LLM di-*mock*), dan tes alur end-to-end untuk skenario demo utama.
- Guardrail Prinsip I MUST punya tes negatif: SQL tulis dari agen, target non-staging, dan
  eksekusi tanpa persetujuan harus terbukti ditolak.
- Tes MUST deterministik: LLM di-*mock* atau direkam pada tes unit dan integrasi.

Rasional: guardrail dan perhitungan selisih adalah inti klaim keamanan dan akurasi.

### VII. Sederhana, Gratis, dan Sesuai Aturan Lomba

- Pilih solusi paling sederhana yang berfungsi (KISS, YAGNI); abstraksi baru MUST dibenarkan
  oleh kebutuhan nyata saat ini.
- Komponen MUST memakai layanan dengan versi gratis tanpa kartu kredit (biaya target Rp0).
  Menambah layanan berbayar memerlukan amandemen constitution ini.
- Semua kode, prompt, dan aset inti MUST dibuat dalam periode lomba (1–31 Desember 2026); kode
  dari proyek lama DILARANG disalin.
- Setiap library, API, dan model pihak ketiga MUST dicantumkan di bagian Credits README.
- Data immutable: fungsi MUST mengembalikan objek baru alih-alih memutasi argumen.
- Fungsi < 50 baris, file < 800 baris, nesting ≤ 4 level; nilai ambang memakai konstanta atau
  konfigurasi bernama, bukan angka ajaib.

Rasional: waktu tiga minggu dan anggaran nol menuntut ruang lingkup ketat; pelanggaran aturan
lomba berarti diskualifikasi.

## Batasan Teknologi dan Keamanan

- Stack baku: Python 3.12, LangGraph, Gemini API (free tier, AI Studio), Neon Postgres,
  BigQuery sandbox, sqlglot, Pydantic, Langfuse Cloud (Hobby), Streamlit, Render (web
  service Docker, paket gratis), GitHub Issues API, GitHub Actions. Mengganti komponen stack MUST dicatat di plan
  fitur beserta alasannya.
- Secret MUST disimpan di environment variable, environment Render (secret yang tidak
  disinkronkan dari repo), atau GitHub
  Secrets. Secret DILARANG di-commit; `.env` sudah ada di `.gitignore`. Aplikasi MUST
  memvalidasi keberadaan secret wajib saat start dan gagal dengan pesan jelas.
- Kredensial dipisah: service account baca untuk agen; kredensial tulis warehouse hanya untuk
  Executor dan pipeline ETL. Komponen agen LLM MUST tidak pernah menerimanya.
- Semua input dari luar (input UI, respons API, output LLM) MUST divalidasi di batas sistem.
- UI MUST membatasi jumlah run per jam untuk melindungi kuota free tier.
- Live demo dan data BigQuery MUST tetap hidup sampai 8 Januari 2027 (akhir penjurian).

## Alur Kerja Pengembangan dan Quality Gate

- Tiap fase rencana kerja menjadi satu fitur Spec Kit: `/speckit-specify` → (`/speckit-clarify`)
  → `/speckit-plan` → `/speckit-tasks` → (`/speckit-analyze`) → `/speckit-implement`.
- Gerbang fase: 16 Des (Diff menemukan 6 jenis anomali), 23 Des (run end-to-end lokal),
  29 Des (live demo stabil), 30 Des (submit). Bila gerbang 23 Des meleset, ruang lingkup MUST
  dipotong menjadi 4 jenis anomali dan Reporter ditunda.
- Fitur dibekukan 27 Desember 2026; setelahnya hanya perbaikan bug, deploy, benchmark, video.
- Commit memakai format `<type>(<scope>): <deskripsi>` (feat, fix, refactor, docs, test, chore,
  perf, ci). Commit dan push hanya atas permintaan pemilik repo.
- Sebelum merge, perubahan MUST direview; kode yang menyentuh guardrail SQL, kredensial, atau
  input pengguna MUST melalui review keamanan. Temuan CRITICAL memblokir merge.
- CI MUST menjalankan lint, tes dengan ambang cakupan 80%, dan benchmark mini pada setiap push.

## Governance

- Constitution ini mengungguli praktik dan preferensi lain di repo. Bila bertentangan, ikuti
  constitution atau amandemen dulu.
- Setiap `plan.md` MUST memuat "Constitution Check" terhadap Prinsip I–VII; pelanggaran harus
  dicatat di tabel Complexity Tracking beserta alasan dan alternatif yang ditolak.
- Amandemen dilakukan lewat `/speckit-constitution`, dicatat dalam commit tersendiri
  (`docs: amend constitution to vX.Y.Z ...`), dan disetujui pemilik repo.
- Versi mengikuti semantic versioning: MAJOR untuk penghapusan atau pendefinisian ulang prinsip,
  MINOR untuk prinsip atau bagian baru, PATCH untuk klarifikasi redaksi.
- Kepatuhan ditinjau di setiap review PR dan sekali lagi sebelum submit 30 Desember 2026.
- File instruksi runtime untuk agen AI (`CLAUDE.md`, `GEMINI.md`, `AGENTS.md`,
  `.github/copilot-instructions.md`), bila dibuat, MUST konsisten dengan dokumen ini dan
  merujuknya alih-alih menyalin isinya.

**Version**: 1.2.2 | **Ratified**: 2026-12-10 | **Last Amended**: 2026-12-15
