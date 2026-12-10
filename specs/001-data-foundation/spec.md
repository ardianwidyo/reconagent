# Feature Specification: Fondasi Data Rekonsiliasi (Fase 1)

**Feature Branch**: `001-data-foundation`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "Fase 1 fondasi data dari ReconAgent-spec.md"

## Ringkasan

Fase 1 menyiapkan semua yang dibutuhkan sebelum agen LLM bekerja: data transaksi sintetis jaringan
ritel BBM fiktif "Nusa Fuel", salinannya di data warehouse lewat pipeline harian sederhana,
penyuntikan enam jenis anomali dengan label kebenaran, serta dua komponen deterministik, yaitu
**Profiler** (agregat kedua sisi) dan **Diff** (daftar selisih beserta petunjuk statistik).

Gerbang fase (16 Desember 2026): Diff menemukan selisih dari keenam jenis anomali dan tidak
melaporkan apa pun pada data bersih.

## User Scenarios & Testing *(mandatory)*

Aktor utama adalah **pengembang/operator demo** (pemilik repo) dan, belakangan, **juri** yang
membuat ulang data dan menjalankan benchmark. Fase ini belum punya UI; semua dijalankan lewat
perintah.

### User Story 1 - Membangkitkan data bersih yang identik di kedua sisi (Priority: P1)

Operator menjalankan satu perintah dengan seed tertentu untuk membuat data transaksi per struk
Nusa Fuel (20 outlet, beberapa produk BBM, rentang tanggal tertentu) di sistem sumber, lalu
menjalankan pipeline harian yang memuat data tersebut ke data warehouse (lapisan staging per
transaksi dan tabel fakta penjualan harian).

**Why this priority**: tanpa dua sisi data yang konsisten, tidak ada yang bisa direkonsiliasi.
Data bersih juga menjadi dasar ukuran alarm palsu.

**Independent Test**: bangkitkan data dengan seed X dua kali di lingkungan kosong; kedua hasil
identik baris per baris, dan total per tanggal-outlet-produk di sumber sama persis dengan di
warehouse.

**Acceptance Scenarios**:

1. **Given** lingkungan kosong, **When** operator membangkitkan data dengan seed 42 untuk 30 hari,
   **Then** sistem sumber berisi transaksi untuk 20 outlet di setiap hari dalam rentang tersebut.
2. **Given** data sumber sudah ada, **When** pipeline harian dijalankan tanpa anomali,
   **Then** staging berisi tepat satu baris per transaksi sumber dan tabel fakta harian memiliki
   total liter dan nilai rupiah yang sama persis dengan agregat sumber.
3. **Given** data pernah dibangkitkan dengan seed 42, **When** dibangkitkan ulang dengan seed 42
   setelah reset, **Then** isi data dan sidik jarinya (*checksum*) identik dengan sebelumnya.
4. **Given** seed berbeda (43), **When** data dibangkitkan, **Then** isi data berbeda dari seed 42.

---

### User Story 2 - Menyuntikkan anomali berlabel (Priority: P1)

Operator memilih satu atau dua jenis anomali dari enam jenis, lalu sistem menyuntikkannya ke jalur
pemuatan warehouse dan mencatat label kebenaran (jenis anomali, outlet, tanggal, dan dampak yang
diharapkan) untuk skenario tersebut.

| Anomali | Efek yang disuntikkan |
| --- | --- |
| Transaksi dobel | Sebagian struk dimuat dua kali ke warehouse |
| Pergeseran timezone | Transaksi 00.00–07.00 WIB dicatat dengan tanggal UTC (tanggal sebelumnya) |
| Data terlambat | Batch satu outlet masuk ke tanggal H+1, bukan hari H |
| Batch gagal dimuat | Satu batch outlet-tanggal tidak pernah masuk ke warehouse |
| Mapping master data salah | Kode outlet lama dipetakan ke outlet lain |
| Pembulatan | Harga per liter dibulatkan sebelum dikalikan volume |

