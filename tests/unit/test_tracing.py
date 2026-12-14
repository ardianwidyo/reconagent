"""Unit tests for LangfuseTracer, NoopTracer, secret redaction, and config validation (T041)."""

import pytest

from reconagent.adapters.langfuse_tracer import LangfuseTracer, NoopTracer, build_tracer
from reconagent.config import Settings
from reconagent.errors import ConfigError
from reconagent.log import redact


class _BrokenLangfuseClient:
    def start_span(self, **_kwargs):
        raise ConnectionError("langfuse cloud unreachable")

    def start_generation(self, **_kwargs):
        raise ConnectionError("langfuse cloud unreachable")

    def flush(self):
        raise ConnectionError("langfuse cloud unreachable")


class _StubSpan:
    def __init__(self, log: list, kind: str, kwargs: dict) -> None:
        self._log = log
        self._kind = kind
        self._kwargs = kwargs

    def end(self) -> None:
        self._log.append((self._kind, self._kwargs))


class _StubLangfuseClient:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []
        self.flushed = False

    def start_span(self, **kwargs):
        return _StubSpan(self.events, "span", kwargs)

    def start_generation(self, **kwargs):
        return _StubSpan(self.events, "generation", kwargs)

    def flush(self) -> None:
        self.flushed = True


def test_langfuse_tracer_records_spans_generations_and_url():
    stub = _StubLangfuseClient()
    tracer = LangfuseTracer(
        public_key="pk-test", secret_key="sk-secret-value",
        host="https://cloud.langfuse.com/", client=stub,
    )
    trace_id, url = tracer.start_trace("run_1234567890ab", {"start_date": "2026-11-01"})
    assert trace_id == "run_1234567890ab"
    assert url == "https://cloud.langfuse.com/trace/run_1234567890ab"
    tracer.log_span("step.root_cause", {"status": "completed"})
    tracer.log_generation(
        "root_cause.attempt_1", {"model": "gemini-2.5-flash", "fallback_used": True}
    )
    tracer.finish_trace("awaiting_approval", {"llm_calls": 2})
    assert stub.flushed is True
    assert len(stub.events) == 4


def test_langfuse_outage_is_non_fatal():
    tracer = LangfuseTracer(
        public_key="pk-test", secret_key="sk-secret",
        host="https://cloud.langfuse.com", client=_BrokenLangfuseClient(),
    )
    trace_id, url = tracer.start_trace("run_1234567890ab", {})
    assert trace_id == "run_1234567890ab"
    assert url is not None
    tracer.log_span("step.root_cause", {})
    tracer.log_generation("root_cause.attempt_1", {})
    tracer.finish_trace("clean", {})


def test_build_tracer_returns_noop_when_unconfigured():
    tracer = build_tracer(None, None, "https://cloud.langfuse.com")
    assert isinstance(tracer, NoopTracer)
    trace_id, url = tracer.start_trace("run_1234567890ab", {})
    assert trace_id == "local_run_1234567890ab"
    assert url is None


def test_settings_require_agents_and_secret_redaction():
    empty = Settings(_env_file=None)
    with pytest.raises(ConfigError, match="RECON_GEMINI_API_KEY"):
        empty.require_agents()

    cfg = Settings(
        _env_file=None,
        gemini_api_key="AIzaSySecretKey12345",
        langfuse_secret_key="sk-lf-secret-99999",
    )
    secrets = cfg.secrets()
    assert "AIzaSySecretKey12345" in secrets
    assert "sk-lf-secret-99999" in secrets
    sanitized = redact("failed with AIzaSySecretKey12345 and sk-lf-secret-99999", secrets)
    assert "AIzaSySecretKey12345" not in sanitized
    assert "sk-lf-secret-99999" not in sanitized
