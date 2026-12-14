"""Run timeline: one row per step (contracts/ui.md row 4). Render only."""

import streamlit as st

from reconagent.domain.runs import RunRecord


def render_timeline(record: RunRecord) -> None:
    st.subheader("Linimasa")
    st.caption(f"Run {record.run_id} · status: {record.status}")
    rows = [
        {
            "langkah": step.step_name,
            "percobaan": step.attempt,
            "status": step.status,
            "durasi (ms)": step.duration_ms,
            "model": step.model_used or "-",
            "fallback": "ya" if step.fallback_used else "tidak",
        }
        for step in record.steps
    ]
    if rows:
        st.dataframe(rows, hide_index=True)
    else:
        st.caption("Belum ada langkah.")