**Why this priority**: anomali berlabel adalah bahan uji Diff sekarang dan bahan benchmark
(30 skenario = 6 jenis × 5 seed) di fase berikutnya.

**Independent Test**: suntik tiap jenis anomali satu per satu pada data bersih; periksa bahwa
warehouse berubah sesuai efek di tabel dan label kebenaran tersimpan, sementara data sumber tidak
berubah.

**Acceptance Scenarios**:

1. **Given** data bersih seed 42, **When** operator menyuntik "transaksi dobel", **Then** sebagian
   `transaction_id` muncul lebih dari sekali di staging warehouse, dan label mencatat jumlah struk
   yang didobelkan.
2. **Given** data bersih, **When** operator menyuntik dua jenis anomali sekaligus, **Then** kedua
   efek muncul di warehouse dan label mencatat keduanya.
3. **Given** anomali sudah disuntik, **When** operator mereset skenario, **Then** warehouse kembali
   identik dengan kondisi bersih untuk seed yang sama.
4. **Given** jenis dan seed anomali yang sama, **When** disuntik ulang, **Then** baris yang
   terdampak identik dengan suntikan sebelumnya.

---

### User Story 3 - Profiler dan Diff menemukan selisih beserta petunjuknya (Priority: P1)

Operator menjalankan Profiler untuk rentang tanggal tertentu, lalu Diff. Profiler menghasilkan
agregat per tanggal, outlet, dan produk di kedua sisi. Diff membandingkan keduanya dan menghasilkan
daftar selisih yang diurutkan dari dampak terbesar, beserta petunjuk statistik yang membedakan
jenis anomali.

**Why this priority**: ini gerbang fase 1 dan masukan utama Root Cause Agent di fase 2.

**Independent Test**: untuk setiap jenis anomali, jalankan Profiler dan Diff pada skenario
berlabel; selisih terdeteksi dan petunjuk khas jenis itu ada di hasil. Pada data bersih, daftar
selisih kosong.

**Acceptance Scenarios**:

1. **Given** data bersih, **When** Profiler dan Diff dijalankan, **Then** daftar selisih kosong.
2. **Given** anomali "transaksi dobel", **When** Diff dijalankan, **Then** hasil memuat selisih
   lebih di warehouse dan petunjuk "ID transaksi duplikat" beserta jumlahnya.
3. **Given** anomali "pergeseran timezone", **When** Diff dijalankan, **Then** hasil menunjukkan
   selisih berpasangan antar-tanggal yang berdekatan dan petunjuk bahwa selisih terkonsentrasi
   pada transaksi jam 00.00–07.00 WIB.
4. **Given** anomali "data terlambat", **When** Diff dijalankan, **Then** hasil menunjukkan satu
   outlet kurang di hari H dan lebih di hari H+1 dengan nilai yang sama, ditandai sebagai pola
   "berpindah tanggal".
5. **Given** anomali "batch gagal dimuat", **When** Diff dijalankan, **Then** hasil menunjukkan
   satu outlet-tanggal yang ada di sumber tetapi kosong di warehouse.
6. **Given** anomali "mapping master data salah", **When** Diff dijalankan, **Then** total jaringan
   cocok, tetapi dua outlet memiliki selisih berlawanan tanda dengan nilai absolut sama, ditandai
   sebagai pola "saling mengimbangi".
7. **Given** anomali "pembulatan", **When** Diff dijalankan, **Then** hasil menunjukkan selisih
   kecil yang tersebar di sebagian besar outlet, ditandai sebagai pola "selisih kecil merata".
8. **Given** hasil Diff, **When** operator membacanya, **Then** setiap selisih menyertakan query
   bukti yang dapat dijalankan ulang untuk mereproduksi angka tersebut.

---

### User Story 4 - Uji gerbang fase dengan satu perintah (Priority: P2)

Operator menjalankan satu perintah yang membangkitkan data untuk sejumlah seed, menyuntik setiap
jenis anomali, menjalankan Profiler dan Diff, lalu membandingkan hasil dengan label kebenaran dan
menulis ringkasan hasil ke file.

