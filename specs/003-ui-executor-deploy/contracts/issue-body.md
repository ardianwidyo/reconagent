# Contract: Isi GitHub Issue dari Reporter

Dirender deterministik oleh `reporter.render_issue(run: RunRecord) -> IssueDraft`. Tes snapshot
memastikan semua bagian ada, angka sama dengan `DiffResult`/`ExecutionRecord`, dan tidak ada
secret.

**Judul**: `[ReconAgent] {primary_cause} · {status} · {run_id}` (maks. 120 karakter)

**Label**: `reconagent-demo`

**Isi** (Markdown):

```markdown
<!-- reconagent-run:{run_id} -->
## Ringkasan
- Run: `{run_id}` · rentang {start}..{end} · asal: {origin}
- Status akhir: **{status}**
- Penyebab utama: **{primary_cause}** (keyakinan {confidence:.0%})
- Jejak eksekusi: {trace_url | "belum tersedia"}

## Selisih (dihitung kode)
| | Sebelum koreksi | Sesudah koreksi |
|---|---|---|
| Sel selisih | {before.discrepancy_count} | {after.discrepancy_count} |
| Selisih jumlah (Rp) | {before.delta.amount} | {after.delta.amount} |
| Selisih liter | {before.delta.liters} | {after.delta.liters} |

## Bukti
Untuk tiap hipotesis: kategori, keyakinan, lalu blok ```sql``` per query bukti.

## Koreksi yang dijalankan
Untuk tiap aksi: jenis, tabel target, baris ditulis, blok ```sql```.

## Penjelasan agen
> {hypothesis.summary}  (teks model, tidak dipakai sebagai sumber angka)

---
Data sintetis (Nusa Fuel). Dibuat otomatis oleh ReconAgent.
```

Aturan:

- Teks dari model di-*escape* untuk Markdown dan HTML (`<`, `>`, `@`) agar tidak bisa menyebut
  pengguna GitHub atau menyisipkan HTML.
- Seluruh isi melewati `log.redact(secrets)` sebelum dikirim.
- Panjang maksimum isi: 60.000 karakter. Bagian SQL dipotong dengan catatan bila melebihi batas.
