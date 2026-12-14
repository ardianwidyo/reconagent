# Research: UI Persetujuan, Executor, Reporter, dan Live Demo (Fase 3)

Semua keputusan di bawah dibuat setelah membaca kode Fase 1–2 di `src/reconagent/`. Tidak ada item
NEEDS CLARIFICATION tersisa.

## R1. UI: Streamlit dengan worker thread dan polling penyimpanan status

- **Decision**: Satu halaman Streamlit (`app/streamlit_app.py`). Operasi panjang (suntik, run,
  eksekusi, reset) berjalan di **satu worker thread bersama** (`ThreadPoolExecutor(max_workers=1)`
  yang dibuat lewat `st.cache_resource`, jadi satu per proses). Halaman tidak menunggu operasi
  selesai: linimasa dibaca ulang dari `RunStore` setiap 2 detik dengan `@st.fragment(run_every=...)`.
  `run_id` dibuat sebelum operasi dikirim ke worker, lalu disimpan di `st.query_params`. Dengan
  begitu halaman yang dimuat ulang tetap menampilkan run yang sama (FR-007).
- **Rationale**: graf LangGraph Fase 2 sudah menyimpan setiap `StepRecord` lewat
  `RunStore.save_step` begitu langkah selesai. UI cukup membaca data itu, jadi graf tidak perlu
  diubah. Data ada di Postgres, sehingga tampilan tetap utuh setelah reload atau restart container.
- **Perubahan kecil pada Fase 2**: `start_run(deps, request, *, run_id=None, origin="cli")`
  menerima `run_id` dari pemanggil. Perilaku lama tetap sama bila parameter tidak diisi.
- **Alternatives considered**: menjalankan graf langsung di script Streamlit (halaman terkunci
  sampai run selesai dan hilang saat reload); callback event dari graf ke UI (perlu mengubah graf
  dan antarmuka `Tracer`); backend API + frontend terpisah (melanggar KISS dan stack baku).

## R2. Executor: urutan kerja, idempoten, dan pemeriksaan persetujuan basi

- **Decision**: modul `src/reconagent/executor/` (kode deterministik, tanpa LLM). Urutannya:
  1. **Klaim atomik**: `RunStore.transition(run_id, expected="approved", new=executing_record)`
     memakai `UPDATE recon.runs SET ... WHERE run_id = %s AND status = %s RETURNING run_id`.
     Hanya satu pemanggil yang menang. Pemanggil berikutnya mendapat `RunStateError`. Ini menutup
     klik ganda dan dua tab (FR-014). Persetujuan juga memakai transisi yang sama
     (`awaiting_approval` → `approved`).
  2. **Sidik koreksi**: `ApprovalDecision.proposal_sha256` = SHA-256 dari JSON kanonik
     `FixProposal` (`model_dump_json` dengan kunci terurut) saat tombol ditekan. Executor menghitung
     ulang sidik dari run yang tersimpan. Bila berbeda, eksekusi ditolak (FR-009).
  3. **Validasi ulang**: `staging_ctas` → `validate_fix_sql(sql, "bigquery", dataset)`;
     `backfill_batch` → `validate_select(sql, "postgres", schemas=("pos",))` dan target harus
     `{dataset}.stg_pos_transactions` (FR-009, FR-010).
  4. **Persetujuan basi**: `StagingFingerprint` = `load_meta.scenario_id` + `COUNT(*)` +
     `SUM(amount)` dari `stg_pos_transactions`. Nilainya dihitung tepat setelah run mencapai
     `awaiting_approval`, saat kunci demo masih dipegang. Executor menghitung ulang sebelum menulis.
     Bila berbeda, run menjadi `execution_failed` dengan alasan "data berubah sejak verifikasi"
     (FR-015).
  5. **Tulis**: aksi diterapkan sesuai urutan di `FixProposal.actions` (lihat R3).
  6. **Bangun ulang ringkasan**: menjalankan `pipeline.load.FACT_SQL` yang sudah ada (konstanta
     kode, bukan SQL dari LLM).
  7. **Rekonsiliasi ulang**: `profiler.profile` + `diff.run_diff` memakai kredensial baca untuk
     rentang tanggal run. Hasilnya `resolved` bila `discrepancy_count == 0`, selain itu
     `unresolved` (FR-012, FR-013).
  Setiap langkah dicatat sebagai `StepRecord` dengan `step_name` baru (`approval`, `executor`,
  `rereconcile`, `reporter`) dan sebagai span pada trace yang sama (FR-016).
