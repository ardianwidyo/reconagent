# Feature Specification: UI Persetujuan, Executor, Reporter, dan Live Demo (Fase 3)

**Feature Branch**: `003-ui-executor-deploy`

**Created**: 2026-12-14

**Status**: Draft

**Input**: User description: "mulai fase 3" (Fase 3: UI dan deploy dari ReconAgent-spec.md)

## Ringkasan

Fase 3 menutup siklus ReconAgent dari deteksi sampai perbaikan dan membuatnya bisa dicoba publik.
Fase 2 berhenti pada status `awaiting_approval`. Fase 3 menambahkan:

- **Antarmuka web satu halaman**: pengunjung menyuntik anomali, menjalankan rekonsiliasi, melihat
  linimasa langkah agen secara langsung, lalu menyetujui atau menolak usulan koreksi.
- **Executor**: satu-satunya jalur tulis. Executor hanya menerapkan koreksi yang sudah disetujui
  manusia, hanya ke area staging, lalu menjalankan rekonsiliasi ulang untuk membuktikan selisih
  menjadi nol.
- **Reporter**: membuat tiket GitHub Issue berisi ringkasan run, bukti, koreksi, dan tautan trace.
- **Benchmark resmi**: satu perintah menghasilkan `bench/results.json` untuk 30 skenario anomali
  dan 5 run data bersih. Angka di README dan Devpost hanya boleh berasal dari file ini.
- **Live demo publik**: bisa dicoba juri tanpa login, terlindung dari habisnya kuota gratis, dan
  tetap hidup sampai 8 Januari 2027.

Gerbang fase (29 Desember 2026): live demo publik stabil menjalankan alur demo lengkap. Fitur
dibekukan 27 Desember 2026.

## User Scenarios & Testing *(mandatory)*

Aktor:

- **Pengunjung demo / juri**: membuka live demo tanpa login, mencoba alur end-to-end, dan
  memeriksa jejak eksekusi serta tiket.
- **Operator (pemilik repo)**: menyiapkan, men-deploy, menjalankan benchmark, dan memelihara demo
  selama penjurian.

### User Story 1 - Alur demo end-to-end di antarmuka web (Priority: P1) 🎯 MVP

Pengunjung membuka halaman demo, memilih satu atau dua jenis anomali lalu menekan "Suntik
anomali". Setelah itu ia menekan "Jalankan rekonsiliasi" dan melihat langkah tiap agen muncul
secara langsung: Profiler, Diff, Root Cause, Fix Proposer, Verifier. Ketika run berhenti pada
`awaiting_approval`, halaman menampilkan selisih (angka dari kode deterministik), penyebab beserta
query bukti, usulan SQL koreksi, hasil uji pra-eksekusi (*dry-run*), dan perkiraan baris
terdampak. Pengunjung menekan "Setujui" atau "Tolak".

**Why this priority**: ini adalah alur yang ditampilkan di video dan dicoba juri. Tanpa ini tidak
ada live demo.

**Independent Test**: dari halaman demo yang baru dibuka, suntik satu anomali, jalankan
rekonsiliasi, dan pastikan linimasa, diagnosis, bukti, serta usulan koreksi tampil lengkap dan
tombol persetujuan aktif hanya ketika run berstatus `awaiting_approval`.

**Acceptance Scenarios**:

1. **Given** halaman demo terbuka dengan data bersih, **When** pengunjung menjalankan rekonsiliasi
   tanpa menyuntik anomali, **Then** run selesai dengan status `clean`, halaman menyatakan tidak ada
   selisih, dan tidak ada tombol persetujuan yang ditampilkan.
2. **Given** pengunjung memilih satu atau dua jenis anomali dari enam jenis, **When** ia menekan
   "Suntik anomali", **Then** halaman mengonfirmasi anomali tersuntik tanpa membocorkan label
   kebenaran skenario sebelum run selesai.
