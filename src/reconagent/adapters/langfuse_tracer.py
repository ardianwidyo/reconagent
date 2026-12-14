"""Langfuse Cloud tracer with non-fatal transport handling and NoopTracer fallback."""

import logging
from typing import Any

from reconagent.adapters.ports import Tracer

_LOG = logging.getLogger("reconagent.tracing")
PUBLIC_ORIGINS = ("demo", "bench")


class NoopTracer:
    """Offline/unconfigured tracer that records nothing and never fails."""

    def start_trace(self, run_id: str, metadata: dict[str, Any]) -> tuple[str, str | None]:
        return f"local_{run_id}", None

    def resume_trace(self, trace_id: str, trace_url: str | None) -> None:
        return None

    def log_span(self, name: str, metadata: dict[str, Any]) -> None:
        return None

    def log_generation(self, name: str, metadata: dict[str, Any]) -> None:
        return None

    def finish_trace(self, status: str, metadata: dict[str, Any]) -> None:
        return None


class LangfuseTracer:
    """Wraps the Langfuse SDK; transport failures log a warning and never break a run."""

    def __init__(
        self,
        *,
        public_key: str,
        secret_key: str,
        host: str,
        project_id: str | None = None,
        client: Any | None = None,
    ) -> None:
        self._host = host.rstrip("/")
        self._project_id = project_id
        self._client = client or _build_client(public_key, secret_key, self._host)
        self._trace_id: str | None = None

    def start_trace(self, run_id: str, metadata: dict[str, Any]) -> tuple[str, str | None]:
        # Langfuse needs a 32 hex id; seeding with run_id keeps it reproducible.
        trace_id = self._safe(
            "trace_id", lambda: self._client.create_trace_id(seed=run_id)
        ) or run_id
        self._trace_id = trace_id
        public = metadata.get("origin") in PUBLIC_ORIGINS
        self._safe(
            "start_trace",
            lambda: self._emit(f"run:{run_id}", metadata, public=public),
        )
        return trace_id, self._url(trace_id)

    def resume_trace(self, trace_id: str, trace_url: str | None) -> None:
        """Attach later spans to an earlier trace without opening a second `run:` span."""
        self._trace_id = trace_id

    def log_span(self, name: str, metadata: dict[str, Any]) -> None:
        self._safe(f"span:{name}", lambda: self._emit(name, metadata))

    def log_generation(self, name: str, metadata: dict[str, Any]) -> None:
        self._safe(
            f"generation:{name}", lambda: self._emit(name, metadata, as_type="generation")
        )

    def finish_trace(self, status: str, metadata: dict[str, Any]) -> None:
        self._safe(
            "finish_trace",
            lambda: self._emit("run_finished", {"status": status, **metadata}),
        )
        self._safe("flush", lambda: self._client.flush())

    def _url(self, trace_id: str) -> str:
        if self._project_id:
            return f"{self._host}/project/{self._project_id}/traces/{trace_id}"
        return f"{self._host}/trace/{trace_id}"

    def _emit(
        self,
        name: str,
        metadata: dict[str, Any],
        *,
        as_type: str = "span",
        public: bool = False,
    ) -> None:
        context = {"trace_id": self._trace_id} if self._trace_id else None
        extra = {"model": metadata.get("model")} if as_type == "generation" else {}
        observation = self._client.start_observation(
            trace_context=context, name=name, as_type=as_type, metadata=metadata, **extra
        )
        if public:
            observation.set_trace_as_public()
        observation.end()

    def _safe(self, op: str, fn: Any) -> Any:
        if self._client is None:
            return None
        try:
            return fn()
        except Exception as error:
            _LOG.warning("tracing %s skipped: %s", op, type(error).__name__)
            return None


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
    project_id: str | None = None,
) -> Tracer:
    if public_key and secret_key:
        return LangfuseTracer(
            public_key=public_key, secret_key=secret_key, host=host, project_id=project_id
        )
    return NoopTracer()
