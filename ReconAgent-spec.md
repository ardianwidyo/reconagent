# ReconAgent – Spesifikasi & Rencana Kerja

Zyrelyx Global AI Hackathon (Devpost) · per 10 Desember 2026 · Ardian

## Ringkasan

ReconAgent adalah sistem multi-agen yang mencocokkan data transaksi di sistem sumber (POS) dengan data di warehouse BigQuery, menemukan selisihnya, mendiagnosis penyebabnya, lalu mengusulkan perbaikan yang sudah diuji lewat *dry-run*. Semua perbaikan menunggu persetujuan manusia sebelum dijalankan.

**Masalah:** di proyek data enterprise, angka dashboard sering tidak sama dengan sistem sumber. Menelusurinya manual butuh berjam-jam: cek duplikat, timezone, data terlambat, master data salah.

**Nilai jual ke juri:**

- Otonom tapi aman: agen bekerja sendiri dari deteksi sampai usulan perbaikan, dengan gerbang persetujuan manusia sebelum menulis data.
- Tahan error: output terstruktur, *retry/backoff*, model cadangan, batas biaya per run, dan semua langkah terekam sebagai jejak eksekusi.
- Bukti terukur dan jujur: benchmark skenario anomali yang bisa dijalankan ulang oleh juri, hasilnya dipublikasikan apa adanya.
- Biaya Rp0: seluruh stack memakai layanan versi gratis.

## Batasan lomba yang mempengaruhi desain

