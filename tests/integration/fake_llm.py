"""Deterministic test doubles for LLMClient and Tracer used across unit and integration tests."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from reconagent.adapters.ports import LLMResponse


@dataclass
class RecordedCall:
    model: str
    system_prompt: str
    user_prompt: str
    schema_name: str


class FakeLLMClient:
    """Returns scripted responses or raises scripted exceptions deterministically."""

    def __init__(
        self,
        responses: Sequence[LLMResponse | Exception | Callable[[str, str, str], LLMResponse]],
    ) -> None:
        self._queue: list[Any] = list(responses)
        self.calls: list[RecordedCall] = []

    def generate_json(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[Any],
        timeout_seconds: float,
    ) -> LLMResponse:
        self.calls.append(
            RecordedCall(
                model=model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                schema_name=schema.__name__,
            )
        )
        if not self._queue:
            raise AssertionError(f"FakeLLMClient exhausted on call #{len(self.calls)}")
        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(model, system_prompt, user_prompt)
        return item


@dataclass
class RecordedEvent:
    kind: str
    name: str
    data: dict[str, Any] = field(default_factory=dict)


class RecordingTracer:
    """Captures all trace events in memory for assertions."""

    def __init__(self, *, trace_url_prefix: str = "https://langfuse.test/trace/") -> None:
        self._prefix = trace_url_prefix
        self.events: list[RecordedEvent] = []
        self.run_id: str | None = None
        self.flushed = False

    def start_trace(self, run_id: str, metadata: dict[str, Any]) -> tuple[str, str]:
        self.run_id = run_id
        self.events.append(RecordedEvent("trace_start", run_id, dict(metadata)))
        trace_id = f"trace_{run_id}"
        return trace_id, f"{self._prefix}{trace_id}"

    def resume_trace(self, trace_id: str, trace_url: str | None) -> None:
        self.events.append(RecordedEvent("trace_resume", trace_id, {"url": trace_url}))

    def log_span(self, name: str, metadata: dict[str, Any]) -> None:
        self.events.append(RecordedEvent("span", name, dict(metadata)))

    def log_generation(self, name: str, metadata: dict[str, Any]) -> None:
        self.events.append(RecordedEvent("generation", name, dict(metadata)))

    def finish_trace(self, status: str, metadata: dict[str, Any]) -> None:
        self.events.append(RecordedEvent("trace_end", status, dict(metadata)))
        self.flushed = True