3. **Given** anomali sudah tersuntik, **When** pengunjung menekan "Jalankan rekonsiliasi",
   **Then** setiap langkah agen muncul di linimasa beserta status dan durasinya saat langkah itu
   selesai, tanpa menunggu seluruh run selesai.
4. **Given** run berstatus `awaiting_approval`, **When** halaman menampilkan hasil, **Then**
   tampil angka selisih, kategori penyebab, tingkat keyakinan, query bukti, SQL koreksi, hasil
   *dry-run*, perkiraan baris terdampak, serta tautan ke jejak eksekusi run tersebut.
5. **Given** run berakhir pada status `needs_manual_investigation`, `budget_exceeded`, atau
   `failed`, **When** halaman menampilkan hasil, **Then** tampil pesan yang mudah dipahami beserta
   alasan, tanpa tombol persetujuan.
6. **Given** pengunjung menekan "Tolak", **When** keputusan dicatat, **Then** run berstatus
   `rejected`, tidak ada data yang berubah, dan alasan penolakan opsional tersimpan.

---

### User Story 2 - Eksekusi koreksi tersetujui ke staging dan rekonsiliasi ulang (Priority: P1)

Setelah pengunjung menekan "Setujui", Executor menerapkan koreksi yang persis sama dengan yang
diverifikasi, hanya ke area staging warehouse. Executor lalu membangun ulang tabel ringkasan
warehouse dan menjalankan rekonsiliasi ulang. Halaman menampilkan selisih sebelum dan sesudah
koreksi; keberhasilan berarti selisih menjadi nol.

**Why this priority**: "selisih jadi nol setelah disetujui" adalah puncak demo dan metrik
"koreksi tuntas" di benchmark.

**Independent Test**: setujui satu run `awaiting_approval` untuk tiap jenis anomali dan pastikan
data staging berubah sesuai koreksi, data sumber tidak berubah, dan rekonsiliasi ulang melaporkan
nol selisih. Uji juga bahwa Executor menolak run yang belum disetujui.

**Acceptance Scenarios**:

1. **Given** run berstatus `awaiting_approval` dan pengunjung menekan "Setujui", **When** Executor
   berjalan, **Then** koreksi diterapkan hanya ke tabel staging, ringkasan warehouse dibangun ulang,
   rekonsiliasi ulang dijalankan, dan run berstatus `resolved` bila selisih menjadi nol.
2. **Given** rekonsiliasi ulang masih menemukan selisih, **When** Executor selesai, **Then** run
   berstatus `unresolved` dengan selisih sisa ditampilkan apa adanya, tanpa koreksi tambahan
   otomatis.
3. **Given** run yang belum berstatus disetujui (termasuk `awaiting_approval`, `rejected`, atau
   status terminal lain), **When** ada permintaan eksekusi, **Then** Executor menolak dan tidak
   menulis apa pun.
4. **Given** SQL koreksi yang tersimpan berubah setelah diverifikasi, atau tidak lagi lolos
   validasi keamanan, **When** Executor memvalidasi ulang sebelum menulis, **Then** eksekusi
   ditolak dan run berstatus `execution_failed` dengan alasan yang jelas.
5. **Given** Executor gagal di tengah jalan (misalnya error layanan warehouse), **When** kegagalan
   terjadi, **Then** run berstatus `execution_failed`, pesan error tampil di halaman, dan demo bisa
   dipulihkan ke data bersih lewat fitur reset.
6. **Given** persetujuan yang sama dikirim dua kali (klik ganda atau dua tab), **When** Executor
   menerima permintaan kedua, **Then** koreksi hanya diterapkan sekali.

---

### User Story 3 - Tiket GitHub Issue otomatis dari Reporter (Priority: P2)

Setelah eksekusi selesai, apa pun hasilnya (`resolved` atau `unresolved`), Reporter membuat satu
GitHub Issue di repo proyek. Isinya: ringkasan run, jenis penyebab, bukti query beserta hasil
angkanya, SQL koreksi, selisih sebelum dan sesudah, status akhir, dan tautan jejak eksekusi.
Halaman demo menampilkan tautan ke issue tersebut.

