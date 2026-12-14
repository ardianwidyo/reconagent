# Data Model: Fase 3

Semua model berupa Pydantic `Frozen` (immutable) di `src/reconagent/domain/`. Perubahan selalu
menghasilkan objek baru lewat `model_copy(update=...)`. Model Fase 2 (`RunRecord`, `StepRecord`,
`FixProposal`, `DiffResult`) dipakai ulang dan diperluas tanpa mengubah arti field lamanya.

## 1. `RunRecord` (diperluas, `domain/runs.py`)

Field baru (semua opsional atau punya default, sehingga snapshot Fase 2 tetap terbaca):

| Field | Tipe | Keterangan |
| --- | --- | --- |
| `schema_version` | `Literal["1.0", "1.1"]` | Run baru ditulis `"1.1"` |
| `origin` | `Literal["cli", "demo", "bench"]` = `"cli"` | Sumber run; dipakai kuota demo dan publikasi trace |
| `staging_fingerprint` | `StagingFingerprint \| None` | Dihitung saat run mencapai `awaiting_approval` |
| `approval` | `ApprovalDecision \| None` | Keputusan setuju atau tolak |
| `execution` | `ExecutionRecord \| None` | Hasil Executor |
| `report` | `ReportTicket \| None` | Hasil Reporter |

`RunStatus` ditambah: `rejected`, `approved`, `executing`, `resolved`, `unresolved`,
`execution_failed`.

`TERMINAL_RUN_STATUSES` (tidak bisa di-*resume* oleh graf) ditambah semua status baru.
`awaiting_approval` tetap terminal bagi graf, tetapi bisa bertransisi lewat persetujuan.

### Transisi status

```text
running ──graph──▶ clean | needs_manual_investigation | budget_exceeded | failed   (akhir)
running ──graph──▶ awaiting_approval
awaiting_approval ──Tolak (UI)──────────────▶ rejected                            (akhir)
awaiting_approval ──Setujui (UI / CLI / bench_auto)──▶ approved
approved ──klaim Executor──▶ executing
executing ──selisih 0──▶ resolved                                                  (akhir)
executing ──selisih tersisa──▶ unresolved                                          (akhir)
executing ──sidik/validasi/stale/error──▶ execution_failed                         (akhir)
```

Executor selalu mengklaim `approved → executing` lebih dulu. Semua kegagalan (sidik koreksi,
validasi ulang, data basi, error layanan) berakhir `executing → execution_failed`. Run `approved`
yang tidak pernah diklaim (worker mati) dibersihkan dengan klaim yang sama lalu diakhiri
`execution_failed`, sehingga tidak ada transisi baru yang dibutuhkan.

`LABEL_VISIBLE_STATUSES` (label kebenaran boleh tampil, FR-006): `clean`,
`needs_manual_investigation`, `budget_exceeded`, `failed`, `rejected`, `resolved`, `unresolved`,
`execution_failed`.

Setiap panah memakai `RunStore.transition(run_id, expected_status, new_record)` (compare-and-set).
Transisi yang tidak tercantum di atas ditolak dengan `RunStateError`. Tabel transisi yang sah
disimpan sebagai konstanta `ALLOWED_TRANSITIONS` dan diuji unit.

## 2. `StepRecord.step_name` (diperluas)

Nilai baru: `approval`, `executor`, `rereconcile`, `reporter`. `attempt` untuk langkah baru selalu
`1`, kecuali `reporter` yang naik setiap kali dicoba ulang.

## 3. `StagingFingerprint` (`domain/execution.py`)

| Field | Tipe | Validasi |
| --- | --- | --- |
| `scenario_id` | `str` | dari `load_meta` |
| `row_count` | `int` | ≥ 0 |
| `amount_sum` | `Amount` | dari `SUM(amount)` staging |
| `computed_at` | `datetime` (UTC) | |

Dua sidik dianggap sama bila `scenario_id`, `row_count`, dan `amount_sum` sama.

## 4. `ApprovalDecision` (`domain/execution.py`)

| Field | Tipe | Validasi |
| --- | --- | --- |
| `decision` | `Literal["approve", "reject"]` | |
| `source` | `Literal["ui", "cli", "bench_auto"]` | `ui` dari halaman demo, `cli` dari `recon run approve/reject`, `bench_auto` hanya dibuat oleh `bench.runner` (constitution v1.2.0 Prinsip I) |
| `proposal_sha256` | `str` | pola `^[a-f0-9]{64}$`; SHA-256 dari JSON kanonik `FixProposal` |
| `reason` | `str \| None` | maks. 500 karakter, karakter kontrol dibuang; hanya untuk `reject` |
| `decided_at` | `datetime` (UTC) | |

## 5. `ExecutionRecord` (`domain/execution.py`)

