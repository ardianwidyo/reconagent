from cli_support import invoke, patch_backend, payload


def test_generate_load_reset(monkeypatch, backend):
    patch_backend(monkeypatch, backend)
    first = payload(invoke("data", "generate", "--seed", "42", "--days", "2"))
    again = payload(invoke("data", "generate", "--seed", "42", "--days", "2"))
    assert first["checksum"] == again["checksum"]
    assert first["row_count"] > 0
    loaded = payload(invoke("data", "load"))
    assert loaded["row_count"] == first["row_count"]
    assert payload(invoke("data", "reset"))["source_checksum"] == first["checksum"]


def test_overwrite_needs_force(monkeypatch, backend):
    patch_backend(monkeypatch, backend)
    payload(invoke("data", "generate", "--seed", "1", "--days", "1"))
    refused = invoke("data", "generate", "--seed", "2", "--days", "1")
    assert refused.exit_code == 1
    assert "--force" in refused.output


def test_invalid_argument_exits_with_2(monkeypatch, backend):
    patch_backend(monkeypatch, backend)
    assert invoke("data", "generate", "--seed", "1", "--days", "0").exit_code == 2


def test_missing_configuration_exits_with_2(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RECON_PG_WRITER_DSN", raising=False)
    result = invoke("data", "generate", "--seed", "1")
    assert result.exit_code == 2
    assert "RECON_PG_WRITER_DSN" in result.output