**Why this priority**: tiket melengkapi cerita "dari deteksi sampai tindak lanjut", tetapi bisa
ditunda bila jadwal terancam (kontingensi constitution).

**Independent Test**: setujui satu run dan pastikan tepat satu issue tercipta dengan seluruh
bagian wajib, tanpa secret, dan tautannya tampil di halaman.

**Acceptance Scenarios**:

1. **Given** eksekusi selesai dengan status `resolved` atau `unresolved`, **When** Reporter
   berjalan, **Then** tepat satu issue tercipta dengan bagian ringkasan, penyebab, bukti, koreksi,
   selisih sebelum/sesudah, dan tautan trace, lalu tautan issue tersimpan pada run.
2. **Given** angka di dalam issue, **When** isinya diperiksa, **Then** semua angka berasal dari
   hasil query deterministik, bukan dari teks buatan model.
3. **Given** layanan tiket gagal atau kuota API habis, **When** Reporter berjalan, **Then** status
   koreksi tidak berubah, kegagalan tercatat sebagai peringatan pada run, dan halaman menampilkan
   bahwa tiket gagal dibuat.
4. **Given** Reporter dijalankan ulang untuk run yang sudah punya issue, **When** ia berjalan,
   **Then** tidak ada issue duplikat yang dibuat.

---

### User Story 4 - Live demo publik yang aman dari habisnya kuota (Priority: P1)

Juri membuka tautan publik tanpa login dan langsung bisa mencoba alur demo. Demo membatasi jumlah
run per jam, hanya menjalankan satu run aktif pada satu waktu, menyediakan tombol "Reset demo"
untuk kembali ke data bersih, dan menyediakan "Putar ulang run tersimpan" agar juri tetap bisa
melihat contoh run lengkap saat kuota layanan model habis.

**Why this priority**: gerbang 29 Desember adalah "live demo stabil", dan aturan lomba meminta
deployment yang bisa diperiksa juri.

**Independent Test**: buka demo dari peramban baru tanpa login, lalu jalankan alur lengkap.
Lampaui batas run per jam dan pastikan permintaan berikutnya ditolak dengan pesan jelas. Picu
dua run bersamaan dan pastikan hanya satu yang berjalan. Simulasikan kuota model habis dan pastikan
putar ulang run tersimpan tetap berfungsi.

**Acceptance Scenarios**:

1. **Given** tautan demo publik, **When** juri membukanya tanpa login, **Then** halaman tampil dan
   seluruh alur demo bisa dicoba. README dan header halaman memberi tahu bahwa start pertama
   dari kondisi tidur butuh beberapa detik.
2. **Given** batas run per jam tercapai, **When** pengunjung meminta run baru, **Then** permintaan
   ditolak dengan pesan berisi kapan bisa mencoba lagi, dan tombol putar ulang tetap tersedia.
3. **Given** satu run sedang berjalan, **When** pengunjung lain meminta suntik anomali, run baru,
   atau reset, **Then** permintaan ditolak dengan pesan bahwa demo sedang dipakai, sampai run aktif
   mencapai status terminal atau melewati batas waktu.
4. **Given** pengunjung menekan "Reset demo", **When** reset selesai, **Then** data staging dan
   ringkasan warehouse kembali bersih dan rekonsiliasi menunjukkan nol selisih.
5. **Given** layanan model tidak tersedia atau kuotanya habis, **When** pengunjung memilih "Putar
   ulang run tersimpan", **Then** halaman menampilkan linimasa, diagnosis, koreksi, hasil eksekusi,
   dan tautan trace dari run nyata yang tersimpan, dengan label jelas bahwa ini rekaman, tanpa
   memanggil layanan model.
6. **Given** kredensial atau konfigurasi wajib hilang saat aplikasi dimulai, **When** aplikasi
   start, **Then** aplikasi gagal dengan pesan yang menyebut variabel mana yang hilang tanpa
   menampilkan nilai secret.

