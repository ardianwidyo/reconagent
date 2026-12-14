"""Page behaviour from contracts/ui.md, driven by a fake DemoService (T022)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from executor_support import approved_run, executor_deps
from phase3_support import awaiting_run
from streamlit.testing.v1 import AppTest

from reconagent.demo.replay import build_replay
from reconagent.demo.service import RunView
from reconagent.domain.demo import DemoLock, DemoQuota
from reconagent.domain.execution import ReportTicket
from reconagent.errors import ConfigError
from reconagent.executor.approval import attach_fingerprint
from reconagent.executor.service import execute_run

APP = str(Path(__file__).resolve().parents[2] / "app" / "streamlit_app.py")
NOT_LOADED = "Data demo belum dimuat atau sudah kedaluwarsa. Tekan Reset demo."


@pytest.fixture(scope="module")
def awaiting():
    scenario, record = awaiting_run("duplicate")
    return attach_fingerprint(scenario.store, record, scenario.db), scenario.truth


class FakeService:
    def __init__(self, record=None, *, truth=None, ready=True, busy=False, used=0):
        self.record, self.truth, self.ready, self.is_busy = record, truth, ready, busy
        self.used = used
        self.calls: list[tuple] = []

    def active_lock(self):
        if not self.is_busy:
            return None
        now = datetime(2026, 12, 14, 3, 0, tzinfo=UTC)
        return DemoLock(
            holder="h", operation="inject", run_id=None, acquired_at=now,
            expires_at=now + timedelta(minutes=5),
        )

    def quota(self):
        oldest = datetime(2026, 12, 14, 3, 0, tzinfo=UTC) if self.used else None
        return DemoQuota.from_window(limit=6, used=self.used, oldest=oldest)

    def reset(self):
        self.calls.append(("reset",))

    def warehouse_ready(self):
        return self.ready

    def latest_run_id(self):
        return self.record.run_id if self.record else None

    def view(self, run_id):
        if self.record is None or run_id != self.record.run_id:
            return None
        return RunView(
            run_id=run_id, record=self.record, truth=self.truth, busy=self.is_busy, error=None
        )

    def inject(self, request):
        self.calls.append(("inject", request.anomalies))

    def start(self):
        self.calls.append(("start",))
        return self.record.run_id if self.record else "run_0123456789ab"

    def decide(self, request, *, source):
        self.calls.append(("decide", request.decision, request.reason, source))


def _page(service=None, *, factory=None, run_id=None) -> AppTest:
    page = AppTest.from_file(APP, default_timeout=30)
    if factory is None:
        page.session_state["demo_service_factory"] = lambda: service
    else:
        page.session_state["demo_service_factory"] = factory
    if run_id:
        page.query_params["run"] = run_id
    return page.run()


def _text(page: AppTest) -> str:
    groups = (
        page.title, page.header, page.subheader, page.markdown, page.caption, page.text,
        page.info, page.warning, page.error, page.success, page.code,
    )
    return "\n".join(str(element.value) for group in groups for element in group)


def _variant(record, **changes):
    return record.model_copy(update=changes)


def test_first_visit_offers_injection_and_run_but_no_decision():
    page = _page(FakeService())
    assert not page.exception
    assert "sintetis" in _text(page)
    assert page.button(key="inject").disabled is False
    assert page.button(key="run").disabled is False
    assert not [b for b in page.button if b.key in ("approve", "reject")]


def test_injection_and_run_call_the_service():
    service = FakeService()
    page = _page(service)
    page.multiselect(key="anomalies").select("duplicate")
    page.button(key="inject").click().run()
    page.button(key="run").click().run()
    assert service.calls == [("inject", ("duplicate",)), ("start",)]


def test_injecting_nothing_warns_and_calls_nothing():
    service = FakeService()
    page = _page(service)
    page.button(key="inject").click().run()
    assert service.calls == []
    assert page.warning


def test_awaiting_approval_shows_results_and_decision_buttons(awaiting):
    record, _ = awaiting
    service = FakeService(record)
    page = _page(service, run_id=record.run_id)
    text = _text(page)
    assert "Penjelasan agen" in text and record.fix_proposal.actions[0].sql in text
    table = page.dataframe[1].value
    assert len(table) == len(record.diff_result.discrepancies)
    assert str(table.iloc[0]["delta_amount"]) == format(
        record.diff_result.discrepancies[0].delta.amount, "f"
    )
    assert page.button(key="approve").disabled is False
    page.text_input(key="reason").input("tidak yakin")
    page.button(key="reject").click().run()
    assert service.calls == [("decide", "reject", "tidak yakin", "ui")]


def test_approve_passes_no_reason(awaiting):
    record, _ = awaiting
    service = FakeService(record)
    page = _page(service, run_id=record.run_id)
    page.button(key="approve").click().run()
    assert service.calls == [("decide", "approve", None, "ui")]


def test_busy_demo_disables_every_action(awaiting):
    record, _ = awaiting
    page = _page(FakeService(record, busy=True), run_id=record.run_id)
    for key in ("inject", "run", "approve", "reject"):
        assert page.button(key=key).disabled is True, key


def test_label_is_shown_only_when_the_service_provides_it(awaiting):
    record, truth = awaiting
    assert truth.label not in _text(_page(FakeService(record), run_id=record.run_id))
    rejected = _variant(record, status="rejected")
    page = _page(FakeService(rejected, truth=truth), run_id=record.run_id)
    assert truth.label in _text(page)


@pytest.mark.parametrize(
    ("status", "message"),
    [
        ("clean", "Tidak ada selisih. Data sumber dan warehouse cocok."),
        ("needs_manual_investigation", "Perlu investigasi manual."),
        ("budget_exceeded", "Run dihentikan karena batas anggaran (panggilan/token/waktu)."),
        ("failed", "Run gagal: model quota exhausted."),
    ],
)
def test_final_statuses_have_their_message(awaiting, status, message):
    record, _ = awaiting
    final = _variant(record, status=status, error_message="model quota exhausted")
    page = _page(FakeService(final), run_id=final.run_id)
    assert message in _text(page)
    assert not [b for b in page.button if b.key in ("approve", "reject")]


def test_missing_trace_and_empty_warehouse_are_explained(awaiting):
    record, _ = awaiting
    untraced = _variant(record, trace_url=None)
    page = _page(FakeService(untraced, ready=False), run_id=record.run_id)
    text = _text(page)
    assert "Jejak eksekusi belum tersedia." in text
    assert NOT_LOADED in text
    assert page.button(key="run").disabled is True
    assert page.button(key="inject").disabled is False


def test_run_parameter_restores_the_view_and_bad_values_are_ignored(awaiting):
    record, _ = awaiting
    assert record.run_id in _text(_page(FakeService(record), run_id=record.run_id))
    assert record.run_id in _text(_page(FakeService(record), run_id="<script>"))


def test_missing_configuration_lists_only_variable_names():
    def _broken():
        raise ConfigError("Missing configuration: RECON_BQ_PROJECT, RECON_GEMINI_API_KEY (x)")

    page = _page(factory=_broken)
    assert not page.exception
    assert "Konfigurasi belum lengkap: RECON_BQ_PROJECT, RECON_GEMINI_API_KEY." in _text(page)
    assert [b.key for b in page.button] == ["replay"]


@pytest.fixture(scope="module")
def resolved():
    scenario, record = approved_run("duplicate")
    return execute_run(executor_deps(scenario), record.run_id)


def test_execution_shows_before_and_after_from_the_records(resolved):
    page = _page(FakeService(resolved), run_id=resolved.run_id)
    text = _text(page)
    assert "resolved" in text
    before = resolved.execution.before_totals.discrepancy_count
    assert f"Selisih sebelum: {before} sel · sesudah: 0 sel" in text
    assert not [b for b in page.button if b.key in ("approve", "reject")]


@pytest.mark.parametrize(
    ("reason", "message"),
    [
        ("data berubah sejak verifikasi",
         "Data berubah sejak verifikasi. Jalankan rekonsiliasi ulang."),
        ("warehouse side: boom", "Koreksi tidak dijalankan: warehouse side: boom."),
    ],
)
def test_a_refused_execution_says_why(resolved, reason, message):
    execution = resolved.execution.model_copy(update={
        "status": "execution_failed", "failure_reason": reason,
        "after_diff": None, "applied_actions": (),
    })
    failed = _variant(resolved, status="execution_failed", execution=execution)
    assert message in _text(_page(FakeService(failed), run_id=failed.run_id))


def test_busy_message_names_the_operation_and_time(awaiting):
    record, _ = awaiting
    text = _text(_page(FakeService(record, busy=True), run_id=record.run_id))
    assert "Demo sedang dipakai (operasi: inject), coba lagi setelah 10:05 WIB" in text


def test_used_up_quota_blocks_runs_but_not_the_rest():
    page = _page(FakeService(used=6))
    assert "Batas 6 run per jam tercapai. Coba lagi sekitar 11:00 WIB" in _text(page)
    assert page.button(key="run").disabled is True
    assert page.button(key="inject").disabled is False
    assert "6/6 run jam ini" in _text(page)


def test_reset_button_calls_the_service():
    service = FakeService()
    page = _page(service)
    page.button(key="reset").click().run()
    assert service.calls == [("reset",)]
    assert _page(FakeService(busy=True)).button(key="reset").disabled is True


def test_replay_shows_the_recording_without_touching_the_service(tmp_path, resolved):
    replay = build_replay(resolved, ())
    (tmp_path / "one.json").write_text(replay.model_dump_json(), encoding="utf-8")

    def _unavailable():
        raise ConfigError("Missing configuration: RECON_BQ_PROJECT")

    page = AppTest.from_file(APP, default_timeout=30)
    page.session_state["demo_service_factory"] = _unavailable
    page.session_state["replay_dir"] = str(tmp_path)
    page.run()
    page.button(key="replay").click().run()
    text = _text(page)
    assert f"Rekaman run {resolved.run_id}" in text
    assert "Tidak ada layanan yang dipanggil." in text
    assert "Konfigurasi belum lengkap" not in text
    assert [b.key for b in page.button] == ["close_replay"]


def test_without_recordings_the_replay_button_is_disabled(tmp_path):
    page = AppTest.from_file(APP, default_timeout=30)
    page.session_state["demo_service_factory"] = lambda: FakeService()
    page.session_state["replay_dir"] = str(tmp_path)
    page.run()
    assert page.button(key="replay").disabled is True


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"status": "failed", "error_message": "HTTP 500"}, "Tiket gagal dibuat."),
        ({"status": "skipped"}, "Tiket tidak dibuat"),
        ({"status": "created", "issue_number": 7,
          "issue_url": "https://github.com/owner/reconagent/issues/7"}, "Buka tiket GitHub"),
    ],
)
def test_ticket_section_shows_the_outcome(resolved, fields, message):
    ticket = ReportTicket(updated_at=datetime.now(UTC), **fields)
    record = _variant(resolved, report=ticket)
    page = _page(FakeService(record), run_id=record.run_id)
    labels = " ".join(str(b.proto.label) for b in page.get("link_button"))
    assert message in _text(page) + labels