- **Rationale**: compare-and-set di Postgres sudah cukup untuk mencegah eksekusi ganda tanpa tabel
  kunci tambahan. Sidik koreksi dan sidik staging menutup dua jenis "persetujuan basi" dengan
  kueri yang murah.
- **Alternatives considered**: kunci aplikasi di memori saja (hilang saat restart dan tidak aman bila
  ada dua replika); membandingkan seluruh isi staging (memindai seluruh tabel tanpa manfaat
  berarti).

## R3. Bentuk penulisan koreksi di BigQuery sandbox

- **Decision**:
  - `staging_ctas`: `BigQueryWriter.execute_ctas(sql)` yang sudah ada. Fallback lewat tabel tujuan
    sudah tersedia bila DDL ditolak.
  - `backfill_batch`: Executor menjalankan SELECT yang disetujui dengan **kredensial baca** Postgres,
    mengambil `transaction_id` dari hasilnya (kolom ini wajib; bila tidak ada, eksekusi ditolak),
    lalu mengambil transaksi lengkap untuk ID tersebut lewat kode `pipeline.extract`, mengubahnya
    dengan `pipeline.transform.to_staging` (peta outlet bawaan dari `pos.outlet`), dan menambahkan
    baris lewat **load job `WRITE_APPEND`**. Metode baru: `BigQueryWriter.append_rows(table, rows)`.
    ID yang sudah ada di staging dibuang dulu agar tidak terjadi duplikasi.
- **Rationale**: constitution v1.1.0 Prinsip I mengizinkan penulisan staging lewat *load job* dan
  CTAS. Baris backfill dibentuk oleh transformasi ETL yang sama seperti pemuatan normal, bukan oleh
  kolom yang dipilih LLM. Bentuk staging pun selalu konsisten dengan skema
  `bq_schema.TABLE_SCHEMAS`.
- **Alternatives considered**: `INSERT` DML (ditolak sandbox); menulis ulang seluruh staging dengan
  CTAS `UNION ALL` dari sumber (lintas sistem, tidak mungkin dalam satu query BigQuery).

## R4. Kredensial di Hugging Face Space

- **Decision**: Settings menerima isi JSON service account lewat env var baru
  `RECON_BQ_READER_CREDENTIALS_JSON` dan `RECON_BQ_WRITER_CREDENTIALS_JSON` (`SecretStr`) sebagai
  alternatif dari path file. `build_client` memakai `Client.from_service_account_info` bila JSON
  diisi. Kedua bentuk saling eksklusif per peran, dan nilai JSON masuk ke `Settings.secrets()` agar
  disamarkan di log. Pemisahan peran tetap: graf agen hanya menerima `WarehouseReader` dan
  `SourceReader`; `WarehouseWriter` hanya dibuat oleh `executor` dan `demo.reset`. Pemisahan ini
  dijaga tes arsitektur (`tests/architecture/test_agent_isolation.py` diperluas).
- **Rationale**: Secrets HF Space berupa env var, bukan file. Menulis kunci ke disk container
  menambah permukaan kebocoran.
- **Alternatives considered**: menulis file kunci saat start (sisa file di disk); Workload Identity
  (tidak tersedia di HF Space).

## R5. Reporter: template deterministik + GitHub REST API

- **Decision**: `src/reconagent/reporter/` merender isi issue dari template Markdown deterministik
  (lihat [contracts/issue-body.md](contracts/issue-body.md)) **tanpa memanggil LLM**. Isinya:
  ringkasan, kategori penyebab, hipotesis (teks dari model, diberi label), query bukti, angka dari
  `DiffResult` sebelum dan sesudah, SQL koreksi, dan tautan trace. Issue dibuat lewat
  `POST /repos/{owner}/{repo}/issues` memakai `httpx` dengan *fine-grained token* yang hanya punya
  izin *Issues: write* untuk repo ini (`RECON_GITHUB_TOKEN`, `RECON_GITHUB_REPO`). Label:
  `reconagent-demo`.
  - **Tanpa duplikasi**: klaim `report.status = "pending"` lewat `RunStore.transition` sebelum
    memanggil API. Isi issue memuat penanda `<!-- reconagent-run:{run_id} -->`. Pada percobaan ulang
    setelah `failed` atau `pending` yang basi, Reporter mencari penanda itu
    (`GET /search/issues?q=...`) sebelum membuat issue baru.
  - Kegagalan disimpan sebagai `report.status = "failed"` dengan pesan error yang sudah disamarkan.
    Status hasil koreksi tidak berubah (FR-019).