---

### User Story 5 - Benchmark resmi yang dapat diulang (Priority: P1)

Operator menjalankan satu perintah benchmark yang memproses 30 skenario anomali (6 jenis × 5 seed)
dan 5 run data bersih secara end-to-end, termasuk eksekusi koreksi dan rekonsiliasi ulang dengan
persetujuan otomatis khusus benchmark. Hasilnya ditulis ke `bench/results.json`. README menyajikan
tabel hasil langsung dari file tersebut, termasuk skenario yang gagal beserta analisis singkatnya.

**Why this priority**: constitution Prinsip V mewajibkan semua angka publik berasal dari
benchmark yang bisa diulang. Ini juga bukti utama untuk juri.

**Independent Test**: jalankan perintah benchmark pada lingkungan siap, lalu pastikan file hasil
memuat 35 entri dengan seluruh metrik, dan tabel README sama persis dengan isi file.

**Acceptance Scenarios**:

1. **Given** lingkungan siap, **When** operator menjalankan perintah benchmark, **Then** file
   `bench/results.json` berisi hasil per skenario (seed, label kebenaran, diagnosis agen,
   kecocokan, status verifikasi, status eksekusi, selisih sesudah koreksi, panggilan model, token,
   durasi, peristiwa pemulihan error) serta metrik agregat: selisih terdeteksi, diagnosis benar,
   alarm palsu, koreksi tuntas, biaya per run, median waktu per run, dan pemulihan error.
2. **Given** sebuah skenario gagal atau error, **When** benchmark berlanjut, **Then** kegagalan
   tercatat apa adanya dan benchmark meneruskan ke skenario berikutnya tanpa berhenti.
3. **Given** benchmark sempat terhenti karena kuota, **When** operator menjalankan ulang dengan
   opsi lanjutkan, **Then** skenario yang sudah selesai tidak diulang dan hasil akhir tetap
   lengkap.
4. **Given** file hasil benchmark, **When** operator memperbarui README, **Then** setiap angka di
   README bisa ditelusuri ke file tersebut dan nilai target tetap diberi label "target".

---

### User Story 6 - Demo tetap hidup selama penjurian (Priority: P3)

Selama 1–8 Januari 2027, demo dan data warehouse harus tetap tersedia. Pemeriksaan terjadwal
membangunkan demo secara berkala dan memeriksa bahwa data warehouse masih ada. Operator
mendapat tanda jelas bila ada yang rusak dan punya prosedur singkat untuk memulihkannya.

**Why this priority**: penting untuk penjurian, tetapi cukup dengan pemeriksaan sederhana dan
langkah pemulihan manual.

**Independent Test**: jalankan pemeriksaan terjadwal secara manual dan pastikan ia melaporkan
sehat ketika demo hidup dan gagal dengan jelas ketika demo atau data tidak tersedia.

**Acceptance Scenarios**:

1. **Given** demo publik sudah di-deploy, **When** pemeriksaan terjadwal berjalan, **Then** demo
   dibangunkan dan kesehatannya (aplikasi, data sumber, data warehouse) dilaporkan.
2. **Given** tabel warehouse hilang atau demo tidak merespons, **When** pemeriksaan berjalan,
   **Then** pemeriksaan gagal dengan pesan yang menyebut komponen yang bermasalah.

---

### Edge Cases

- **Dua pengunjung bersamaan**: lingkungan demo dipakai bersama. Hanya satu operasi pengubah status
  (suntik, run, setujui/eksekusi, reset) yang boleh berjalan dalam satu waktu. Pengunjung lain
  melihat status run aktif secara baca-saja.
- **Run aktif menggantung atau ditinggalkan**: kunci demo dilepas otomatis setelah batas waktu run
  terlewati. Run yang tertinggal di `running` ditandai `failed`, sedangkan run yang tertinggal di
  `approved` atau `executing` ditandai `execution_failed`, keduanya dengan pesan untuk menjalankan
  ulang.
