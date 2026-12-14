"""Langfuse Cloud tracer with non-fatal transport handling and NoopTracer fallback."""

import logging
from typing import Any

from reconagent.adapters.ports import Tracer

_LOG = logging.getLogger("reconagent.tracing")


class NoopTracer:
    """Offline/unconfigured tracer that records nothing and never fails."""

    def start_trace(self, run_id: str, metadata: dict[str, Any]) -> tuple[str, str | None]:
        return f"local_{run_id}", None

    def log_span(self, name: str, metadata: dict[str, Any]) -> None:
        return None

    def log_generation(self, name: str, metadata: dict[str, Any]) -> None:
        return None

    def finish_trace(self, status: str, metadata: dict[str, Any]) -> None:
        return None


class LangfuseTracer:
    """Wraps Langfuse SDK; transport failures log a warning and never break a run."""

    def __init__(
        self,
        *,
        public_key: str,
        secret_key: str,
        host: str,
        client: Any | None = None,
    ) -> None:
        self._host = host.rstrip("/")
        self._client = client or _build_client(public_key, secret_key, self._host)
        self._trace_id: str | None = None

    def start_trace(self, run_id: str, metadata: dict[str, Any]) -> tuple[str, str | None]:
        self._trace_id = run_id
        url = f"{self._host}/trace/{run_id}"
        self._safe("start_trace", lambda: self._emit_span(f"run:{run_id}", metadata))
        return run_id, url

    def log_span(self, name: str, metadata: dict[str, Any]) -> None:
        self._safe(f"span:{name}", lambda: self._emit_span(name, metadata))

    def log_generation(self, name: str, metadata: dict[str, Any]) -> None:
        self._safe(f"generation:{name}", lambda: self._emit_generation(name, metadata))

    def finish_trace(self, status: str, metadata: dict[str, Any]) -> None:
        payload = {"status": status, **metadata}
        self._safe("finish_trace", lambda: self._finish(payload))

    def _emit_span(self, name: str, metadata: dict[str, Any]) -> None:
        if hasattr(self._client, "start_span"):
            span = self._client.start_span(name=name, metadata=metadata)
            span.end()
        elif hasattr(self._client, "span"):
            self._client.span(name=name, metadata=metadata)

    def _emit_generation(self, name: str, metadata: dict[str, Any]) -> None:
        if hasattr(self._client, "start_generation"):
            gen = self._client.start_generation(
                name=name,
                model=metadata.get("model"),
                metadata=metadata,
            )
            gen.end()
        elif hasattr(self._client, "generation"):
            self._client.generation(name=name, metadata=metadata)

    def _finish(self, payload: dict[str, Any]) -> None:
        self._emit_span("run_finished", payload)
        if hasattr(self._client, "flush"):
            self._client.flush()

    def _safe(self, op: str, fn: Any) -> None:
        if self._client is None:
            return
        try:
            fn()
        except Exception as error:
            _LOG.warning("tracing %s skipped: %s", op, type(error).__name__)


def _build_client(public_key: str, secret_key: str, host: str) -> Any | None:
    try:
        from langfuse import Langfuse

        return Langfuse(public_key=public_key, secret_key=secret_key, host=host)
    except Exception as error:
        _LOG.warning("langfuse init skipped: %s", type(error).__name__)
        return None


def build_tracer(
    public_key: str | None,
    secret_key: str | None,
    host: str,
) -> Tracer:
    if public_key and secret_key:
        return LangfuseTracer(public_key=public_key, secret_key=secret_key, host=host)
    return NoopTracer()