- **Rationale**: Prinsip II mewajibkan angka berasal dari kode. Template tanpa LLM menghemat kuota
  free tier dan selalu bisa diuji. Spesifikasi induk menyebut Reporter sebagai "LLM + API".
  Penyimpangan ini dicatat di sini: tidak ada informasi yang hilang karena penjelasan penyebab
  sudah ditulis oleh Root Cause Agent.
- **Alternatives considered**: ringkasan oleh LLM (memakan kuota dan berisiko mengarang angka);
  library PyGithub (dependensi tambahan untuk satu endpoint); GitHub App (penyiapan lebih berat).
- **Dependensi**: `httpx` sudah terpasang secara transitif lewat `google-genai`. Kini dideklarasikan
  eksplisit di `pyproject.toml`.

## R6. Perlindungan live demo: kunci, kuota run, reset, putar ulang

- **Decision**:
  - **Kunci demo**: tabel satu baris `recon.demo_lock(id=1, holder, operation, run_id, acquired_at,
    expires_at)`. Kunci diambil dengan
    `UPDATE ... SET ... WHERE id = 1 AND (holder IS NULL OR expires_at < now()) RETURNING holder`.
    Masa berlaku default 300 detik (`RECON_DEMO_LOCK_SECONDS`), sedikit di atas batas waktu run
    180 detik. Kunci dilepas di blok `finally` worker (FR-022).
  - **Kuota run**: `SELECT count(*) FROM recon.runs WHERE origin = 'demo' AND created_at >
    now() - interval '1 hour'`. Batas default 6 (`RECON_DEMO_RUNS_PER_HOUR`). Pesan "coba lagi"
    dihitung dari `created_at` run tertua di jendela itu + 1 jam (FR-021).
  - **Reset**: memakai `pipeline.service.load_scenario` dengan `ScenarioSpec` tanpa anomali, jalur
    ETL yang sama seperti `recon data load` (FR-023).
  - **Putar ulang**: file `app/replay/*.json` sesuai
    [contracts/replay-run.schema.json](contracts/replay-run.schema.json). File ini diekspor dari run
    nyata lewat `recon run export <run_id>`, divalidasi saat start, dan ditampilkan dengan
    komponen yang sama seperti run langsung ditambah label "Rekaman". Putar ulang tidak memanggil
    model maupun basis data (FR-024).
- **Rationale**: semuanya memakai Postgres yang sudah ada, jadi aman dari restart container.
  Tidak perlu layanan tambahan.
- **Alternatives considered**: Redis atau Upstash untuk rate limit (layanan baru); kuota per
  pengunjung lewat cookie (mudah diakali, dan kuota Gemini memang global).

## R7. Hosting: Hugging Face Spaces (Docker)

- **Decision**: `Dockerfile` di root (base `python:3.12-slim`, `uv sync --frozen --no-dev`, user
  non-root UID 1000, `EXPOSE 7860`, perintah
  `streamlit run app/streamlit_app.py --server.port 7860 --server.address 0.0.0.0`). Deploy lewat
  workflow manual `.github/workflows/deploy-space.yml` yang memakai `huggingface_hub` untuk
  mengunggah `Dockerfile`, `pyproject.toml`, `uv.lock`, `src/`, dan `app/`, ditambah
  `README.md` khusus Space yang dibuat dari `deploy/space-README.md` (front matter `sdk: docker`,
  `app_port: 7860`). README repo GitHub tidak memuat front matter HF.
  Secret (`RECON_*`) diatur di Settings Space. `HF_TOKEN` (write, khusus Space ini) disimpan di
  GitHub Secrets.
- **Rationale**: stack baku constitution. Gratis dan tanpa kartu kredit. Space boleh tidur saat
  sepi, dan hal itu dicatat di README serta ditangani R8.
- **Alternatives considered**: Streamlit Community Cloud (tidak mendukung Dockerfile dan butuh repo
  publik dengan entri khusus); Cloud Run (butuh billing).

## R8. Tetap hidup selama penjurian

