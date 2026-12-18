"""Unit tests for ResilientLLMRunner: schema retry, backoff, fallback, exhaustion (T033)."""

import json

import pytest
from fake_llm import FakeLLMClient, RecordingTracer
from pydantic import BaseModel, Field

from reconagent.adapters.gemini import TransientLLMError
from reconagent.adapters.ports import LLMResponse
from reconagent.agents.budget import RunBudget
from reconagent.agents.llm import ResilientLLMRunner
from reconagent.domain.agents import BudgetConfig
from reconagent.errors import AgentOutputError, BudgetExceededError, LLMError


class _Item(BaseModel):
    name: str = Field(min_length=3)
    score: int = Field(ge=1)


def _runner(llm: FakeLLMClient, *, budget: BudgetConfig | None = None, sleeps: list | None = None):
    tracer = RecordingTracer()
    rb = RunBudget(budget or BudgetConfig())
    runner = ResilientLLMRunner(
        client=llm,
        primary_model="gemini-2.5-flash",
        fallback_model="gemini-2.5-flash-lite",
        budget=rb,
        tracer=tracer,
        sleep=(sleeps.append if sleeps is not None else lambda _s: None),
    )
    return runner, rb, tracer


def test_schema_retry_succeeds_after_validation_feedback():
    bad = LLMResponse(
        text='{"name": "x", "score": 0}', model="gemini-2.5-flash", input_tokens=20,
        output_tokens=10,
    )
    good = LLMResponse(
        text='{"name": "valid", "score": 5}', model="gemini-2.5-flash", input_tokens=30,
        output_tokens=15,
    )
    llm = FakeLLMClient([bad, good])
    runner, rb, _ = _runner(llm)
    outcome = runner.invoke_structured(
        step_name="root_cause", system_prompt="sys", user_prompt="usr", schema=_Item
    )
    assert outcome.parsed == _Item(name="valid", score=5)
    assert outcome.llm_calls == 2
    assert "FIX SCHEMA ERRORS" in llm.calls[1].user_prompt
    assert rb.usage.total_tokens == 75


def test_schema_retry_exhaustion_raises_agent_output_error():
    bad = LLMResponse(text="not-json", model="gemini-2.5-flash", input_tokens=10, output_tokens=5)
    llm = FakeLLMClient([bad, bad, bad])
    runner, _, _ = _runner(llm)
    with pytest.raises(AgentOutputError, match="failed schema validation after 2 retries"):
        runner.invoke_structured(
            step_name="root_cause", system_prompt="sys", user_prompt="usr", schema=_Item
        )
    assert len(llm.calls) == 3


def test_transient_429_backoff_and_fallback_to_lighter_model():
    sleeps: list[float] = []
    ok = LLMResponse(
        text=json.dumps({"name": "ok!", "score": 9}),
        model="gemini-2.5-flash-lite",
        input_tokens=40,
        output_tokens=20,
    )
    llm = FakeLLMClient([
        TransientLLMError("429 rate limit"),
        TransientLLMError("429 rate limit"),
        TransientLLMError("429 rate limit"),
        ok,
    ])
    runner, rb, tracer = _runner(llm, sleeps=sleeps)
    outcome = runner.invoke_structured(
        step_name="root_cause", system_prompt="sys", user_prompt="usr", schema=_Item
    )
    assert outcome.model_used == "gemini-2.5-flash-lite"
    assert outcome.fallback_used is True
    assert sleeps == [1.0, 2.0]
    assert rb.usage.fallback_used is True
    assert any(e.name == "root_cause.fallback" for e in tracer.events)


def test_fallback_span_does_not_leak_raw_error_text():
    ok = LLMResponse(
        text=json.dumps({"name": "ok!", "score": 9}),
        model="gemini-2.5-flash-lite",
        input_tokens=40,
        output_tokens=20,
    )
    raw = TransientLLMError("429 from https://internal.host/?key=AIzaSecret123")
    llm = FakeLLMClient([raw, raw, raw, ok])
    runner, _, tracer = _runner(llm)
    runner.invoke_structured(
        step_name="root_cause", system_prompt="sys", user_prompt="usr", schema=_Item
    )
    fallback_events = [e for e in tracer.events if e.name == "root_cause.fallback"]
    assert len(fallback_events) == 1
    reason = str(fallback_events[0].data.get("reason", ""))
    assert reason == "TransientLLMError"
    assert "AIzaSecret123" not in reason
    assert "internal.host" not in reason


def test_primary_and_fallback_both_fail_raises_explicit_llm_error():
    err = TransientLLMError("503 unavailable")
    llm = FakeLLMClient([err, err, err, err, err, err])
    runner, _, _ = _runner(llm)
    with pytest.raises(LLMError, match="all LLM attempts failed"):
        runner.invoke_structured(
            step_name="fix_proposer", system_prompt="sys", user_prompt="usr", schema=_Item
        )


def test_budget_exceeded_stops_before_calling_llm():
    llm = FakeLLMClient([])
    runner, rb, _ = _runner(
        llm, budget=BudgetConfig(max_llm_calls=1, max_total_tokens=1000, max_duration_seconds=60)
    )
    rb.record_call(input_tokens=10, output_tokens=10)
    with pytest.raises(BudgetExceededError):
        runner.invoke_structured(
            step_name="root_cause", system_prompt="sys", user_prompt="usr", schema=_Item
        )
    assert llm.calls == []
