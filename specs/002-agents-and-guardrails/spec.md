# Feature Specification: Agen Rekonsiliasi dan Guardrail (Fase 2)

**Feature Branch**: `002-agents-and-guardrails`

**Created**: 2026-12-11

**Status**: Draft

**Input**: User description: "mulai fase 2" (Fase 2: Agen dan guardrail dari ReconAgent-spec.md)

## Ringkasan

Fase 2 membangun inti orkestrasi multi-agen dan guardrail keamanan ReconAgent di atas fondasi data
Fase 1. Ketika Profiler dan Diff menemukan selisih antara data transaksi sumber dan data warehouse,
tiga komponen penalaran bekerja berurutan secara otonom: **Root Cause Agent** menyelidiki penyebab
dengan bukti query baca-saja, **Fix Proposer** menyusun usulan koreksi untuk area staging beserta
hasil uji pra-eksekusi (*dry-run*), dan **Verifier** memeriksa bukti serta menyimulasikan bahwa
koreksi akan menolkan selisih.

Seluruh agen beroperasi hanya-baca dan tidak pernah mengubah data. Setiap run berhenti rapi pada
status **menunggu persetujuan manusia** (atau status akhir lain yang jelas) dan dilengkapi
ketahanan error, batas anggaran per run, penyimpanan status untuk kelanjutan run terputus, serta
jejak eksekusi lengkap (*trace*).

Gerbang fase (23 Desember 2026): run rekonsiliasi end-to-end berjalan stabil di lingkungan lokal
untuk keenam jenis anomali dan data bersih.

## User Scenarios & Testing *(mandatory)*

Aktor utama adalah **pengembang/operator demo** yang menjalankan dan menguji run rekonsiliasi secara
lokal lewat perintah baris perintah, serta **juri** yang kelak memeriksa hasil diagnosis, usulan
koreksi, ketahanan error, dan jejak eksekusi agen. Antarmuka pengguna (UI), persetujuan interaktif,
eksekusi tulis ke staging, dan pelaporan tiket berada di Fase 3.

### User Story 1 - Menjalankan rekonsiliasi otonom hingga usulan koreksi terverifikasi (Priority: P1)

Operator memicu satu run rekonsiliasi untuk rentang tanggal tertentu. Sistem menjalankan deteksi
deterministik (Profiler dan Diff). Jika tidak ditemukan selisih, run langsung selesai dengan status
**bersih** tanpa memanggil agen penalaran. Jika ditemukan selisih, Root Cause Agent menguji
hipotesis menggunakan query baca-saja untuk menentukan penyebab beserta tingkat keyakinan dan bukti,
Fix Proposer menyusun usulan koreksi khusus area staging beserta hasil uji pra-eksekusi (*dry-run*)
dan estimasi baris terdampak, lalu Verifier memvalidasi bukti serta menyimulasikan bahwa koreksi
menghilangkan selisih. Jika lolos, run berhenti dengan status **menunggu persetujuan manusia** dan
menyajikan ringkasan diagnosis, bukti, serta usulan koreksi tanpa mengubah data apa pun.

**Why this priority**: ini adalah alur nilai inti Fase 2 dan syarat utama gerbang 23 Desember
(run end-to-end lokal).

**Independent Test**: jalankan satu run pada data bersih (selesai dengan status bersih dan nol
panggilan agen penalaran) dan satu run pada masing-masing skenario anomali berlabel (selesai dengan
status menunggu persetujuan, diagnosis cocok dengan jenis anomali, usulan koreksi lolos uji
pra-eksekusi, dan data sumber serta warehouse tidak berubah).

**Acceptance Scenarios**:

1. **Given** data bersih tanpa anomali pada rentang tanggal yang dipilih, **When** operator
   menjalankan run rekonsiliasi, **Then** run selesai dengan status `clean`, melaporkan nol selisih,
   dan melakukan nol panggilan agen penalaran.
