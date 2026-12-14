"""ReconAgent demo page (contracts/ui.md). Run with `streamlit run app/streamlit_app.py`."""

import logging
import re
import sys
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

ROOT = str(Path(__file__).resolve().parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.components.execution import render_execution  # noqa: E402
from app.components.replay import render_replay, render_replay_picker  # noqa: E402
from app.components.results import render_results  # noqa: E402
from app.components.timeline import render_timeline  # noqa: E402
from reconagent.domain.demo import DecisionRequest, InjectRequest  # noqa: E402
from reconagent.domain.runs import RUN_ID_PATTERN  # noqa: E402
from reconagent.domain.scenario import MAX_ANOMALIES, AnomalyType  # noqa: E402
from reconagent.errors import (  # noqa: E402
    ConfigError,
    DemoBusyError,
    QuotaExceededError,
    ReconError,
    RunStateError,
)

_LOG = logging.getLogger("reconagent.app")
POLL_SECONDS = 2
WIB = timezone(timedelta(hours=7))
REPLAY_DIR = Path(__file__).resolve().parent / "replay"
ACTIVE_STATUSES = ("running", "approved", "executing")
NOT_LOADED = "Data demo belum dimuat atau sudah kedaluwarsa. Tekan Reset demo."


@st.cache_resource
def _real_service():
    from reconagent.cli import context
    from reconagent.demo.service import DemoService
    from reconagent.demo.worker import DemoWorker

    config = context.settings()
    return DemoService(context.demo_dependencies(config), DemoWorker())


def _load_service():
    # Server-side session state; tests use it to supply a fake. Visitors cannot set it.
    factory: Callable = st.session_state.get("demo_service_factory", _real_service)
    return factory()


def _header() -> None:
    st.title("ReconAgent")
    st.markdown(
        "Agen menemukan selisih antara penjualan SPBU dan gudang data, mengusulkan koreksi, "
        "lalu menunggu persetujuan manusia."
    )
    st.caption("Seluruh data sintetis. Bila halaman lambat, server sedang bangun (±30 detik).")


def _clock(moment: datetime) -> str:
    return f"{moment.astimezone(WIB):%H:%M} WIB"


def _status_header(lock, quota) -> None:
    daily = quota.window_hours > 1
    period = "24 jam terakhir" if daily else "jam ini"
    st.caption(f"Kuota: {quota.used}/{quota.limit} run {period}")
    if lock is not None:
        st.info(
            f"Demo sedang dipakai (operasi: {lock.operation}), "
            f"coba lagi setelah {_clock(lock.expires_at)}"
        )
    if quota.exhausted:
        st.warning(
            f"Batas {quota.limit} run per {'hari' if daily else 'jam'} tercapai. Coba lagi sekitar "
            f"{_clock(quota.retry_after)}, atau putar ulang run tersimpan."
        )


def _show_run(run_id: str) -> None:
    st.query_params["run"] = run_id
    st.rerun()


def _guarded(action: Callable[[], None]) -> None:
    try:
        action()
    except (DemoBusyError, QuotaExceededError, RunStateError) as error:
        st.error("Operasi gagal.")
        st.text(str(error))
    except ReconError:
        # Backend errors can name hosts, projects and tables: log them, do not show them.
        _LOG.exception("demo operation failed")
        st.error("Operasi gagal. Coba lagi, atau putar ulang run tersimpan.")


def _inject_section(service, busy: bool) -> None:
    st.subheader("Suntik anomali")
    chosen = st.multiselect(
        "Jenis anomali (maks. 2)", [kind.value for kind in AnomalyType],
        max_selections=MAX_ANOMALIES, key="anomalies",
    )
    if not st.button("Suntik anomali", key="inject", disabled=busy):
        return
    try:
        request = InjectRequest(anomalies=tuple(chosen))
    except ValidationError:
        st.warning("Pilih satu atau dua jenis anomali.")
        return

    def _inject() -> None:
        with st.spinner("Memuat skenario..."):
            service.inject(request)
        st.success("Anomali sudah dimuat. Jalankan rekonsiliasi.")

    _guarded(_inject)


def _run_section(service, blocked: bool) -> None:
    st.subheader("Rekonsiliasi")
    if st.button("Jalankan rekonsiliasi", key="run", disabled=blocked, type="primary"):
        _guarded(lambda: _show_run(service.start()))


def _selected_run_id(service, lock) -> str | None:
    requested = st.query_params.get("run", "")
    if re.fullmatch(RUN_ID_PATTERN, requested):
        return requested
    active = lock.run_id if lock is not None else None
    return active or service.latest_run_id()


def _is_live(view) -> bool:
    return view.busy or (view.record is not None and view.record.status in ACTIVE_STATUSES)


@st.fragment(run_every=POLL_SECONDS)
def _live_timeline(service, run_id: str) -> None:
    view = service.view(run_id)
    if view is None or not _is_live(view):
        st.rerun()
    if view.record is None:
        st.info("Menyiapkan run...")
    else:
        render_timeline(view.record)


def _decision_section(service, view, busy: bool) -> None:
    record = view.record
    if record.status != "awaiting_approval":
        return
    st.subheader("Keputusan")
    reason = st.text_input("Alasan (opsional, untuk Tolak)", key="reason", max_chars=500)
    approve_column, reject_column = st.columns(2)
    unprepared = record.staging_fingerprint is None
    approved = approve_column.button(
        "Setujui", key="approve", disabled=busy or unprepared, type="primary"
    )
    rejected = reject_column.button("Tolak", key="reject", disabled=busy)
    if approved or rejected:
        request = DecisionRequest(
            run_id=record.run_id,
            decision="approve" if approved else "reject",
            reason=reason if rejected else None,
        )
        _guarded(lambda: _decide(service, request))


def _decide(service, request: DecisionRequest) -> None:
    service.decide(request, source="ui")
    st.rerun()


def _truth_section(view) -> None:
    if view.truth is None:
        return
    st.subheader("Label kebenaran")
    actual = [label.anomaly_type.value for label in view.truth.labels] or ["clean"]
    st.text(f"Skenario: {view.truth.label}")
    st.text(f"Anomali sebenarnya: {', '.join(actual)}")
    if view.record.finding is not None:
        matched = view.record.finding.primary_cause in actual
        st.text(f"Diagnosis agen {'cocok' if matched else 'tidak cocok'}.")


def _maintenance_section(service, busy: bool) -> None:
    st.subheader("Pemeliharaan")
    if not st.button("Reset demo", key="reset", disabled=busy):
        return

    def _reset() -> None:
        with st.spinner("Memuat ulang data bersih..."):
            service.reset()
        st.success("Data demo sudah dimuat ulang tanpa anomali.")

    _guarded(_reset)


def _run_view(service, run_id: str, busy: bool) -> None:
    view = service.view(run_id)
    if view is None:
        st.info("Run tidak ditemukan.")
        return
    if _is_live(view):
        _live_timeline(service, run_id)
    elif view.record is not None:
        render_timeline(view.record)
    if view.error:
        st.error("Run berhenti karena error.")
        st.text(view.error)
    if view.record is None or view.record.status == "running":
        return
    render_results(view.record)
    _decision_section(service, view, busy or view.busy)
    render_execution(view.record)
    _truth_section(view)


def _live_page(service) -> None:
    lock, quota = service.active_lock(), service.quota()
    busy = lock is not None
    _status_header(lock, quota)
    ready = service.warehouse_ready()
    if not ready:
        st.warning(NOT_LOADED)
    _inject_section(service, busy)
    _run_section(service, busy or quota.exhausted or not ready)
    run_id = _selected_run_id(service, lock)
    if run_id:
        _run_view(service, run_id, busy)
    _maintenance_section(service, busy)


def main() -> None:
    st.set_page_config(page_title="ReconAgent", layout="wide")
    _header()
    replay_dir = Path(st.session_state.get("replay_dir", REPLAY_DIR))
    # Replays come from files alone, so they work even when every service is down.
    if render_replay(replay_dir):
        return
    try:
        service = _load_service()
        _live_page(service)
    except ConfigError as error:
        names = ", ".join(re.findall(r"RECON_[A-Z0-9_]+", str(error)))
        st.error(f"Konfigurasi belum lengkap: {names}.")
    except ReconError:
        _LOG.exception("demo page failed")
        st.error("Layanan demo tidak bisa dihubungi. Putar ulang run tersimpan.")
    render_replay_picker(replay_dir)


main()