- **Persetujuan basi**: run `awaiting_approval` disetujui setelah data demo di-reset atau diubah
  oleh run lain. Executor harus memeriksa bahwa kondisi data masih sama dengan saat verifikasi; bila
  tidak, eksekusi ditolak dan pengunjung diminta menjalankan rekonsiliasi ulang.
- **Dua anomali sekaligus**: Executor menerapkan seluruh koreksi berurutan sesuai usulan yang
  diverifikasi. Rekonsiliasi ulang harus menolkan selisih dari kedua anomali.
- **Halaman dimuat ulang saat run berjalan**: linimasa dan status run dipulihkan dari penyimpanan
  status, bukan hilang.
- **Kuota model habis di tengah run**: run berakhir dengan status yang sesuai dari Fase 2, halaman
  menyarankan putar ulang run tersimpan.
- **Data warehouse terhapus otomatis (batas 60 hari sandbox) atau belum dimuat**: halaman
  menampilkan pesan bahwa data perlu dimuat ulang, bukan error mentah.
- **Input UI tidak valid** (jenis anomali di luar enam jenis, lebih dari dua anomali, rentang
  tanggal tidak valid): ditolak di batas sistem dengan pesan jelas.
- **Jejak eksekusi belum tersedia atau layanan tracing mati**: hasil run tetap tampil; tautan trace
  diganti keterangan bahwa jejak belum tersedia.
- **Reporter gagal**: koreksi tetap dianggap sah. Tiket bisa dibuat ulang tanpa duplikasi.

## Requirements *(mandatory)*

### Functional Requirements

**Antarmuka Web Demo**

- **FR-001**: Sistem MUST menyediakan satu halaman web publik tanpa login untuk menyuntik satu atau
  dua jenis anomali, menjalankan rekonsiliasi, melihat hasil, menyetujui atau menolak koreksi,
  mereset demo, dan memutar ulang run tersimpan.
- **FR-002**: Halaman MUST menampilkan linimasa langkah agen (nama langkah, status, durasi,
  percobaan ulang, perpindahan model) yang diperbarui selama run berjalan, serta tautan ke jejak
  eksekusi run tersebut.
- **FR-003**: Halaman MUST menampilkan angka selisih dan hasil query bukti dari kode
  deterministik; teks penjelasan model ditampilkan terpisah dan tidak dipakai sebagai sumber angka.
- **FR-004**: Tombol "Setujui" dan "Tolak" MUST hanya aktif untuk run berstatus
  `awaiting_approval`. Keputusan, waktu, dan alasan penolakan opsional MUST tersimpan pada run.
  Persetujuan juga dapat diberikan operator lewat CLI dan dicatat dengan sumber `cli`.
- **FR-005**: Semua input dari halaman MUST divalidasi di batas sistem sebelum diproses.
- **FR-006**: Label kebenaran skenario MUST hanya tampil ketika run berada pada status akhir yang
  tidak lagi menunggu keputusan (`clean`, `needs_manual_investigation`, `budget_exceeded`,
  `failed`, `rejected`, `resolved`, `unresolved`, `execution_failed`). Label MUST tidak tampil saat
  `running`, `awaiting_approval`, `approved`, atau `executing`, agar tidak memengaruhi keputusan.
- **FR-007**: Halaman MUST memulihkan tampilan run yang sedang atau sudah berjalan dari
  penyimpanan status ketika dimuat ulang.

**Executor (Satu-satunya Jalur Tulis)**

- **FR-008**: Executor MUST menolak eksekusi untuk run yang tidak berstatus disetujui manusia.
- **FR-009**: Sebelum menulis, Executor MUST memvalidasi ulang setiap koreksi dengan aturan
  keamanan yang sama seperti saat verifikasi, dan memastikan koreksi identik dengan yang
  diverifikasi dan disetujui.