- **Decision**: workflow terjadwal `.github/workflows/keepalive.yml` (cron setiap 6 jam, ditambah
  `workflow_dispatch`) yang:
  1. mengirim `GET` ke URL Space (membangunkan Space bila tidur) lalu ke
     `{space_url}/_stcore/health` dengan beberapa percobaan ulang, total batas waktu 5 menit;
  2. menjalankan `uv run recon health --json` dengan GitHub Secrets. Perintah ini memeriksa koneksi
     Postgres baca, keberadaan dan jumlah baris `fact_sales_daily` serta `stg_pos_transactions`
     di BigQuery, dan konfigurasi wajib. Exit code `1` disertai nama komponen yang gagal.
  Kegagalan workflow mengirim email notifikasi bawaan GitHub ke operator. Pemulihan manual ada di
  `docs/runbook.md` (FR-033).
- **Rationale**: tanpa layanan monitoring tambahan. GitHub Actions gratis untuk repo publik.
- **Alternatives considered**: UptimeRobot (akun layanan lain); tanpa pemeriksaan (risiko demo mati
  saat dinilai).

## R9. Benchmark resmi `make bench`

- **Decision**: perintah baru `recon bench --seeds 42,43,44,45,46 --out bench/results.json
  [--resume] [--with-reporter]`. Modul `src/reconagent/bench/` memperluas pola
  `gate/agent_runner.py`. Untuk tiap skenario: muat skenario → `start_run(origin="bench")` → bila
  `awaiting_approval`, catat `ApprovalDecision(source="bench_auto")` → `execute_run` →
  rekonsiliasi ulang. Hasil ditulis **setelah setiap skenario** secara atomik (tulis ke file
  sementara lalu `os.replace`). Dengan `--resume`, kunci `(seed, expected_cause)` yang sudah ada
  dilewati (FR-028). Reporter mati secara bawaan agar tidak membuat 30 issue.
  - Persetujuan otomatis hanya bisa dibuat oleh `bench.runner`. Konstruktor
    `ApprovalDecision(source="bench_auto")` ditolak oleh layanan UI (`demo.service` hanya menerima
    `source="ui"`). Batasan ini dijaga tes arsitektur (FR-027).
  - `recon bench report --in bench/results.json` mencetak tabel Markdown. Tes kontrak memastikan
    bagian `<!-- bench:start -->…<!-- bench:end -->` di README sama persis dengan hasil render
    file tersebut bila file ada (FR-030, SC-005).
- **Rationale**: Prinsip V. Satu sumber angka yang bisa diulang, kegagalan ikut tercatat, dan
  benchmark yang tahan kuota habis lewat `--resume`.
- **CI**: benchmark mini yang sama dijalankan dengan DuckDB + `FakeLLMClient` untuk 1 seed
  (sesuai constitution), bukan layanan nyata.

## R10. Tautan trace yang bisa dibuka juri

- **Decision**: run dengan `origin` `demo` atau `bench` menandai trace Langfuse sebagai publik
  (`public=True` pada trace) agar juri bisa membukanya tanpa akun. URL trace memakai format proyek
  Langfuse (`{host}/project/{project_id}/traces/{trace_id}`) dengan `RECON_LANGFUSE_PROJECT_ID`.
  Bila nilainya kosong, dipakai format Fase 2. Bila tracer berjalan sebagai no-op, UI menampilkan
  "jejak eksekusi belum tersedia".
- **Rationale**: Prinsip IV dan checklist submission ("trace Langfuse publik").
- **Catatan implementasi**: dukungan `public=True` pada versi SDK yang terpasang diverifikasi
  dengan tes kontrak tracer. Bila tidak didukung, operator menandai trace contoh sebagai publik
  secara manual dan tautannya dimasukkan ke file putar ulang.

## R11. Migrasi skema Postgres

- **Decision**: `adapters/ddl/postgres.sql` diperluas secara idempoten:
  `ALTER TABLE recon.runs ADD COLUMN IF NOT EXISTS origin text NOT NULL DEFAULT 'cli'`. Constraint
  `CHECK` status dan `step_name` diganti lewat `DROP CONSTRAINT IF EXISTS` lalu `ADD CONSTRAINT`
  dengan nilai baru. Ditambah tabel `recon.demo_lock` dan baris awalnya
  (`INSERT ... ON CONFLICT DO NOTHING`), serta indeks `recon.runs (origin, created_at)`. Semua
  dijalankan lewat `recon db init` (pemilik DB). Hak `recon_writer` tetap `SELECT, INSERT, UPDATE`.
- **Rationale**: tidak perlu alat migrasi. Pola idempoten Fase 1–2 dipertahankan.
