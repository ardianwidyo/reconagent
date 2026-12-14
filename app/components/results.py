"""Run outcome (contracts/ui.md row 5). Render only.

Every number comes from `DiffResult` or `FixProposal`. Model-written text is shown with
`st.text`, so it is never interpreted as Markdown and is never used as a figure.
"""

import streamlit as st

from reconagent.domain.runs import RunRecord

STATUS_MESSAGES = {
    "clean": "Tidak ada selisih. Data sumber dan warehouse cocok.",
    "needs_manual_investigation": (
        "Agen belum menemukan bukti yang cukup setelah 2 kali percobaan. "
        "Perlu investigasi manual."
    ),
    "budget_exceeded": "Run dihentikan karena batas anggaran (panggilan/token/waktu).",
}
NO_TRACE = "Jejak eksekusi belum tersedia."
QUOTA_MARKERS = ("quota", "429", "resource_exhausted", "rate limit")


def render_results(record: RunRecord) -> None:
    st.subheader("Hasil")
    _status_message(record)
    _differences(record)
    _diagnosis(record)
    _correction(record)
    if record.trace_url:
        st.link_button("Lihat jejak eksekusi", record.trace_url)
    else:
        st.caption(NO_TRACE)


def _status_message(record: RunRecord) -> None:
    if record.status == "clean":
        st.success(STATUS_MESSAGES["clean"])
    elif record.status == "needs_manual_investigation":
        st.warning(STATUS_MESSAGES["needs_manual_investigation"])
        if record.verdict is not None:
            st.text("\n".join(record.verdict.reasons))
    elif record.status == "budget_exceeded":
        usage = record.budget_usage
        st.warning(STATUS_MESSAGES["budget_exceeded"])
        st.caption(
            f"Pemakaian: {usage.llm_calls} panggilan, {usage.total_tokens} token, "
            f"{usage.elapsed_seconds:.0f} detik."
        )
    elif record.status == "failed":
        reason = record.error_message or "tidak diketahui"
        st.error("Run gagal.")
        st.text(f"Run gagal: {reason}.")
        if any(marker in reason.lower() for marker in QUOTA_MARKERS):
            st.info("Kuota model habis. Putar ulang run tersimpan untuk melihat alurnya.")


def _differences(record: RunRecord) -> None:
    diff = record.diff_result
    if diff is None:
        return
    st.markdown(f"**Selisih: {diff.totals.discrepancy_count} sel**")
    rows = [
        {
            "tanggal": cell.business_date.isoformat(),
            "outlet": cell.outlet_code,
            "produk": cell.product_code,
            "delta_txn": cell.delta.txn_count,
            "delta_liters": format(cell.delta.liters, "f"),
            "delta_amount": format(cell.delta.amount, "f"),
        }
        for cell in diff.discrepancies
    ]
    if rows:
        st.dataframe(rows, hide_index=True)


def _diagnosis(record: RunRecord) -> None:
    finding = record.finding
    if finding is None:
        return
    confidence = max(h.confidence for h in finding.hypotheses)
    st.markdown(f"**Penyebab:** `{finding.primary_cause}` · keyakinan {confidence:.0%}")
    st.caption("Penjelasan agen")
    for hypothesis in finding.hypotheses:
        st.text(f"[{hypothesis.category} {hypothesis.confidence:.0%}] {hypothesis.summary}")
    st.caption("Query bukti")
    for hypothesis in finding.hypotheses:
        for query in hypothesis.evidence_queries:
            st.code(query.sql, language="sql")


def _correction(record: RunRecord) -> None:
    proposal = record.fix_proposal
    if proposal is None:
        return
    st.markdown("**Usulan koreksi**")
    for action in proposal.actions:
        st.text(action.description)
        st.code(action.sql, language="sql")
    dry_run = "lulus" if proposal.dry_run_passed else "gagal"
    st.caption(
        f"Dry-run: {dry_run} · perkiraan baris terdampak: {proposal.total_estimated_rows}"
    )