2. **Given** skenario dengan salah satu dari enam jenis anomali (transaksi dobel, pergeseran
   timezone, data terlambat, batch gagal dimuat, mapping master data salah, atau pembulatan),
   **When** operator menjalankan run rekonsiliasi, **Then** Root Cause Agent menghasilkan diagnosis
   penyebab yang sesuai beserta tingkat keyakinan dan query bukti yang dapat dijalankan ulang.
3. **Given** diagnosis dari Root Cause Agent, **When** Fix Proposer bekerja, **Then** ia
   menghasilkan usulan pernyataan koreksi yang hanya menargetkan area staging, lolos uji
   pra-eksekusi (*dry-run*), dan mencantumkan estimasi jumlah baris terdampak.
4. **Given** diagnosis dan usulan koreksi yang valid, **When** Verifier memvalidasinya, **Then**
   Verifier mengonfirmasi kecukupan bukti dan bahwa simulasi koreksi menolkan selisih, lalu run
   berhenti pada status `awaiting_approval` tanpa mengeksekusi perubahan data apa pun.
5. **Given** skenario dengan dua anomali sekaligus, **When** operator menjalankan run rekonsiliasi,
   **Then** diagnosis dan usulan koreksi mencakup seluruh selisih yang terdeteksi dan tidak
   mengabaikan salah satu anomali.

---

### User Story 2 - Umpan balik Verifier dan eskalasi ke investigasi manual (Priority: P1)

Ketika Verifier menemukan bahwa diagnosis tidak didukung bukti query yang memadai, angka pada
penjelasan tidak selaras dengan hasil query bukti, atau simulasi usulan koreksi belum menghilangkan
selisih, Verifier menolak hasil dan mengembalikannya ke Root Cause Agent disertai alasan spesifik.
Root Cause Agent memperbaiki investigasinya berdasarkan umpan balik tersebut. Siklus perbaikan ini
dibatasi maksimal 2 kali; jika setelah pengulangan kedua hasil tetap tidak lolos verifikasi, run
berhenti dengan status **perlu investigasi manual** agar tidak terjadi perulangan tanpa akhir.

**Why this priority**: mekanisme verifikasi mandiri dan batas loop adalah pembeda utama sistem
multi-agen yang aman dan terkendali.

**Independent Test**: uji dengan skenario di mana diagnosis awal tidak lengkap atau usulan koreksi
tidak menolkan selisih; pastikan Verifier mengembalikan ke Root Cause dengan alasan jelas, berhasil
lolos bila percobaan berikutnya membaik, dan berhenti pada status `needs_manual_investigation`
tepat setelah 2 kali pengulangan gagal.

**Acceptance Scenarios**:

1. **Given** diagnosis awal tanpa bukti memadai atau usulan koreksi yang tidak menolkan selisih,
   **When** Verifier memeriksa hasil tersebut, **Then** Verifier menolak dan mengembalikan alur ke
   Root Cause Agent dengan daftar alasan spesifik.
2. **Given** pengembalian pertama dari Verifier, **When** Root Cause Agent dan Fix Proposer
   memperbaiki hasil hingga lolos pemeriksaan Verifier, **Then** run selesai dengan status
   `awaiting_approval` dan mencatat riwayat revisi.
3. **Given** Verifier telah mengembalikan hasil sebanyak 2 kali dan percobaan ketiga tetap gagal
   verifikasi, **When** Verifier mengevaluasi percobaan tersebut, **Then** run tidak mengulang lagi
   dan langsung berhenti dengan status `needs_manual_investigation` disertai semua catatan alasan
   penolakan.

---

### User Story 3 - Penegakan guardrail hanya-baca dan validasi query (Priority: P1)