**Why this priority**: membuktikan gerbang 16 Desember secara berulang, dan menjadi kerangka awal
benchmark lengkap di fase 3. Bisa ditunda tanpa memblokir fase 2.

**Independent Test**: jalankan perintah untuk 1 seed; file hasil memuat 6 skenario anomali dan
1 skenario bersih, masing-masing berstatus terdeteksi/tidak terdeteksi.

**Acceptance Scenarios**:

1. **Given** lingkungan siap, **When** perintah dijalankan untuk 5 seed, **Then** file hasil memuat
   30 skenario anomali dan 5 skenario bersih beserta status deteksinya.
2. **Given** ada skenario yang gagal terdeteksi, **When** perintah selesai, **Then** kegagalan
   tetap tercatat di file hasil dan perintah keluar dengan status gagal.

---

### Edge Cases

- Rentang tanggal Profiler di luar rentang data: hasil kosong dengan pesan jelas, bukan error.
- Pergeseran timezone pada tanggal pertama rentang: selisih "hilang" ke tanggal sebelum rentang;
  Diff tetap menandai kekurangan di tanggal pertama dan menyarankan memperluas rentang.
- Data terlambat pada tanggal terakhir rentang: hanya kekurangan hari H yang terlihat; Diff
  menandainya sebagai kemungkinan "belum dimuat" atau "terlambat".
- Dua anomali yang menyentuh outlet-tanggal yang sama: kedua petunjuk tetap muncul, selisih tidak
  dihitung ganda.
- Outlet tanpa transaksi untuk produk tertentu di suatu hari: dianggap nol di kedua sisi, bukan
  selisih.
- Koneksi ke sistem sumber atau warehouse gagal: perintah berhenti dengan pesan yang menyebut sisi
  mana yang gagal, tanpa hasil parsial yang menyesatkan.
- Query Profiler melebihi batas byte pindaian yang dikonfigurasi: ditolak sebelum dijalankan.
- Generator dijalankan dua kali tanpa reset: data tidak terduplikasi (operasi idempoten atau
  ditolak dengan pesan jelas).

## Requirements *(mandatory)*

### Functional Requirements

**Data sintetis**

- **FR-001**: Sistem MUST membangkitkan transaksi per struk untuk 20 outlet fiktif Nusa Fuel,
  beberapa produk BBM fiktif, dan rentang tanggal yang dapat dikonfigurasi (default 30 hari).
- **FR-002**: Setiap transaksi MUST memiliki ID transaksi unik, outlet, produk, waktu transaksi
  dalam WIB, volume liter, harga per liter, dan nilai rupiah.
- **FR-003**: Pembangkitan MUST deterministik: seed dan konfigurasi yang sama menghasilkan data
  identik; sistem MUST melaporkan sidik jari (*checksum*) data yang dihasilkan.
- **FR-004**: Data MUST sepenuhnya sintetis; tidak ada data pelanggan atau klien nyata.
- **FR-005**: Distribusi waktu transaksi MUST mencakup jam 00.00–07.00 WIB setiap hari agar
  anomali timezone dapat teramati.
- **FR-006**: Sistem MUST menyediakan master data outlet, termasuk kode outlet lama dan baru, agar
  anomali mapping dapat disuntikkan.

**Pipeline harian**

- **FR-007**: Sistem MUST memuat data sumber ke warehouse dalam batch per outlet per tanggal, ke
  lapisan staging per transaksi, lalu menyusun tabel fakta penjualan harian per tanggal, outlet,
  dan produk.
- **FR-008**: Tanpa anomali, total liter dan rupiah per tanggal-outlet-produk di tabel fakta MUST
  sama persis dengan agregat sumber.
- **FR-009**: Sistem MUST dapat mereset warehouse ke kondisi bersih untuk seed tertentu.

**Penyuntikan anomali**

