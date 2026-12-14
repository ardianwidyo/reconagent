"""Recorded runs (contracts/ui.md row 10). Reads files only."""

from pathlib import Path

import streamlit as st

from reconagent.demo.replay import ReplayRun, load_replays

from .execution import render_execution
from .results import render_results
from .timeline import render_timeline

SELECTED = "replay_run_id"


def _choose(run_id: str | None) -> None:
    st.session_state[SELECTED] = run_id


def _label(replay: ReplayRun) -> str:
    return f"{replay.run.run_id} · {replay.run.created_at:%Y-%m-%d} · {replay.run.status}"


def render_replay(directory: Path) -> bool:
    """Show the chosen recording; return False when none is selected."""
    run_id = st.session_state.get(SELECTED)
    chosen = next((r for r in load_replays(directory) if r.run.run_id == run_id), None)
    if chosen is None:
        return False
    st.info(
        f"Rekaman run {chosen.run.run_id} dari {chosen.run.created_at:%Y-%m-%d}. "
        "Tidak ada layanan yang dipanggil."
    )
    st.button("Tutup rekaman", key="close_replay", on_click=_choose, args=(None,))
    render_timeline(chosen.run)
    render_results(chosen.run)
    render_execution(chosen.run)
    return True


def render_replay_picker(directory: Path) -> None:
    replays = {r.run.run_id: r for r in load_replays(directory)}
    st.subheader("Putar ulang")
    run_id = None
    if replays:
        run_id = st.selectbox(
            "Run tersimpan", list(replays), format_func=lambda i: _label(replays[i]),
            key="replay_choice",
        )
    else:
        st.caption("Belum ada rekaman.")
    st.button(
        "Putar ulang run tersimpan", key="replay", disabled=not replays,
        on_click=_choose, args=(run_id,),
    )