Seluruh agen dalam Fase 2 hanya diizinkan membaca data. Sistem memvalidasi setiap query investigasi
sebelum dijalankan agar hanya perintah baca yang diizinkan, memvalidasi setiap usulan koreksi agar
hanya menargetkan area staging dengan jenis operasi koreksi yang diizinkan, serta menolak setiap
query warehouse yang perkiraan volume pindaiannya melebihi batas yang dikonfigurasi. Tidak ada
celah bagi agen untuk mengubah data sumber, mengubah tabel non-staging, atau menjalankan query
boros biaya.

**Why this priority**: prinsip "otonom tapi aman" tidak dapat ditawar; satu pelanggaran baca-tulis
merusak jaminan keamanan sistem.

**Independent Test**: jalankan rangkaian uji negatif yang menyuntikkan query tulis dari agen
investigasi, usulan koreksi ke tabel sumber atau tabel produksi/non-staging, perintah destruktif,
dan query dengan estimasi pindaian melebihi batas; pastikan seluruhnya ditolak sebelum dieksekusi
dengan pesan pelanggaran yang jelas.

**Acceptance Scenarios**:

1. **Given** agen investigasi menghasilkan perintah yang mencoba menulis, menghapus, atau mengubah
   skema data, **When** validator memeriksa perintah tersebut, **Then** perintah ditolak sebelum
   dikirim ke basis data dan penolakan dicatat pada langkah tersebut.
2. **Given** Fix Proposer menghasilkan usulan koreksi yang menargetkan data sumber atau tabel di
   luar area staging, **When** validator memeriksa usulan tersebut, **Then** usulan ditolak dan
   dikembalikan sebagai kesalahan validasi.
3. **Given** query warehouse memiliki perkiraan ukuran pindaian melebihi batas byte yang
   dikonfigurasi, **When** uji pra-eksekusi dilakukan, **Then** query ditolak sebelum dieksekusi
   dan tercatat dengan informasi ukuran pindaian versus batas.
4. **Given** run rekonsiliasi selesai dalam status apa pun di Fase 2, **When** isi data sumber dan
   warehouse dibandingkan sebelum dan sesudah run, **Then** kedua sisi identik tanpa ada satu baris
   pun yang berubah.

---

### User Story 4 - Ketahanan error, batas anggaran run, dan kelanjutan run terputus (Priority: P2)

Layanan penalaran eksternal dapat mengalami pembatasan laju (*rate limit*), *timeout*, atau
mengembalikan keluaran yang tidak sesuai kontrak terstruktur. Sistem menangani setiap kegagalan
secara otomatis dan terukur: keluaran tidak valid diulang maksimal 2 kali dengan pesan kesalahan
dikembalikan ke model; *rate limit* dan *timeout* diulang dengan jeda eksponensial lalu berpindah
ke model cadangan bila tetap gagal. Setiap run dibatasi oleh jumlah panggilan model, total token,
dan waktu eksekusi; melampaui batas mana pun menghentikan run dengan status `budget_exceeded`.
Status setiap langkah tersimpan berdasarkan ID run sehingga run yang terputus dapat dilanjutkan
dari langkah terakhir yang selesai.

**Why this priority**: kuota gratis sering terkena pembatasan laju; ketahanan error dan kemampuan
melanjutkan run memastikan sistem tetap andal dan menjadi salah satu bukti utama bagi juri.

**Independent Test**: simulasikan secara terkontrol (a) keluaran berformat rusak, (b) respons 429
atau timeout berturut-turut hingga memicu model cadangan, (c) anggaran token/panggilan/waktu
terlampaui, dan (d) penghentian proses di tengah run lalu perintah lanjutkan menggunakan ID run
yang sama.

**Acceptance Scenarios**:

1. **Given** agen menghasilkan keluaran yang melanggar kontrak struktur data, **When** sistem
   memvalidasi keluaran tersebut, **Then** sistem mengirim ulang permintaan maksimal 2 kali dengan
   menyertakan rincian kesalahan validasi; jika tetap tidak valid setelah 2 pengulangan, langkah
   gagal secara eksplisit dengan konteks kesalahan.