| Field | Tipe | Keterangan |
| --- | --- | --- |
| `status` | `Literal["resolved", "unresolved", "execution_failed"]` | Sama dengan status run akhir |
| `applied_actions` | `tuple[AppliedAction, ...]` | Urutan sama dengan `FixProposal.actions` |
| `before_totals` | `Totals` | Dari `RunRecord.diff_result.totals` |
| `after_diff` | `DiffResult \| None` | Hasil rekonsiliasi ulang; `None` bila gagal sebelum tahap itu |
| `failure_reason` | `str \| None` | Wajib bila `execution_failed`; sudah disamarkan |
| `started_at`, `finished_at` | `datetime` | |

`AppliedAction`: `kind` (`FixKind`), `target_table`, `sql_sha256`, `rows_written` (≥ 0, dari job
BigQuery atau jumlah baris backfill), `duration_ms`.

Validasi: `status == "resolved"` ⇔ `after_diff is not None and after_diff.totals.discrepancy_count
== 0`.

## 6. `ReportTicket` (`domain/execution.py`)

| Field | Tipe | Keterangan |
| --- | --- | --- |
| `status` | `Literal["pending", "created", "failed", "skipped"]` | `skipped` bila Reporter dimatikan (benchmark) |
| `issue_number` | `int \| None` | Wajib bila `created` |
| `issue_url` | `HttpUrl \| None` | Wajib bila `created`; host harus `github.com` |
| `attempts` | `int` ≥ 0 | |
| `error_message` | `str \| None` | Disamarkan |
| `updated_at` | `datetime` | |

## 7. `DemoLock` (tabel `recon.demo_lock`, model `domain/demo.py`)

| Kolom | Tipe | Keterangan |
| --- | --- | --- |
| `id` | `smallint` PK, selalu `1` | satu baris |
| `holder` | `text NULL` | UUID sesi worker |
| `operation` | `text NULL` | `inject`, `run`, `execute`, `reset` |
| `run_id` | `text NULL` | bila operasi terkait run |
| `acquired_at`, `expires_at` | `timestamptz NULL` | `expires_at = acquired_at + RECON_DEMO_LOCK_SECONDS` |

Kunci dianggap bebas bila `holder IS NULL OR expires_at < now()`.

## 8. Kuota run (turunan, tanpa tabel)

`DemoQuota(limit, used, retry_after: datetime | None)` dihitung dari `recon.runs` di mana
`origin = 'demo'` dan `created_at > now() - 1 hour`.

## 9. Perintah UI (`domain/demo.py`)

Input dari halaman divalidasi sebelum diproses (FR-005):

| Model | Field | Validasi |
| --- | --- | --- |
| `InjectRequest` | `anomalies: tuple[AnomalyType, ...]` | 1–2 item, unik |
| `DecisionRequest` | `run_id`, `decision`, `reason` | `run_id` sesuai `RUN_ID_PATTERN`; `reason` ≤ 500 |

Rentang tanggal tidak berasal dari input pengunjung. Nilainya diambil dari `generation_meta`
data yang sudah dimuat.

## 10. `BenchResults` (`domain/bench.py`, file `bench/results.json`)

Skema lengkap ada di [contracts/bench-results.schema.json](contracts/bench-results.schema.json).

- `BenchScenarioResult` memperluas `AgentGateScenarioResult` dengan field `detected: bool`
  (anomali: `run_status != "clean"`; data bersih: selalu `False`), `execution_status`,
  `remaining_discrepancies`, `remaining_amount_delta`, `resolved: bool`, dan `recovered_from_error:
  bool` (retries > 0 atau fallback dipakai, dan run tidak `failed`).
- `BenchSummary`: `anomaly_total`, `detected`, `diagnosis_correct`, `resolved`, `clean_total`,
  `false_alarms`, `avg_llm_calls`, `avg_tokens`, `median_duration_seconds`, `error_runs`,
  `recovered_runs`, `failed_or_errored` (daftar `scenario_key`).
- `BenchResults`: `schema_version`, `generated_at`, `git_commit`, `models` (utama/cadangan),
  `seeds`, `targets` (diberi label target), `summary`, `scenarios`.
- Kunci *resume*: `scenario_key = f"{seed}:{expected_cause}"`, unik di dalam `scenarios`.

## 11. `ReplayRun` (`app/replay/*.json`)

Skema: [contracts/replay-run.schema.json](contracts/replay-run.schema.json). Isinya `RunRecord`
lengkap (termasuk `execution` dan `report`) dan `exported_at`. Run yang boleh diekspor hanya run
dengan status `resolved` atau `unresolved`. Ekspor menolak run yang memuat string yang cocok dengan
secret terdaftar.

## Additions from the security review (T077)

- `recon.demo_event(operation, at)`: one row per accepted inject or reset. Together they are
  limited per hour (`RECON_DEMO_LOADS_PER_HOUR`, default 12).
- Demo runs are also capped per 24 hours (`RECON_DEMO_RUNS_PER_DAY`, default 30).
  `DemoQuota.window_hours` says which window is reported.
- A correction holds at most one `staging_ctas`, as the first action. It must keep every
  `transaction_id`, the staging columns, and rows that are outside the run dates both before and
  after. Table options and partitioning clauses are rejected. The Verifier and the Executor both
  check this.
