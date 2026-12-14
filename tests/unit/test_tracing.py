"""Unit tests for LangfuseTracer, NoopTracer, secret redaction, and config validation (T041)."""

import hashlib

import pytest
from langfuse import Langfuse
from langfuse._client.span import LangfuseSpan

from reconagent.adapters.langfuse_tracer import LangfuseTracer, NoopTracer, build_tracer
from reconagent.config import Settings
from reconagent.errors import ConfigError
from reconagent.log import redact


class _BrokenLangfuseClient:
    def create_trace_id(self, **_kwargs):
        raise ConnectionError("langfuse cloud unreachable")

    def start_observation(self, **_kwargs):
        raise ConnectionError("langfuse cloud unreachable")

    def flush(self):
        raise ConnectionError("langfuse cloud unreachable")


class _StubObservation:
    def __init__(self, client: "_StubLangfuseClient", kwargs: dict) -> None:
        self._client = client
        self._kwargs = kwargs
        self._public = False

    def set_trace_as_public(self) -> None:
        self._public = True

    def end(self) -> None:
        self._client.events.append({**self._kwargs, "public": self._public})


class _StubLangfuseClient:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self.flushed = False

    def create_trace_id(self, *, seed: str) -> str:
        return hashlib.sha256(seed.encode()).hexdigest()[:32]

    def start_observation(self, **kwargs):
        return _StubObservation(self, kwargs)

    def flush(self) -> None:
        self.flushed = True


def _tracer(client, **kwargs) -> LangfuseTracer:
    return LangfuseTracer(
        public_key="pk-test", secret_key="sk-secret-value",
        host="https://cloud.langfuse.com/", client=client, **kwargs,
    )


def test_sdk_provides_the_methods_the_tracer_calls():
    for name in ("create_trace_id", "start_observation", "flush"):
        assert callable(getattr(Langfuse, name)), name
    assert callable(LangfuseSpan.set_trace_as_public)


def test_langfuse_tracer_records_spans_and_generations_in_one_trace():
    stub = _StubLangfuseClient()
    tracer = _tracer(stub)
    trace_id, url = tracer.start_trace("run_1234567890ab", {"origin": "cli"})
    assert len(trace_id) == 32
    assert url == f"https://cloud.langfuse.com/trace/{trace_id}"
    tracer.log_span("step.root_cause", {"status": "completed"})
    tracer.log_generation("root_cause.attempt_1", {"model": "gemini-3.5-flash"})
    tracer.finish_trace("awaiting_approval", {"llm_calls": 2})
    assert stub.flushed is True
    assert len(stub.events) == 4
    assert {e["trace_context"]["trace_id"] for e in stub.events} == {trace_id}
    assert [e["as_type"] for e in stub.events] == ["span", "span", "generation", "span"]
    assert not any(e["public"] for e in stub.events)


@pytest.mark.parametrize("origin", ["demo", "bench"])
def test_demo_and_bench_traces_are_public(origin):
    stub = _StubLangfuseClient()
    _tracer(stub).start_trace("run_1234567890ab", {"origin": origin})
    assert stub.events[0]["public"] is True


def test_project_id_builds_the_shareable_url():
    tracer = _tracer(_StubLangfuseClient(), project_id="proj-1")
    trace_id, url = tracer.start_trace("run_1234567890ab", {})
    assert url == f"https://cloud.langfuse.com/project/proj-1/traces/{trace_id}"


def test_langfuse_outage_is_non_fatal():
    tracer = _tracer(_BrokenLangfuseClient())
    trace_id, url = tracer.start_trace("run_1234567890ab", {})
    assert trace_id == "run_1234567890ab"
    assert url == "https://cloud.langfuse.com/trace/run_1234567890ab"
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


def test_resume_trace_attaches_without_a_new_run_span():
    stub = _StubLangfuseClient()
    tracer = _tracer(stub)
    tracer.resume_trace("a" * 32, None)
    assert stub.events == []
    tracer.log_span("step.executor", {})
    assert [e["name"] for e in stub.events] == ["step.executor"]
    assert stub.events[0]["trace_context"] == {"trace_id": "a" * 32}
    NoopTracer().resume_trace("x", None)