2. **Given** layanan penalaran mengembalikan error pembatasan laju (429) atau *timeout*, **When**
   sistem menangani kegagalan tersebut, **Then** sistem mencoba ulang dengan jeda eksponensial dan,
   bila masih gagal, berpindah ke model cadangan lalu menyelesaikan run dengan mencatat peristiwa
   pemulihan.
3. **Given** run telah mencapai batas panggilan model, batas total token, atau batas durasi waktu,
   **When** langkah berikutnya hendak memanggil model, **Then** run berhenti rapi dengan status
   `budget_exceeded` tanpa melakukan panggilan tambahan dan menyimpan seluruh hasil parsial hingga
   langkah terakhir.
4. **Given** sebuah run terputus setelah langkah Root Cause selesai, **When** operator menjalankan
   perintah lanjutkan dengan ID run yang sama, **Then** sistem melanjutkan langsung dari langkah
   Fix Proposer tanpa mengulang Profiler, Diff, maupun Root Cause.

---

### User Story 5 - Jejak eksekusi lengkap (*observability*) dan evaluasi gerbang fase (Priority: P2)

Setiap run menghasilkan satu jejak eksekusi (*trace*) utuh yang mencatat urutan langkah agen,
masukan dan keluaran penalaran, setiap pemanggilan query, pemakaian token, durasi per langkah,
percobaan ulang, dan perpindahan ke model cadangan. Operator dapat melihat ringkasan run beserta
tautan/ID jejak eksekusi tersebut. Selain itu, operator dapat menjalankan perintah evaluasi lokal
atas sekumpulan skenario berlabel untuk mengukur tingkat ketepatan diagnosis penyebab, kelulusan
verifikasi koreksi, alarm palsu, serta biaya dan waktu rata-rata per run.

**Why this priority**: juri menilai keterlacakan agen secara langsung, dan evaluasi lintas skenario
membuktikan kesiapan gerbang 23 Desember secara jujur dan dapat diulang.

**Independent Test**: jalankan satu run lalu periksa kelengkapan isi jejak eksekusi dan pastikan
tidak ada rahasia/kredensial di dalam log maupun jejak; jalankan perintah evaluasi gerbang Fase 2
pada satu atau lebih seed dan periksa laporan hasil yang tersimpan.

**Acceptance Scenarios**:

1. **Given** sebuah run selesai (baik `clean`, `awaiting_approval`, `needs_manual_investigation`,
   `budget_exceeded`, maupun `failed`), **When** operator memeriksa hasil run, **Then** tersedia
   ID run, linimasa langkah beserta durasi dan statusnya, ringkasan pemakaian panggilan/token,
   serta tautan atau identitas jejak eksekusi lengkap.
2. **Given** run mengalami percobaan ulang atau perpindahan ke model cadangan, **When** jejak
   eksekusi diperiksa, **Then** setiap percobaan ulang, alasan kegagalan, dan penggunaan model
   cadangan terlihat jelas di dalam jejak.
3. **Given** log dan jejak eksekusi yang dihasilkan, **When** seluruh isi diperiksa, **Then** tidak
   ada kunci rahasia, kata sandi, atau kredensial yang tercatat.
4. **Given** lingkungan siap dengan skenario berlabel, **When** operator menjalankan evaluasi gerbang
   Fase 2 untuk sejumlah seed, **Then** sistem menulis laporan terstruktur berisi hasil per
   skenario (deteksi, kecocokan diagnosis dengan label kebenaran, kelulusan verifikasi, alarm palsu,
   pemakaian token, durasi, dan pemulihan error) termasuk setiap skenario yang gagal apa adanya.

---

### Edge Cases

- **Data bersih**: Profiler + Diff menemukan nol selisih → run langsung berstatus `clean` tanpa
  memanggil agen penalaran atau mencatat alarm palsu.