- **FR-010**: Executor MUST hanya menulis ke tabel staging warehouse dengan jenis operasi yang
  diizinkan constitution. Data sumber dan tabel non-staging MUST tidak pernah ditulis, kecuali
  pembangunan ulang ringkasan warehouse dengan transformasi pipeline yang tetap (FR-012).
- **FR-011**: Executor MUST memakai kredensial tulis staging yang terpisah dari kredensial baca
  agen. Kredensial tulis MUST tidak pernah bisa diakses oleh komponen berbasis model.
- **FR-012**: Setelah menerapkan koreksi, Executor MUST membangun ulang ringkasan warehouse lalu
  menjalankan rekonsiliasi ulang deterministik, dan menyimpan selisih sebelum dan sesudah.
- **FR-013**: Run yang dieksekusi MUST berakhir dengan status `resolved` (selisih nol),
  `unresolved` (selisih tersisa), atau `execution_failed` (eksekusi gagal atau ditolak validasi).
- **FR-014**: Eksekusi MUST idempoten per run: permintaan persetujuan atau eksekusi berulang untuk
  run yang sama MUST tidak menerapkan koreksi lebih dari sekali.
- **FR-015**: Executor MUST menolak eksekusi bila kondisi data staging sudah berubah sejak
  verifikasi (persetujuan basi).
- **FR-016**: Setiap langkah eksekusi (validasi ulang, penulisan, pembangunan ulang, rekonsiliasi
  ulang) MUST tercatat sebagai langkah run dan masuk ke jejak eksekusi yang sama.

**Reporter**

- **FR-017**: Setelah eksekusi selesai (`resolved` atau `unresolved`) untuk run asal demo atau CLI,
  Reporter MUST membuat tepat satu GitHub Issue per run berisi ringkasan, kategori penyebab, bukti
  query beserta hasil angkanya, SQL koreksi, selisih sebelum/sesudah, status akhir, dan tautan
  jejak eksekusi. Run benchmark mencatat tiket sebagai `skipped` kecuali Reporter diaktifkan
  secara eksplisit.
- **FR-018**: Reporter MUST tidak membuat issue duplikat untuk run yang sudah punya issue, dan MUST
  menyimpan tautan issue pada run.
- **FR-019**: Kegagalan Reporter MUST tercatat sebagai peringatan dan MUST tidak mengubah status
  hasil koreksi.
- **FR-020**: Isi issue MUST tidak memuat secret, kredensial, atau data selain data sintetis.

**Perlindungan Live Demo**

- **FR-021**: Sistem MUST membatasi jumlah run rekonsiliasi baru per jam secara global (dapat
  dikonfigurasi) dan menolak permintaan di atas batas dengan pesan berisi kapan bisa mencoba lagi.
- **FR-022**: Sistem MUST mengizinkan paling banyak satu operasi pengubah status demo (suntik, run,
  eksekusi, reset) pada satu waktu, dengan pelepasan kunci otomatis setelah batas waktu.
- **FR-023**: Sistem MUST menyediakan reset demo yang mengembalikan staging dan ringkasan warehouse
  ke kondisi bersih.
- **FR-024**: Sistem MUST menyediakan putar ulang run tersimpan yang menampilkan run nyata lengkap
  tanpa memanggil layanan model, dengan label "rekaman".
- **FR-025**: Aplikasi MUST memvalidasi seluruh konfigurasi dan secret wajib saat mulai, gagal
  dengan pesan yang menyebut nama variabel yang hilang, dan tidak pernah menampilkan nilai secret
  di halaman, log, jejak, atau issue.

**Benchmark dan Bukti**

- **FR-026**: Sistem MUST menyediakan satu perintah benchmark yang menjalankan 30 skenario anomali
  (6 jenis × 5 seed) dan 5 run data bersih secara end-to-end, termasuk eksekusi koreksi dan
  rekonsiliasi ulang, lalu menulis hasilnya ke `bench/results.json`.
