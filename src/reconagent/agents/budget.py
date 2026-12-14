"""Immutable per-run budget tracker (calls, total tokens, elapsed duration)."""

import time
from collections.abc import Callable

from reconagent.domain.agents import BudgetConfig, BudgetUsage
from reconagent.errors import BudgetExceededError


class RunBudget:
    """Enforces per-run LLM call, token, and elapsed-time limits."""

    def __init__(
        self,
        config: BudgetConfig,
        *,
        usage: BudgetUsage | None = None,
        clock: Callable[[], float] = time.monotonic,
        started_at: float | None = None,
    ) -> None:
        self.config = config
        self._clock = clock
        self._usage = usage or BudgetUsage()
        origin = started_at if started_at is not None else clock()
        self._started = origin - self._usage.elapsed_seconds

    @property
    def usage(self) -> BudgetUsage:
        elapsed = max(0.0, self._clock() - self._started)
        return self._usage.model_copy(update={"elapsed_seconds": round(elapsed, 3)})

    def check_before_call(self) -> None:
        current = self.usage
        if current.llm_calls >= self.config.max_llm_calls:
            raise BudgetExceededError(
                f"LLM call limit reached ({current.llm_calls}/{self.config.max_llm_calls})"
            )
        if current.total_tokens >= self.config.max_total_tokens:
            raise BudgetExceededError(
                f"token limit reached ({current.total_tokens}/{self.config.max_total_tokens})"
            )
        if current.elapsed_seconds >= self.config.max_duration_seconds:
            raise BudgetExceededError(
                f"run duration limit reached ({current.elapsed_seconds:.1f}s/"
                f"{self.config.max_duration_seconds:.1f}s)"
            )

    def remaining_seconds(self) -> float:
        remaining = self.config.max_duration_seconds - self.usage.elapsed_seconds
        return max(1.0, remaining)

    def record_call(
        self,
        *,
        input_tokens: int,
        output_tokens: int,
        retries: int = 0,
        fallback_used: bool = False,
    ) -> BudgetUsage:
        total = self._usage.total_tokens + input_tokens + output_tokens
        self._usage = self._usage.model_copy(
            update={
                "llm_calls": self._usage.llm_calls + 1,
                "input_tokens": self._usage.input_tokens + input_tokens,
                "output_tokens": self._usage.output_tokens + output_tokens,
                "total_tokens": total,
                "retries": self._usage.retries + retries,
                "fallback_used": self._usage.fallback_used or fallback_used,
            }
        )
        return self.usage
