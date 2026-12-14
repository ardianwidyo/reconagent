"""Every arrow of data-model.md section 1 is allowed, every other pair is rejected."""

from itertools import permutations
from typing import get_args

from reconagent.domain.runs import (
    ALLOWED_TRANSITIONS,
    LABEL_VISIBLE_STATUSES,
    TERMINAL_RUN_STATUSES,
    RunStatus,
)

ARROWS = {
    ("running", "clean"), ("running", "needs_manual_investigation"),
    ("running", "budget_exceeded"), ("running", "failed"),
    ("running", "awaiting_approval"), ("awaiting_approval", "rejected"),
    ("awaiting_approval", "approved"), ("approved", "executing"),
    ("executing", "resolved"), ("executing", "unresolved"),
    ("executing", "execution_failed"),
}


def test_transition_table_matches_the_data_model():
    for pair in permutations(get_args(RunStatus), 2):
        assert (pair in ALLOWED_TRANSITIONS) == (pair in ARROWS), pair


def test_only_running_is_resumable():
    assert set(get_args(RunStatus)) - TERMINAL_RUN_STATUSES == {"running", "failed"}


def test_truth_label_is_hidden_while_a_decision_is_pending():
    hidden = {"running", "awaiting_approval", "approved", "executing"}
    assert set(get_args(RunStatus)) - hidden == LABEL_VISIBLE_STATUSES