- **FR-027**: Persetujuan otomatis MUST hanya tersedia di mode benchmark, tercatat jelas pada
  setiap run sebagai persetujuan otomatis, dan MUST tidak bisa dipicu dari halaman demo publik.
- **FR-028**: Benchmark MUST mencatat setiap kegagalan apa adanya, melanjutkan ke skenario
  berikutnya, dan bisa dilanjutkan tanpa mengulang skenario yang sudah selesai.
- **FR-029**: Hasil benchmark MUST memuat metrik agregat: selisih terdeteksi, diagnosis benar,
  alarm palsu, koreksi tuntas, rata-rata panggilan model dan token per run, median waktu per run,
  dan jumlah run yang pulih dari error.
- **FR-030**: README MUST menyajikan hasil benchmark yang sama dengan isi `bench/results.json`,
  termasuk skenario gagal beserta analisis singkat, dengan nilai target berlabel "target".

**Deploy dan Pemeliharaan**

- **FR-031**: Aplikasi MUST bisa di-deploy sebagai live demo publik di hosting gratis dengan secret
  disimpan di pengelola secret hosting, bukan di repo.
- **FR-032**: Sistem MUST menyediakan pemeriksaan kesehatan terjadwal yang membangunkan demo dan
  memeriksa ketersediaan aplikasi, data sumber, dan data warehouse selama periode penjurian.
- **FR-033**: Repo MUST memuat prosedur singkat untuk memulihkan demo (memuat ulang data,
  me-reset demo, deploy ulang).
- **FR-034**: Status run baru (`rejected`, `approved`, `executing`, `resolved`, `unresolved`,
  `execution_failed`) MUST tersimpan di penyimpanan status yang sama dengan Fase 2 dan bisa
  diperiksa lewat perintah baris perintah.

### Key Entities

- **Run Rekonsiliasi (diperluas)**: entitas dari Fase 2 dengan status tambahan `rejected`,
  `approved`, `executing`, `resolved`, `unresolved`, `execution_failed`. Juga menyimpan keputusan
  persetujuan, ringkasan eksekusi, selisih sesudah koreksi, tautan issue, dan penanda apakah run
  berasal dari benchmark.
- **Keputusan Persetujuan**: keputusan manusia (atau otomatis khusus benchmark) atas satu run:
  jenis keputusan (setujui/tolak), sumber (UI atau benchmark), waktu, alasan opsional, dan sidik
  koreksi yang disetujui.
- **Catatan Eksekusi**: hasil kerja Executor: koreksi yang diterapkan berurutan, tabel staging
  yang ditulis, jumlah baris terdampak sebenarnya, selisih sebelum dan sesudah, status, dan error
  bila ada.
- **Tiket Laporan**: issue yang dibuat Reporter: nomor/tautan issue, run terkait, waktu
  pembuatan, dan status pembuatan (berhasil/gagal).
- **Kunci Demo**: penanda operasi pengubah status yang sedang berjalan: jenis operasi, run
  terkait, waktu mulai, dan waktu kedaluwarsa.
- **Kuota Run**: hitungan run baru dalam jendela satu jam untuk membatasi pemakaian kuota gratis.
- **Hasil Benchmark**: daftar hasil per skenario dan metrik agregat pada `bench/results.json`,
  beserta versi kode dan waktu eksekusi agar bisa ditelusuri.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Pengunjung baru menyelesaikan alur demo lengkap (suntik anomali → rekonsiliasi →
  setujui → selisih nol → tautan tiket) dalam waktu kurang dari 3 menit pada kondisi layanan
  normal, tanpa login dan tanpa petunjuk dari operator.
- **SC-002**: Pada benchmark resmi, koreksi tuntas (selisih menjadi nol setelah eksekusi) pada
  minimal 24 dari 30 skenario anomali *(target)*, dan 0 dari 5 run data bersih melaporkan masalah
  *(target)*. Angka hasil dilaporkan apa adanya.