- **FR-010**: Sistem MUST dapat menyuntikkan masing-masing dari enam jenis anomali (lihat tabel
  di User Story 2), sendiri-sendiri atau dua sekaligus.
- **FR-011**: Penyuntikan MUST hanya mengubah sisi warehouse; data sumber tidak boleh berubah.
- **FR-012**: Penyuntikan MUST deterministik berdasarkan seed, dan baris yang terdampak MUST dapat
  dipilih ulang secara identik.
- **FR-013**: Setiap skenario MUST menyimpan label kebenaran: ID skenario, seed, jenis anomali,
  outlet dan tanggal terdampak, serta perkiraan dampak (liter dan rupiah).
- **FR-014**: Label kebenaran MUST disimpan terpisah dari data yang dibaca Profiler dan Diff, agar
  komponen deteksi tidak dapat "mengintip" jawabannya.

**Profiler**

- **FR-015**: Profiler MUST menghasilkan, untuk rentang tanggal tertentu, agregat jumlah
  transaksi, total liter, dan total rupiah per tanggal, outlet, dan produk dari kedua sisi.
- **FR-016**: Profiler MUST juga menghasilkan agregat per jam (WIB) dan jumlah ID transaksi
  duplikat di staging warehouse sebagai bahan petunjuk.
- **FR-017**: Profiler MUST hanya membaca data (tidak menulis ke sumber maupun warehouse), dan
  setiap query ke warehouse MUST dicek perkiraan byte pindaiannya serta ditolak bila melebihi batas.

**Diff**

- **FR-018**: Diff MUST membandingkan agregat kedua sisi dan menghasilkan daftar selisih pada
  tingkat tanggal-outlet-produk, diurutkan dari nilai rupiah absolut terbesar.
- **FR-019**: Selisih dihitung oleh kode deterministik; setiap selisih ≥ Rp1 atau ≥ 0,001 liter
  dianggap selisih. Data bersih MUST menghasilkan nol selisih.
- **FR-020**: Diff MUST menghasilkan petunjuk statistik berikut bila polanya ada: ID transaksi
  duplikat; konsentrasi selisih per jam; pasangan selisih berpindah tanggal (H kurang, H+1 lebih
  dengan nilai sama); outlet-tanggal kosong di warehouse; pasangan outlet dengan selisih
  berlawanan tanda yang saling mengimbangi; selisih kecil yang merata di banyak outlet.
- **FR-021**: Diff MUST TIDAK menyimpulkan penyebab; ia hanya melaporkan selisih dan petunjuk.
  Penalaran penyebab adalah tugas fase 2.
- **FR-022**: Setiap selisih dan petunjuk MUST menyertakan query bukti yang dapat dijalankan ulang
  untuk mereproduksi angkanya.
- **FR-023**: Hasil Diff MUST memiliki struktur data tetap yang tervalidasi, agar dapat dipakai
  langsung oleh agen di fase 2.

**Operasi dan keamanan**

- **FR-024**: Semua operasi (bangkitkan, muat, suntik, reset, profil, diff, uji gerbang) MUST dapat
  dijalankan lewat perintah tanpa UI.
- **FR-025**: Kredensial MUST dibaca dari environment, tidak pernah dari kode atau file yang
  di-commit; perintah MUST gagal dengan pesan jelas bila kredensial yang diperlukan tidak ada.
- **FR-026**: Profiler dan Diff MUST memakai kredensial baca saja; hanya generator, pipeline, dan
  penyuntik anomali (perkakas penyiapan data, bukan agen) yang memakai kredensial tulis, dan
  hanya perintah inisialisasi database yang memakai kredensial admin (lihat juga FR-017).
- **FR-027**: Setiap kegagalan MUST dilaporkan dengan pesan yang menyebut langkah dan sisi data
  yang gagal; tidak ada error yang ditelan diam-diam.

### Key Entities