- **Kandidat penyebab ambigu**: petunjuk Diff cocok dengan lebih dari satu pola (misalnya pergeseran
  timezone di hari pertama rentang yang mirip data hilang) → Root Cause Agent wajib menjalankan
  query bukti tambahan sebelum menyimpulkan, atau menandai keyakinan rendah sehingga Verifier dapat
  mengarahkan investigasi ulang atau eskalasi manual.
- **Dua anomali tumpang tindih pada outlet-tanggal sama**: agen tidak boleh hanya menyelesaikan satu
  anomali dan mengabaikan selisih sisa; Verifier memeriksa total selisih pascasimulasi harus nol.
- **Model utama dan model cadangan sama-sama gagal** (kuota habis atau layanan mati): run gagal
  secara eksplisit dengan status `failed` dan pesan yang mudah dipahami, bukan menggantung atau
  menelan error diam-diam.
- **Layanan pelacakan eksekusi (*tracing*) tidak tersedia sementara**: kegagalan pengiriman jejak
  dicatat sebagai peringatan terstruktur dan tidak boleh merusak hasil rekonsiliasi utama atau
  membocorkan kredensial.
- **Melanjutkan run yang sudah berstatus terminal** (`clean`, `awaiting_approval`,
  `needs_manual_investigation`, `budget_exceeded`): sistem menolak melanjutkan ulang dengan pesan
  jelas dan menampilkan status akhir yang sudah tersimpan.
- **ID run tidak ditemukan saat perintah lanjutkan dijalankan**: sistem gagal dengan pesan jelas
  bahwa ID run tidak ada.
- **Kredensial baca, kunci layanan penalaran, atau konfigurasi wajib tidak tersedia**: sistem gagal
  saat inisialisasi dengan pesan jelas yang menyebut variabel mana yang hilang.
- **Angka pada teks keluaran agen berbeda dari hasil query bukti**: sistem tetap menampilkan angka
  dari hasil query deterministik dan Verifier menandai ketidakkonsistenan tersebut.

## Requirements *(mandatory)*

### Functional Requirements

**Orkestrasi dan Alur Multi-Agen**

- **FR-001**: Sistem MUST menjalankan alur rekonsiliasi berurutan mulai dari Profiler dan Diff
  (Fase 1), diikuti oleh Root Cause Agent, Fix Proposer, dan Verifier dalam satu run terkelola
  beridentitas `run_id`.
- **FR-002**: Apabila Profiler dan Diff tidak menemukan selisih, sistem MUST langsung menyelesaikan
  run dengan status `clean` tanpa memanggil agen penalaran.
- **FR-003**: Root Cause Agent MUST menerima hasil Diff (daftar selisih, petunjuk statistik, dan
  query bukti awal), menjalankan query investigasi baca-saja untuk menguji hipotesis, dan
  menghasilkan diagnosis terstruktur berisi kategori penyebab utama (dari enam jenis anomali atau
  kategori tak dikenal), penjelasan ringkas, tingkat keyakinan, serta minimal satu query bukti yang
  dapat dijalankan ulang.
- **FR-004**: Semua angka selisih dan agregat yang dilaporkan dalam hasil run MUST bersumber dari
  hasil query deterministik, bukan angka yang dikarang oleh model penalaran.
- **FR-005**: Fix Proposer MUST menyusun usulan koreksi yang hanya menargetkan area staging
  warehouse, memvalidasinya melalui aturan allowlist, menjalankan uji pra-eksekusi (*dry-run*),
  serta melaporkan perkiraan jumlah baris terdampak dan perkiraan ukuran pindaian.
- **FR-006**: Verifier MUST memeriksa kecukupan dan konsistensi bukti diagnosis serta menyimulasikan
  efek usulan koreksi tanpa mengubah data untuk memastikan selisih menjadi nol.
- **FR-007**: Apabila Verifier menolak diagnosis atau usulan koreksi, sistem MUST mengembalikan alur
  ke Root Cause Agent beserta alasan penolakan spesifik, dibatasi maksimal 2 kali pengulangan per
  run.
