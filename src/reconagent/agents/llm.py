"""Resilient structured LLM runner: budget guard, exponential backoff, fallback, 2x schema retry."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from reconagent.adapters.gemini import is_transient_llm_error
from reconagent.adapters.ports import LLMClient, LLMResponse, Tracer
from reconagent.agents.budget import RunBudget
from reconagent.errors import AgentOutputError, BudgetExceededError, LLMError

T = TypeVar("T", bound=BaseModel)

MAX_SCHEMA_RETRIES = 2
MAX_TRANSIENT_ATTEMPTS = 3
BASE_BACKOFF_SECONDS = 1.0


@dataclass(frozen=True)
class LLMCallOutcome[T: BaseModel]:
    parsed: T
    model_used: str
    fallback_used: bool
    llm_calls: int
    total_tokens: int
    retries: int


class ResilientLLMRunner:
    """Executes structured LLM calls with budget, retry/backoff, fallback, and schema validation."""

    def __init__(
        self,
        *,
        client: LLMClient,
        primary_model: str,
        fallback_model: str,
        budget: RunBudget,
        tracer: Tracer,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._primary = primary_model
        self._fallback = fallback_model
        self._budget = budget
        self._tracer = tracer
        self._sleep = sleep

    def invoke_structured(
        self,
        *,
        step_name: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
    ) -> LLMCallOutcome[T]:
        prompt = user_prompt
        calls = 0
        tokens = 0
        total_retries = 0
        used_fallback = False
        last_model = self._primary
        last_error = ""

        for attempt in range(MAX_SCHEMA_RETRIES + 1):
            response, model, fb, t_retries = self._call_with_fallback(
                step_name=step_name,
                system_prompt=system_prompt,
                user_prompt=prompt,
                schema=schema,
            )
            calls = attempt + 1
            tokens += response.total_tokens
            total_retries += t_retries
            used_fallback = used_fallback or fb
            last_model = model
            self._budget.record_call(
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                retries=t_retries + (1 if attempt > 0 else 0),
                fallback_used=fb,
            )
            self._tracer.log_generation(
                f"{step_name}.attempt_{attempt + 1}",
                {
                    "model": model,
                    "fallback_used": fb,
                    "input_tokens": response.input_tokens,
                    "output_tokens": response.output_tokens,
                    "transient_retries": t_retries,
                },
            )
            parsed, err = _validate_json(response.text, schema)
            if parsed is not None:
                return LLMCallOutcome(
                    parsed=parsed,
                    model_used=last_model,
                    fallback_used=used_fallback,
                    llm_calls=calls,
                    total_tokens=tokens,
                    retries=total_retries + attempt,
                )
            last_error = err
            prompt = (
                f"{user_prompt}\n\n[PREVIOUS OUTPUT INVALID — FIX SCHEMA ERRORS]:\n{err}\n"
                "Return valid JSON strictly matching the required schema."
            )
        raise AgentOutputError(
            f"{step_name}: output failed schema validation after {MAX_SCHEMA_RETRIES} retries: "
            f"{last_error}"
        )

    def _call_with_fallback(
        self,
        *,
        step_name: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[Any],
    ) -> tuple[LLMResponse, str, bool, int]:
        models = (
            (self._primary, self._fallback)
            if self._fallback != self._primary
            else (self._primary,)
        )
        last_exc: Exception | None = None
        retries = 0
        for idx, model in enumerate(models):
            is_fallback = idx > 0
            try:
                response, attempts_used = self._call_with_backoff(
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    schema=schema,
                )
                return response, model, is_fallback, retries + max(0, attempts_used - 1)
            except BudgetExceededError:
                raise
            except Exception as exc:
                last_exc = exc
                retries += MAX_TRANSIENT_ATTEMPTS if is_transient_llm_error(exc) else 0
                if not is_transient_llm_error(exc) or idx == len(models) - 1:
                    break
                self._tracer.log_span(
                    f"{step_name}.fallback",
                    {
                        "from_model": model,
                        "to_model": models[idx + 1],
                        "reason": type(exc).__name__,
                    },
                )
        raise LLMError(f"{step_name}: all LLM attempts failed ({last_exc})") from last_exc

    def _call_with_backoff(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[Any],
    ) -> tuple[LLMResponse, int]:
        for attempt in range(1, MAX_TRANSIENT_ATTEMPTS + 1):
            self._budget.check_before_call()
            try:
                resp = self._client.generate_json(
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    schema=schema,
                    timeout_seconds=self._budget.remaining_seconds(),
                )
                return resp, attempt
            except Exception as exc:
                if not is_transient_llm_error(exc) or attempt == MAX_TRANSIENT_ATTEMPTS:
                    raise
                self._sleep(BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)))
        raise AssertionError("unreachable")


def _validate_json[T: BaseModel](raw_text: str, schema: type[T]) -> tuple[T | None, str]:
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as error:
        return None, f"Invalid JSON: {error}"
    try:
        return schema.model_validate(data), ""
    except ValidationError as error:
        return None, str(error)