- **SC-003**: 100% uji negatif Executor (run belum disetujui, run ditolak, koreksi berubah setelah
  verifikasi, target non-staging, persetujuan basi, persetujuan ganda) ditolak tanpa satu baris pun
  berubah di data sumber maupun tabel non-staging.
- **SC-004**: 100% run demo/CLI yang dieksekusi dengan hasil `resolved` atau `unresolved` memiliki tepat
  satu tiket laporan, atau peringatan tercatat bila pembuatan tiket gagal.
- **SC-005**: Setiap angka hasil di README dan halaman Devpost bisa ditelusuri ke
  `bench/results.json` (0 angka tanpa sumber).
- **SC-006**: Live demo merespons pemeriksaan kesehatan terjadwal dengan status sehat pada
  minimal 95% pemeriksaan selama 29 Desember 2026–8 Januari 2027, dan halaman tampil dalam waktu
  kurang dari 60 detik termasuk start dari kondisi tidur.
- **SC-007**: Ketika layanan model tidak tersedia, pengunjung tetap bisa melihat satu run lengkap
  lewat putar ulang dalam waktu kurang dari 10 detik.
- **SC-008**: 0 secret atau kredensial muncul di halaman, log, jejak eksekusi, tiket, maupun repo.
- **SC-009**: Biaya seluruh komponen Fase 3 tetap Rp0 dan pemakaian tetap di bawah kuota gratis,
  termasuk saat batas run per jam tercapai.

## Assumptions

- **Ketergantungan Fase 1 dan 2**: Profiler, Diff, penyuntik anomali, label kebenaran terisolasi,
  graf agen, guardrail SQL, ketahanan error, penyimpanan status run, dan tracing dari
  `specs/001-data-foundation` dan `specs/002-agents-and-guardrails` dipakai ulang tanpa diubah
  perilakunya.
- **Bentuk koreksi**: Executor menerapkan dua jenis operasi yang sudah ditetapkan Fase 2 dan
  constitution v1.1.0: pembuatan ulang tabel staging dari `SELECT` dan pemuatan ulang batch sumber
  ke staging. Ringkasan warehouse dibangun ulang dengan pipeline yang sudah ada. Tidak dibutuhkan
  amandemen constitution baru.
- **Satu lingkungan demo bersama**: live demo memakai satu set data sintetis bersama untuk semua
  pengunjung, bukan lingkungan per pengunjung. Karena itu berlaku kunci satu operasi dan tombol
  reset (KISS, Rp0).
- **Persetujuan oleh pengunjung anonim**: siapa pun yang membuka demo boleh menyetujui koreksi.
  Ini aman karena datanya sintetis, penulisan hanya ke staging, dan demo bisa di-reset. Gerbang
  manusia tetap ada karena persetujuan tetap berupa klik eksplisit di UI.
- **Rentang tanggal tetap**: demo memakai rentang data sintetis yang sudah dimuat (misalnya
  November 2026); pengunjung tidak mengatur rentang tanggal sendiri.
- **Batas default**: maksimal 6 run baru per jam secara global, batas waktu kunci demo 5 menit.
  Keduanya bisa dikonfigurasi lewat environment.
- **Tiket di repo proyek**: issue dibuat di repo GitHub publik proyek dengan label khusus demo,
  memakai token dengan izin minimal (hanya membuat issue).
- **Run tersimpan untuk putar ulang**: minimal satu run nyata yang lengkap (sampai `resolved` dan
  punya trace) dipilih operator dari hasil sebelumnya dan disimpan bersama aplikasi.
- **Benchmark dijalankan operator**: benchmark penuh dijalankan operator secara lokal atau manual
  karena memakan kuota. CI hanya menjalankan benchmark mini dengan model tiruan sesuai constitution.
- **Kontingensi jadwal**: bila tanggal 27 Desember terancam meleset, urutan pemotongan adalah:
  Reporter (US3), lalu pemeriksaan terjadwal (US6), lalu putar ulang. UI, Executor, benchmark, dan
  deploy tidak boleh dipotong.