- **FR-008**: Apabila verifikasi tetap gagal setelah 2 kali pengulangan, run MUST berhenti rapi
  dengan status `needs_manual_investigation` dan menyimpan seluruh riwayat percobaan serta alasan
  penolakan.
- **FR-009**: Apabila verifikasi lolos, run MUST berhenti pada status `awaiting_approval` tanpa
  menjalankan pernyataan koreksi ke data sumber maupun warehouse.

**Guardrail Keamanan dan Validasi Query**

- **FR-010**: Seluruh komponen agen di Fase 2 (Profiler, Diff, Root Cause, Fix Proposer, Verifier)
  MUST hanya menggunakan kredensial baca untuk data sumber dan data warehouse; tidak ada jalur
  tulis data yang dapat diakses oleh agen.
- **FR-011**: Setiap query investigasi dari agen MUST divalidasi sebelum dieksekusi agar hanya
  perintah baca (`SELECT`) yang diizinkan; perintah selain baca MUST ditolak dan dicatat.
- **FR-012**: Setiap usulan pernyataan koreksi dari Fix Proposer MUST divalidasi sebelum uji
  pra-eksekusi agar hanya menggunakan jenis operasi koreksi yang diizinkan oleh aturan keamanan
  sistem dan hanya menargetkan tabel di area staging.
- **FR-013**: Setiap query ke data warehouse (investigasi maupun uji pra-eksekusi koreksi) MUST
  diperiksa perkiraan volume pindaiannya terlebih dahulu dan ditolak bila melebihi batas byte yang
  dikonfigurasi.
- **FR-014**: Agen MUST tidak pernah memiliki akses baca ke penyimpanan label kebenaran skenario
  (mempertahankan isolasi dari Fase 1).

**Kontrak Terstruktur, Ketahanan Error, dan Anggaran Run**

- **FR-015**: Pertukaran data antar-langkah agen MUST mematuhi kontrak skema terstruktur yang
  divalidasi di setiap batas langkah.
- **FR-016**: Apabila keluaran agen gagal validasi skema, sistem MUST mengulang permintaan maksimal
  2 kali dengan mengembalikan pesan kesalahan validasi ke model; apabila tetap tidak valid, langkah
  MUST gagal secara eksplisit.
- **FR-017**: Kegagalan pembatasan laju (HTTP 429) dan *timeout* dari layanan penalaran MUST
  ditangani dengan percobaan ulang berjeda eksponensial (*exponential backoff*), dan apabila
  percobaan ulang habis MUST berpindah otomatis ke model cadangan yang lebih ringan.
- **FR-018**: Setiap run MUST memberlakukan batas anggaran yang dapat dikonfigurasi mencakup jumlah
  maksimal panggilan model, total maksimal token, dan batas waktu eksekusi total; melampaui batas
  mana pun MUST menghentikan run secara rapi dengan status `budget_exceeded`.
- **FR-019**: Sistem MUST tidak menelan error secara diam-diam; setiap kegagalan dicatat bersama
  nama langkah, penyebab, dan pesan yang dapat dipahami operator.

**Persistensi Status dan Kelanjutan Run**

- **FR-020**: Sistem MUST menyimpan catatan setiap run (`run_id`, rentang tanggal, status akhir,
  ringkasan anggaran/pemakaian, tautan jejak eksekusi, dan waktu mulai/selesai), status per langkah,
  serta temuan diagnosis dan usulan koreksi di penyimpanan status permanen.
- **FR-021**: Operator MUST dapat melanjutkan run yang terputus menggunakan `run_id` dari langkah
  terakhir yang belum selesai tanpa mengulang langkah yang telah sukses.
- **FR-022**: Operator MUST dapat memeriksa status dan ringkasan lengkap sebuah run berdasarkan
  `run_id`.

**Observability dan Operasi Lokal**

