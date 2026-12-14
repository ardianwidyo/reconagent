"""Unit tests for RunBudget call, token, and duration limits (T032)."""

import pytest

from reconagent.agents.budget import RunBudget
from reconagent.domain.agents import BudgetConfig
from reconagent.errors import BudgetExceededError


def test_budget_enforces_max_llm_calls():
    budget = RunBudget(
        BudgetConfig(max_llm_calls=2, max_total_tokens=10_000, max_duration_seconds=60)
    )
    budget.check_before_call()
    budget.record_call(input_tokens=10, output_tokens=10)
    budget.check_before_call()
    budget.record_call(input_tokens=10, output_tokens=10)
    with pytest.raises(BudgetExceededError, match="LLM call limit"):
        budget.check_before_call()


def test_budget_enforces_max_total_tokens():
    budget = RunBudget(
        BudgetConfig(max_llm_calls=10, max_total_tokens=100, max_duration_seconds=60)
    )
    budget.record_call(input_tokens=60, output_tokens=50)
    with pytest.raises(BudgetExceededError, match="token limit"):
        budget.check_before_call()


def test_budget_enforces_max_duration_seconds():
    now = [0.0]
    budget = RunBudget(
        BudgetConfig(max_llm_calls=10, max_total_tokens=10_000, max_duration_seconds=5.0),
        clock=lambda: now[0],
    )
    budget.check_before_call()
    now[0] = 5.1
    with pytest.raises(BudgetExceededError, match="duration limit"):
        budget.check_before_call()
