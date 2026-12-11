from cli_support import invoke, patch_backend, payload

from reconagent.cli import gate as gate_cli
from reconagent.domain.scenario import GenerationConfig


def small(seed):
    return GenerationConfig(seed=seed, days=2, min_txn_per_day=40, max_txn_per_day=60)


def test_gate_command_writes_report(monkeypatch, backend, tmp_path):
    patch_backend(monkeypatch, backend)
    monkeypatch.setattr(gate_cli, "config_for", small)
    out = tmp_path / "gate.json"
    report = payload(invoke("gate", "--seeds", "42", "--out", str(out)))
    assert report["passed"] and out.exists()


def test_gate_command_exits_3_on_failure(monkeypatch, backend, tmp_path):
    from reconagent.diff import diff as diff_module

    patch_backend(monkeypatch, backend)
    monkeypatch.setattr(gate_cli, "config_for", small)
    monkeypatch.setattr(diff_module, "DETECTORS", ())
    result = invoke("gate", "--seeds", "42", "--out", str(tmp_path / "gate.json"))
    assert result.exit_code == 3


def test_gate_rejects_bad_seed_list(monkeypatch, backend):
    patch_backend(monkeypatch, backend)
    assert invoke("gate", "--seeds", "a,b").exit_code == 2