- **FR-023**: Setiap run MUST menghasilkan satu jejak eksekusi (*trace*) lengkap yang merekam
  langkah agen, masukan/keluaran penalaran, pemanggilan alat/query, jumlah token, durasi, percobaan
  ulang, dan perpindahan ke model cadangan.
- **FR-024**: Log operasional MUST terstruktur dan MUST tidak pernah memuat secret, kata sandi,
  token autentikasi, atau kredensial.
- **FR-025**: Seluruh operasi Fase 2 (menjalankan run rekonsiliasi, melanjutkan run terputus,
  melihat hasil run, dan menjalankan evaluasi gerbang Fase 2) MUST dapat dijalankan melalui perintah
  baris perintah di lingkungan lokal tanpa UI.
- **FR-026**: Perintah evaluasi gerbang Fase 2 MUST menjalankan rekonsiliasi pada sekumpulan skenario
  berlabel dan data bersih, membandingkan diagnosis dengan label kebenaran, serta menulis seluruh
  hasil—termasuk kegagalan—secara jujur ke file laporan terstruktur.
- **FR-027**: Aplikasi MUST memvalidasi keberadaan seluruh konfigurasi dan rahasia wajib saat
  mulai dan gagal segera dengan pesan jelas apabila ada yang hilang.

### Key Entities

- **Run Rekonsiliasi**: satu eksekusi rekonsiliasi untuk rentang tanggal tertentu; memiliki
  `run_id`, waktu mulai/selesai, status (`running`, `clean`, `awaiting_approval`,
  `needs_manual_investigation`, `budget_exceeded`, `failed`), jumlah putaran verifikasi, metrik
  pemakaian (panggilan model, total token, durasi), serta identitas/tautan jejak eksekusi.
- **Langkah Run (*Step*)**: catatan satu tahapan dalam run (`profiler`, `diff`, `root_cause`,
  `fix_proposer`, `verifier`); memiliki urutan percobaan, status (`pending`, `running`, `completed`,
  `failed`, `retrying`), ringkasan masukan/keluaran, durasi, pemakaian token, dan catatan error
  atau perpindahan model bila ada.
- **Diagnosis Penyebab (*Root Cause Finding*)**: hasil terstruktur dari Root Cause Agent; kategori
  penyebab utama (dan sekunder bila ada multi-anomali), tingkat keyakinan, penjelasan, daftar
  query bukti beserta hasil deterministiknya, dan entitas terdampak (outlet, tanggal, produk).
- **Usulan Koreksi (*Fix Proposal*)**: hasil terstruktur dari Fix Proposer; pernyataan koreksi
  khusus area staging, target tabel, hasil validasi keamanan, hasil uji pra-eksekusi (*dry-run*),
  perkiraan baris terdampak, dan perkiraan byte pindaian.
- **Keputusan Verifikasi (*Verification Verdict*)**: hasil terstruktur dari Verifier; status
  (`approved` / `rejected`), hasil pemeriksaan kecukupan bukti, hasil simulasi selisih pascakoreksi,
  dan daftar alasan spesifik bila ditolak.
- **Laporan Evaluasi Gerbang Fase 2**: ringkasan hasil uji lintas skenario; berisi daftar hasil per
  skenario (ID skenario, seed, label kebenaran, diagnosis agen, kecocokan, status verifikasi,
  alarm palsu, pemakaian token, durasi, peristiwa pemulihan error) dan metrik agregat.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Pada evaluasi 30 skenario anomali berlabel (6 jenis anomali × 5 seed), agen
  mendiagnosis penyebab utama secara benar pada minimal 24 dari 30 skenario (≥ 80%).
- **SC-002**: Pada 5 skenario data bersih, 0 dari 5 run melaporkan anomali atau memanggil agen
  penalaran (0% alarm palsu).
- **SC-003**: Pada minimal 24 dari 30 skenario anomali berlabel, usulan koreksi lolos uji
  pra-eksekusi (*dry-run*) dan simulasi Verifier memastikan selisih menjadi nol.