- **Outlet**: SPBU fiktif Nusa Fuel; kode outlet, kode lama (jika ada), nama, wilayah.
- **Produk**: jenis BBM fiktif; kode produk, nama, harga per liter.
- **Transaksi Sumber**: satu struk di sistem sumber; ID transaksi, outlet, produk, waktu (WIB),
  liter, harga per liter, nilai rupiah.
- **Transaksi Staging**: salinan transaksi di warehouse per batch; sama dengan transaksi sumber
  ditambah identitas batch dan tanggal muat.
- **Penjualan Harian**: agregat warehouse per tanggal, outlet, produk; jumlah transaksi, liter,
  rupiah.
- **Skenario**: satu kombinasi seed + nol/satu/dua anomali; memiliki ID dan label kebenaran.
- **Label Kebenaran**: jenis anomali, outlet dan tanggal terdampak, perkiraan dampak.
- **Profil**: hasil Profiler untuk satu rentang tanggal di kedua sisi.
- **Selisih**: satu baris perbedaan tanggal-outlet-produk; nilai sumber, nilai warehouse, selisih
  liter dan rupiah, query bukti.
- **Petunjuk**: pola statistik yang ditemukan Diff; jenis petunjuk, entitas terkait, angka
  pendukung, query bukti.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Untuk 5 seed × 6 jenis anomali (30 skenario), selisih terdeteksi pada 30 dari 30
  skenario.
- **SC-002**: Pada 30 skenario tersebut, petunjuk khas jenis anomali yang disuntikkan muncul di
  hasil Diff pada minimal 28 dari 30 skenario.
- **SC-003**: Pada 5 skenario data bersih, Diff melaporkan 0 selisih (0 alarm palsu).
- **SC-004**: Pembangkitan ulang dengan seed yang sama menghasilkan sidik jari data identik pada
  100% percobaan.
- **SC-005**: Dari lingkungan kosong, operator dapat membangkitkan data 30 hari, memuatnya, dan
  menyuntik satu anomali dalam waktu di bawah 10 menit.
- **SC-006**: Profiler dan Diff untuk rentang 30 hari selesai dalam waktu di bawah 2 menit per
  skenario.
- **SC-007**: Seluruh operasi fase 1 berjalan pada kuota gratis tanpa biaya, dengan pemakaian
  pindaian warehouse per skenario jauh di bawah kuota bulanan gratis (target < 1% kuota per
  skenario).
- **SC-008**: Juri dapat membuat ulang data dan menjalankan uji gerbang hanya dengan mengikuti
  instruksi di README, tanpa langkah manual tambahan selain mengisi kredensial.

## Assumptions

- Volume default: 20 outlet, 3 produk BBM fiktif (nama generik, bukan merek dagang nyata), 30 hari,
  sekitar 150–400 transaksi per outlet per hari; cukup realistis dan tetap jauh di bawah kuota
  gratis.
- Tanggal bisnis memakai zona waktu WIB (UTC+7); tanggal UTC hanya muncul sebagai efek anomali.
- Toleransi selisih adalah satuan terkecil (Rp1 dan 0,001 liter) karena data bersih diproses
  dengan aritmetika desimal yang presisi, sehingga data bersih selalu cocok persis.
- Anomali pembulatan dirancang menghasilkan selisih ≥ Rp1 per outlet-hari agar terdeteksi.
- Fase ini tidak memiliki UI; UI Streamlit, agen LLM, approval, dan Executor ada di fase 2–3.
- Uji gerbang (User Story 4) adalah versi awal benchmark; metrik diagnosis penyebab dan koreksi
  baru diukur setelah fase 2.
- Bergantung pada akun gratis sistem sumber (Neon Postgres) dan data warehouse (BigQuery sandbox)
  sesuai stack baku di constitution; tabel sandbox kedaluwarsa setelah 60 hari, sehingga data
  harus dibangkitkan ulang setelah itu (aman untuk periode penjurian).
- Tidak ada git branch fitur yang dibuat otomatis karena ekstensi git Spec Kit tidak dipasang;
  pengerjaan berlangsung di `main` kecuali pemilik repo memutuskan lain.
