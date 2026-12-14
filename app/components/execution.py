"""Execution outcome (contracts/ui.md row 7). Render only; numbers come from the record."""

import streamlit as st

from reconagent.domain.runs import RunRecord

STALE_REASON = "data berubah sejak verifikasi"
STALE_MESSAGE = "Data berubah sejak verifikasi. Jalankan rekonsiliasi ulang."


def render_execution(record: RunRecord) -> None:
    execution = record.execution
    if execution is None:
        return
    st.subheader("Eksekusi")
    st.text(f"Status: {execution.status}")
    if execution.status == "execution_failed":
        reason = execution.failure_reason or "tidak diketahui"
        st.error("Eksekusi koreksi gagal.")
        stale = STALE_REASON in reason
        st.text(STALE_MESSAGE if stale else f"Koreksi tidak dijalankan: {reason}.")
    rows = [
        {
            "aksi": action.kind,
            "tabel": action.target_table,
            "baris": action.rows_written,
            "durasi (ms)": action.duration_ms,
        }
        for action in execution.applied_actions
    ]
    if rows:
        st.dataframe(rows, hide_index=True)
    if execution.after_diff is not None:
        _comparison(execution)
    _ticket(record)


def _ticket(record: RunRecord) -> None:
    report = record.report
    if report is None:
        return
    st.subheader("Tiket")
    if report.status == "created":
        st.link_button("Buka tiket GitHub", str(report.issue_url))
    elif report.status == "failed":
        st.warning("Tiket gagal dibuat.")
        st.text(report.error_message or "")
    elif report.status == "pending":
        st.info("Tiket sedang dibuat.")
    else:
        st.caption("Tiket tidak dibuat (Reporter tidak diaktifkan).")


def _comparison(execution) -> None:
    before = execution.before_totals
    after = execution.after_diff.totals
    st.markdown(
        f"Selisih sebelum: {before.discrepancy_count} sel · sesudah: {after.discrepancy_count} sel"
    )
    st.dataframe(
        [
            {"ukuran": "transaksi", "sebelum": str(before.delta.txn_count),
             "sesudah": str(after.delta.txn_count)},
            {"ukuran": "liter", "sebelum": format(before.delta.liters, "f"),
             "sesudah": format(after.delta.liters, "f")},
            {"ukuran": "nilai", "sebelum": format(before.delta.amount, "f"),
             "sesudah": format(after.delta.amount, "f")},
        ],
        hide_index=True,
    )