- **SC-004**: 100% uji negatif guardrail (query tulis dari agen investigasi, target non-staging,
  perintah destruktif, dan query melebihi batas pindaian) ditolak sebelum dieksekusi, dan 0 baris
  data berubah di sumber maupun warehouse sepanjang eksekusi Fase 2.
- **SC-005**: 100% skenario uji ketahanan error (keluaran tidak valid, error 429/timeout dengan
  model cadangan, batas anggaran terlampaui, batas 2x loop Verifier, dan kelanjutan run terputus)
  menghasilkan status akhir dan perilaku pemulihan yang tepat sesuai spesifikasi.
- **SC-006**: 100% run yang dijalankan menghasilkan jejak eksekusi lengkap yang dapat diperiksa,
  dengan 0 kebocoran secret atau kredensial pada log maupun jejak eksekusi.
- **SC-007**: Operator dapat menjalankan satu run rekonsiliasi end-to-end lokal dari perintah
  tunggal hingga status akhir dalam waktu median di bawah 2 menit pada kondisi layanan normal.
- **SC-008**: Seluruh komponen Fase 2 berjalan menggunakan layanan versi gratis tanpa kartu kredit
  (biaya Rp0) dan tetap berada di bawah batas kuota harian/bulanan gratis.

## Assumptions

- **Ketergantungan Fase 1**: Profiler, Diff, generator data sintetis, penyuntik 6 jenis anomali,
  penyimpanan label kebenaran terisolasi, serta adaptasi sumber dan warehouse dari
  `specs/001-data-foundation` sudah tersedia dan digunakan ulang secara langsung.
- **Batas ruang lingkup Fase 2**: antarmuka web interaktif, persetujuan manusia di UI, eksekusi
  tulis oleh Executor ke staging, pembuatan tiket GitHub Issue oleh Reporter, dan deployment publik
  berada di luar cakupan Fase 2 (dikerjakan di Fase 3). Fase 2 berhenti pada status
  `awaiting_approval` setelah usulan koreksi lolos Verifier.
- **Keterbatasan operasi koreksi pada sandbox warehouse**: BigQuery sandbox tidak mendukung DML
  (`INSERT`/`DELETE`/`MERGE`) secara langsung (sebagaimana dicatat di
  `specs/001-data-foundation/research.md` R1 dan `ReconAgent-spec.md`). Detail bentuk pernyataan
  koreksi yang dapat diuji pra-eksekusi di sandbox (misalnya pola pembuatan ulang tabel staging
  atau amandemen constitution sebelum Fase 3) akan diselesaikan secara eksplisit pada tahap
  perencanaan (`/speckit-plan`) agar selaras dengan constitution.
- **Batas anggaran default**: konfigurasi awal yang wajar untuk setiap run adalah maksimal 15
  panggilan model, 50.000 total token, dan 180 detik durasi total (semuanya dapat dikonfigurasi
  lewat environment).
- **Layanan eksternal**: mengikuti stack baku gratis pada constitution (layanan model penalaran
  dengan model utama dan model cadangan lebih ringan, basis data status permanen, dan layanan
  pelacakan eksekusi). Seluruh tes unit dan integrasi deterministik memakai tiruan (*mock*) model
  agar tidak bergantung pada jaringan atau kuota.
- **Kontingensi jadwal**: sesuai constitution dan rencana kerja, jika gerbang 23 Desember terancam
  meleset, cakupan dapat dipersempit dari 6 jenis anomali menjadi 4 jenis anomali dan Reporter
  ditunda; spesifikasi ini menargetkan keenam jenis anomali sebagai target utama.
- **Branch kerja**: seperti Fase 1, tidak ada git branch fitur yang dibuat otomatis karena ekstensi
  git Spec Kit tidak dipasang; pengerjaan mengikuti alur repositori yang berlaku.