Semua kode inti harus dibuat baru antara 1 dan 31 Desember 2026, jadi tidak ada kode yang diambil dari proyek lama. Sumber: [halaman aturan Zyrelyx](https://zyrelyx-global-ai-hackathon.devpost.com/rules).

| Aturan | Dampak ke desain |
| --- | --- |
| Kode, prompt, dan aset dibuat dalam periode lomba | Repo baru dibuat setelah tanggal ini; commit history jadi bukti |
| Library, API publik, dan model boleh, asal dikreditkan | Bagian Credits di README dan di halaman Devpost |
| Dilarang memalsukan benchmark, metrik, atau hasil demo | Semua angka berasal dari skrip benchmark yang bisa dijalankan ulang |
| Juri memeriksa kode, deployment live, jejak agen, dan video | Live demo publik, trace Langfuse yang bisa dibuka, video sekitar 3 menit |
| Submission tidak lengkap bisa didiskualifikasi | Checklist submission di akhir dokumen ini |
| Penjurian 1–8 Januari 2027 | Live demo dan data BigQuery harus tetap hidup sampai 8 Januari |

Satu hal yang masih perlu dicek: syarat kelayakan peserta (negara domisili) di sidebar halaman utama lomba.

## Skenario demo dan data sintetis

Demo memakai jaringan ritel BBM fiktif bernama "Nusa Fuel" dengan 20 outlet. Seluruh datanya dibuat oleh generator Python dengan *seed* tetap, sehingga tidak ada data klien yang dipakai dan juri bisa membuat ulang data yang sama persis.

**Dua sisi data:**

- Sumber: tabel `pos_transactions` di Neon Postgres, berisi transaksi per struk.
- Target: tabel `fact_sales_daily` di BigQuery sandbox, hasil pipeline ETL harian sederhana.

**Enam jenis anomali yang bisa disuntikkan:**

| Anomali | Cara disuntikkan | Petunjuk yang harus ditemukan agen |
| --- | --- | --- |
| Transaksi dobel | Sebagian struk dimuat dua kali ke target | `transaction_id` muncul lebih dari sekali di staging |
| Pergeseran timezone | Transaksi 00.00–07.00 WIB dicatat dengan tanggal UTC | Selisih menumpuk di jam dini hari dan berpindah ke tanggal sebelumnya |
| Data terlambat | Batch satu outlet masuk sehari kemudian | Kurang di hari H, lebih di hari H+1 dengan jumlah sama |
| Batch gagal dimuat | Satu file batch tidak pernah masuk | Satu outlet dan satu tanggal kosong di target |
| Mapping master data salah | Kode outlet lama dipetakan ke outlet lain | Total jaringan cocok, tapi dua outlet selisih berlawanan tanda |
| Pembulatan | Harga per liter dibulatkan sebelum dikalikan volume | Selisih kecil tapi merata di semua outlet |

**Alur demo (sekitar 3 menit):**

1. Pengguna menekan "Suntik anomali" lalu memilih satu atau dua jenis anomali.
2. Pengguna menekan "Jalankan rekonsiliasi"; layar menampilkan langkah setiap agen secara langsung.
3. Agen menyajikan selisih, penyebab beserta bukti query, dan usulan SQL koreksi dengan hasil *dry-run*.
4. Pengguna menyetujui; koreksi dijalankan di dataset staging, lalu rekonsiliasi ulang menunjukkan selisih nol.
5. Tiket GitHub Issue terbuat otomatis, dan trace lengkapnya bisa dibuka di Langfuse.

## Arsitektur multi-agen

Satu run rekonsiliasi melewati delapan langkah: dua langkah pertama adalah kode deterministik, tiga langkah berikutnya memakai LLM, lalu manusia memutuskan sebelum data diubah. Run bisa dipicu dari tombol di UI atau jadwal harian.

```mermaid
flowchart LR
    P["1 Profiler (kode)<br/>agregat sumber vs target"] --> D["2 Diff (kode)<br/>drill-down tanggal, outlet, produk"]
    D --> R["3 Root Cause (LLM)<br/>uji hipotesis lewat query read-only"]
    R --> F["4 Fix Proposer (LLM)<br/>SQL koreksi + dry-run BigQuery"]
    F --> V["5 Verifier<br/>cek bukti, simulasi selisih jadi nol"]
    V -- "bukti kurang, maks 2x" --> R
    V -- lolos --> A["6 Approval manusia<br/>setujui atau tolak di UI"]
    A -- disetujui --> E["7 Executor<br/>jalankan SQL ke dataset staging"]
    E --> RP["8 Reporter<br/>GitHub Issue + ringkasan run"]

    subgraph Tools["Tool dan data (agen 1–5 hanya baca)"]
        NEON[(Neon Postgres)]
        BQ[(BigQuery sandbox)]
        GEM[Gemini API]
        LF[Langfuse trace]
    end
    E -- "satu-satunya jalur tulis" --> BQ
```

Verifier mengembalikan diagnosis ke Root Cause Agent jika buktinya kurang, maksimal dua kali; setelah itu run berhenti dengan status "perlu investigasi manual".

**Peran tiap komponen**

| Komponen | Jenis | Input → output |
| --- | --- | --- |
| Profiler | Kode | Rentang tanggal → agregat per tanggal, outlet, produk di kedua sisi |
| Diff | Kode | Dua agregat → daftar selisih beserta petunjuk statistik (jam, outlet, tanda selisih) |
| Root Cause Agent | LLM + tool | Daftar selisih → penyebab, tingkat keyakinan, dan query bukti |
| Fix Proposer | LLM + tool | Penyebab → SQL koreksi, hasil dry-run, estimasi baris terdampak |
| Verifier | LLM + kode | Diagnosis dan koreksi → lolos atau kembali ke Root Cause dengan alasan |
| Approval manusia | UI | Ringkasan dan SQL → setuju atau tolak |
| Executor | Kode | SQL yang disetujui → dijalankan di dataset staging, lalu rekonsiliasi ulang |
| Reporter | LLM + API | Seluruh run → GitHub Issue berisi ringkasan, bukti, dan link trace |

## Guardrail, ketahanan error, dan observability

Agen hanya boleh membaca data; satu-satunya jalan untuk menulis adalah SQL koreksi yang lolos validasi dan disetujui manusia, dan itu pun hanya ke dataset staging.

**Guardrail data**

- Kredensial terpisah: service account agen hanya punya akses baca; akses tulis staging dipegang modul eksekutor, bukan LLM.
- Validasi SQL dengan `sqlglot`: agen hanya boleh `SELECT`; usulan koreksi hanya boleh `INSERT`, `DELETE`, atau `MERGE` ke dataset staging.
- Setiap query BigQuery di-*dry-run* dulu; query yang memindai lebih dari batas byte yang ditentukan ditolak.
- Angka selisih dihitung oleh kode deterministik, bukan oleh LLM. LLM hanya menalar penyebab dan menyusun usulan.

**Ketahanan error**

- Output antar-agen memakai skema Pydantic; output yang tidak valid diulang maksimal dua kali dengan pesan error dikembalikan ke model.
- Error 429 dan timeout ditangani dengan *exponential backoff*; jika tetap gagal, pindah ke model cadangan yang lebih ringan.
- Batas per run: jumlah panggilan LLM, total token, dan waktu. Run yang melewati batas berhenti rapi dengan status `budget_exceeded`.
- Verifier boleh mengembalikan diagnosis ke Root Cause Agent maksimal dua kali, supaya tidak terjadi loop tanpa akhir.
- Setiap run punya `run_id` dan status per langkah di Postgres, sehingga run yang terputus bisa dilanjutkan dari langkah terakhir.

**Observability**

- Setiap run menjadi satu trace di Langfuse: prompt, panggilan tool, token, latensi, retry, dan fallback.
- UI menampilkan linimasa langkah agen dan tautan ke trace, sehingga juri bisa memeriksa satu run dari awal sampai akhir.
- Untuk video, satu run sengaja dipicu kena rate limit supaya proses pemulihannya terlihat.

## Tech stack gratis

Semua komponen punya versi gratis dan tidak butuh kartu kredit, kecuali hosting jika memilih Cloud Run.

| Komponen | Pilihan | Catatan |
| --- | --- | --- |
| Bahasa dan orkestrasi | Python 3.12 + LangGraph | Graf agen dengan state eksplisit, cocok untuk loop Verifier dan checkpoint |
| LLM | Gemini API free tier via AI Studio | Cukup project aktif tanpa billing; data free tier boleh dipakai Google, jadi hanya data sintetis |
| Data sumber dan state store | Neon Postgres (free) | Tabel `pos_transactions`, `runs`, `steps`, `findings` |
| Data warehouse | BigQuery sandbox | 1 TB query dan 10 GB per bulan; tabel terhapus otomatis setelah 60 hari |
| Validasi SQL | sqlglot | Parser SQL open source untuk allowlist perintah |
| Tracing | Langfuse Cloud, paket Hobby | Trace per run yang bisa dibagikan ke juri |
| UI | Streamlit | Cepat dibuat; satu halaman dengan linimasa agen |
| Hosting live demo | Hugging Face Spaces (Docker) | Gratis; boleh tidur saat sepi, jadi tulis di README bahwa start pertama butuh beberapa detik |
| Tiket | GitHub Issues via API | Reporter Agent membuat issue berisi ringkasan dan bukti |
| CI dan repo | GitHub + Actions | Gratis untuk repo publik; jalankan tes dan benchmark mini |

Batas 60 hari BigQuery sandbox aman: tabel yang dibuat paling awal 10 Desember baru terhapus sekitar 8 Februari 2027, sebulan setelah penjurian selesai.

Sumber: [Gemini API rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), [BigQuery sandbox](https://cloud.google.com/blog/products/data-analytics/query-without-a-credit-card-introducing-bigquery-sandbox).

## Evaluasi dan metrik

Kinerja diukur dengan benchmark 30 skenario anomali ditambah 5 run data bersih, dan angka yang dilaporkan hanya angka dari hasil benchmark itu. Kolom target di bawah adalah sasaran pengembangan, bukan hasil.

**Desain benchmark:** 6 jenis anomali × 5 seed = 30 skenario, masing-masing dengan label penyebab yang benar. Ditambah 5 run tanpa anomali untuk mengukur alarm palsu. Skrip `make bench` menjalankan semuanya dan menulis hasil ke `bench/results.json`.

| Metrik | Cara mengukur | Target pengembangan |
| --- | --- | --- |
| Selisih terdeteksi | Skenario yang selisihnya ditemukan ÷ 30 | 30 dari 30 |
| Diagnosis penyebab benar | Penyebab utama dari agen = label skenario | Minimal 24 dari 30 |
| Alarm palsu | Run data bersih yang melaporkan masalah | 0 dari 5 |
| Koreksi tuntas | Selisih jadi nol setelah koreksi disetujui | Minimal 24 dari 30 |
| Biaya per run | Rata-rata panggilan LLM dan token | Dilaporkan apa adanya |
| Waktu per run | Median detik dari mulai sampai laporan | Dilaporkan apa adanya |
| Pemulihan error | Run yang kena 429 atau timeout dan tetap selesai | Dilaporkan apa adanya |

Hasil yang gagal ikut dipublikasikan di README beserta analisis singkat penyebabnya. Juri yang serius biasanya lebih percaya pada angka yang jujur daripada angka sempurna.

## Rencana kerja 3 minggu

Target submit 30 Desember, sehari lebih awal dari deadline; fitur dibekukan 27 Desember supaya dua hari terakhir hanya untuk stabilisasi, benchmark, dan video.

| Fase | Tanggal | Isi pekerjaan | Gerbang di akhir fase |
| --- | --- | --- | --- |
| 1. Fondasi data | 10–16 Des | Generator data sintetis, Neon + BigQuery sandbox, Profiler dan Diff | 16 Des: Diff menemukan 6 jenis anomali |
| 2. Agen dan guardrail | 17–23 Des | Root Cause dan Fix Proposer, Verifier + LangGraph, retry, batas run, Langfuse | 23 Des: run end-to-end jalan di lokal |
| 3. UI dan deploy | 24–29 Des | Streamlit, Executor, Reporter, deploy HF Space, benchmark; fitur beku 27 Des | 29 Des: live demo stabil |
| 4. Video dan submit | 30–31 Des | Video 3 menit, README dan Credits, cek ulang checklist | 30 Des: submit ke Devpost |

Jika gerbang 23 Desember meleset, potong ruang lingkup: pakai empat jenis anomali, bukan enam, dan tunda Reporter ke GitHub Issue. Dengan Spec Kit, tiap fase bisa jadi satu spec (`/specify` → `/plan` → `/tasks`) supaya Claude Code atau Antigravity mengerjakannya per fase.

## Checklist submission dan risiko

Submit paling lambat 30 Desember malam WIB. Deadline 31 Desember kemungkinan mengikuti zona waktu Amerika, jadi cek jam pastinya di halaman Devpost.

**Checklist submission**

- [ ] Cek syarat kelayakan peserta (negara domisili) di halaman utama lomba
- [ ] Repo GitHub publik dengan README: masalah, arsitektur, cara menjalankan, hasil benchmark, Credits
- [ ] Diagram arsitektur di README dan halaman Devpost
- [ ] Link live demo yang bisa dicoba tanpa login
- [ ] Link satu atau dua trace Langfuse publik sebagai contoh run lengkap
- [ ] Video walkthrough sekitar 3 menit: masalah, demo end-to-end, pemulihan error, hasil benchmark
- [ ] Daftar library, API, dan model pihak ketiga yang dipakai
- [ ] Live demo dan data BigQuery dipastikan tetap hidup sampai 8 Januari 2027

**Risiko dan mitigasi**

| Risiko | Mitigasi |
| --- | --- |
| Kuota Gemini free tier habis saat juri mencoba | Batas run per jam di UI, model cadangan, dan tombol "putar ulang run tersimpan" dari trace |
| Hugging Face Space tertidur saat dibuka juri | Catatan cold start di README; ping terjadwal lewat GitHub Actions selama periode penjurian |
| Diagnosis LLM tidak konsisten | Petunjuk deterministik dihitung dulu oleh kode; LLM memilih dari kandidat penyebab yang sudah ada buktinya |
| Waktu habis untuk fitur | Fitur dibekukan 27 Desember; sisa waktu hanya untuk deploy, benchmark, dan video |
| Kredensial bocor di repo publik | Semua rahasia di Secrets HF Space dan GitHub; `.env` masuk `.gitignore` sejak commit pertama |
| BigQuery sandbox tidak mendukung DML (`INSERT`/`DELETE`/`MERGE`) maupun streaming | Pipeline memakai load job dan `CREATE OR REPLACE TABLE AS SELECT`. Sebelum Fase 3, constitution perlu diamandemen agar Executor menerapkan koreksi dengan cara yang sama (lihat `specs/001-data-foundation/research.md` R1) |
