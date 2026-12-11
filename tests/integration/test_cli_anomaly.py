from cli_support import invoke, patch_backend, payload


def test_list_inject_and_show(monkeypatch, backend):
    patch_backend(monkeypatch, backend)
    payload(invoke("data", "generate", "--seed", "42", "--days", "2"))
    assert len(payload(invoke("anomaly", "list"))["anomalies"]) == 6
    injected = payload(invoke("anomaly", "inject", "failed_batch", "rounding"))
    assert injected["anomalies"] == ["failed_batch", "rounding"]
    assert "expected_amount_delta" not in injected
    shown = payload(invoke("scenario", "show"))
    assert shown["scenario_id"] == injected["scenario_id"]
    assert len(shown["labels"]) == 2
    assert payload(invoke("scenario", "show", injected["scenario_id"])) == shown


def test_bad_arguments(monkeypatch, backend):
    patch_backend(monkeypatch, backend)
    assert invoke("anomaly", "inject", "solar_flare").exit_code == 2
    assert invoke("anomaly", "inject", "rounding", "rounding").exit_code == 2
    assert invoke("scenario", "show", "scn_ffffffff").exit_code == 1
