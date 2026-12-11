import json

from cli_support import invoke, patch_backend, payload

RANGE = ("--start", "2026-11-01", "--end", "2026-11-02")


def test_profile_then_diff_from_file(monkeypatch, backend, tmp_path):
    patch_backend(monkeypatch, backend)
    payload(invoke("data", "generate", "--seed", "42", "--days", "2"))
    payload(invoke("anomaly", "inject", "failed_batch"))
    saved, out = tmp_path / "profile.json", tmp_path / "out" / "diff.json"
    assert payload(invoke("profile", *RANGE, "--out", str(saved)))["source"]
    live = payload(invoke("diff", *RANGE, "--out", str(out)))
    offline = payload(invoke("diff", "--profile", str(saved)))
    assert live["totals"] == offline["totals"]
    assert json.loads(out.read_text("utf-8"))["hints"] == live["hints"]


def test_diff_needs_a_range_or_a_profile(monkeypatch, backend):
    patch_backend(monkeypatch, backend)
    assert invoke("diff").exit_code == 2
    assert invoke("diff", "--profile", "does-not-exist.json").exit_code == 1


def test_text_output_summarises(monkeypatch, backend):
    patch_backend(monkeypatch, backend)
    payload(invoke("data", "generate", "--seed", "42", "--days", "2"))
    payload(invoke("data", "load"))
    from typer.testing import CliRunner

    from reconagent.cli.main import app

    result = CliRunner().invoke(app, ["diff", *RANGE])
    assert result.exit_code == 0 and "0 discrepancies" in result.output
