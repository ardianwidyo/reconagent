# Quickstart: Validasi Fase 2 (Agen dan Guardrail)

Panduan singkat untuk memverifikasi seluruh alur Fase 2 secara lokal (baik offline deterministik
maupun live dengan Gemini API, Neon, BigQuery sandbox, dan Langfuse).

## Prasyarat

1. Lingkungan Fase 1 aktif (`uv sync`).
2. Untuk pengujian **offline** (CI / tanpa kredensial): tidak butuh jaringan atau API key.
3. Untuk pengujian **live** lokal, lengkapi `.env` dengan variabel tambahan Fase 2:
   - `RECON_GEMINI_API_KEY`: API key Gemini dari Google AI Studio (free tier)
   - `RECON_GEMINI_MODEL` (opsional, default `gemini-2.5-flash`)
   - `RECON_GEMINI_FALLBACK_MODEL` (opsional, default `gemini-2.5-flash-lite`)
   - `RECON_LANGFUSE_PUBLIC_KEY`, `RECON_LANGFUSE_SECRET_KEY`, `RECON_LANGFUSE_HOST` (opsional;
     jika kosong, tracing berjalan dalam mode no-op tanpa menggagalkan run)
   - `RECON_MAX_LLM_CALLS` (default `15`), `RECON_MAX_TOKENS_PER_RUN` (default `50000`),
     `RECON_MAX_RUN_SECONDS` (default `180`)

## 1. Validasi Offline Deterministik (Unit, Guardrail, Integrasi, Kontrak)

```bash
uv run ruff check src tests
uv run pytest
```

Hasil yang diharapkan:
- Seluruh tes unit, guardrail negatif (query tulis, target non-staging, batas pindaian), tes
  ketahanan error (invalid schema retry, 429/timeout fallback, budget exceeded, batas 2x loop
  Verifier, resume run terputus), tes kontrak `run-result.schema.json`, dan tes arsitektur
  anti-intip lulus dengan cakupan ≥ 80%.

## 2. Inisialisasi Skema State Store (Live Neon)

```bash
uv run recon db init
```

Membuat schema `recon` (`recon.runs`, `recon.steps`, `recon.findings`) secara idempoten tanpa
mengubah hak baca-saja milik `recon_reader`.

## 3. Alur End-to-End Data Bersih (0 Alarm Palsu, 0 Panggilan LLM)

```bash
uv run recon data generate --seed 42
uv run recon data load
uv run recon run start --start 2026-11-01 --end 2026-11-30 --out out/run-clean.json
```

Hasil yang diharapkan:
- Status akhir `clean`, `discrepancy_count = 0`, `llm_calls = 0`, exit code `0`.

## 4. Alur End-to-End Anomali hingga `awaiting_approval`

```bash
uv run recon anomaly inject late_arrival
uv run recon run start --start 2026-11-01 --end 2026-11-30 --out out/run-late.json
```

Hasil yang diharapkan:
- Status akhir `awaiting_approval`, diagnosis `late_arrival`, usulan koreksi lolos dry-run,
  Verifier mengonfirmasi simulasi selisih menjadi nol, `trace_url` tercetak (jika Langfuse aktif),
  dan data sumber serta warehouse **tidak berubah**.

## 5. Pemeriksaan Run Tersimpan dan Resume

```bash
uv run recon run list
uv run recon run show <RUN_ID>
# Untuk run yang terputus/failed:
uv run recon run resume <RUN_ID>
```

## 6. Evaluasi Gerbang Fase 2

```bash
uv run recon gate-agents --seeds 42,43,44,45,46 --out bench/phase2-gate-results.json
```

Hasil yang diharapkan:
- File `bench/phase2-gate-results.json` mencatat seluruh 30 skenario anomali + 5 skenario bersih
  apa adanya (termasuk kegagalan jika ada).
- Lulus gerbang (exit code `0`) bila diagnosis benar ≥ 24/30, verifikasi lolos ≥ 24/30, dan
  alarm palsu = 0/5.
