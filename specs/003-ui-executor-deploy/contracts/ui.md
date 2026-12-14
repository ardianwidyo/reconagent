# UI Contract: Halaman Demo (Streamlit)

Satu halaman publik tanpa login. Kontrak ini menetapkan elemen, kapan elemen itu aktif, dan pesan
yang harus muncul. Tes UI memakai `streamlit.testing.v1.AppTest` dengan layanan demo tiruan.

## Status halaman

URL menyimpan `?run=<run_id>` untuk run yang sedang dilihat. Saat dimuat ulang, halaman membaca run
tersebut dari `RunStore` (FR-007). Tanpa parameter, halaman menampilkan run demo terbaru.

## Bagian dan elemen

| # | Bagian | Elemen | Aktif bila |
| --- | --- | --- | --- |
| 1 | Header | Judul, satu kalimat penjelasan, catatan "data sintetis", indikator kuota (`used/limit` run jam ini) | selalu |
| 2 | Suntik anomali | Multiselect 6 jenis anomali (maks. 2) + tombol **Suntik anomali** | kunci bebas |
| 3 | Rekonsiliasi | Tombol **Jalankan rekonsiliasi** | kunci bebas dan kuota tersisa |
| 4 | Linimasa | Daftar langkah: nama, status, durasi, model, retry/fallback; diperbarui tiap 2 detik selama run aktif | ada run |
| 5 | Hasil | Tabel selisih (dari `DiffResult`), kategori penyebab + keyakinan, hipotesis (berlabel "penjelasan model"), query bukti, SQL koreksi, hasil *dry-run*, perkiraan baris, tautan trace | run berada di status akhir graf |
| 6 | Keputusan | Tombol **Setujui** dan **Tolak** + kolom alasan opsional (≤ 500 karakter) | status `awaiting_approval` dan kunci bebas |
| 7 | Eksekusi | Selisih sebelum vs sesudah, aksi yang diterapkan, status `resolved`/`unresolved`/`execution_failed` | ada `execution` |
| 8 | Tiket | Tautan issue, atau pesan "tiket gagal dibuat" | ada `report` |
| 9 | Label kebenaran | Label skenario dan perbandingannya dengan diagnosis | status run termasuk `LABEL_VISIBLE_STATUSES` (data-model §1, FR-006) |
| 10 | Pemeliharaan | Tombol **Reset demo**, tombol **Putar ulang run tersimpan** | Reset: kunci bebas. Putar ulang: selalu |

Saat kunci dipegang operasi lain, tombol pada baris 2, 3, 6, dan 10 (Reset) nonaktif. Halaman
menampilkan pesan "Demo sedang dipakai (operasi: `<op>`), coba lagi setelah `<waktu>`" dan
linimasa run aktif dalam mode baca-saja.

## Pesan wajib

| Kondisi | Pesan (ringkas) |
| --- | --- |
| Kuota habis | "Batas {limit} run per jam tercapai. Coba lagi sekitar {HH:MM} WIB, atau putar ulang run tersimpan." |
| `clean` | "Tidak ada selisih. Data sumber dan warehouse cocok." |
| `needs_manual_investigation` | "Agen belum menemukan bukti yang cukup setelah 2 kali percobaan. Perlu investigasi manual." + alasan Verifier |
| `budget_exceeded` | "Run dihentikan karena batas anggaran (panggilan/token/waktu)." + pemakaian |
| `failed` | "Run gagal: {pesan}." + saran putar ulang bila penyebabnya kuota model |
| `execution_failed` | "Koreksi tidak dijalankan: {alasan}." Bila data basi: "Data berubah sejak verifikasi. Jalankan rekonsiliasi ulang." |
| Trace tidak ada | "Jejak eksekusi belum tersedia." |
| Data warehouse kosong atau hilang | "Data demo belum dimuat atau sudah kedaluwarsa. Tekan Reset demo." |
| Konfigurasi hilang saat start | Halaman error: "Konfigurasi belum lengkap: RECON_X, RECON_Y." (tanpa nilai) |
| Cold start | Catatan di header: "Bila halaman lambat, server sedang bangun (±30 detik)." |
| Mode putar ulang | Banner "Rekaman run {run_id} dari {tanggal}. Tidak ada layanan yang dipanggil." |

## Aturan tampilan angka

Semua angka selisih, total, dan jumlah baris diambil dari `DiffResult`, `ExecutionRecord`, dan
`FixProposal.total_estimated_rows`. Teks dari model (`summary`, `reasoning`) ditampilkan di blok
terpisah berlabel "Penjelasan agen" dan tidak pernah dipakai untuk mengisi kolom angka (FR-003).
