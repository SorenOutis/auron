"""Run state machine (plan 12.1). No database, no network."""

from __future__ import annotations

import pytest

from app.workflows.states import (
    RUN_STATUSES,
    TERMINAL_STATUSES,
    WORKFLOW_STATUSES,
    RunStatus,
    TransitionError,
    assert_transition,
    can_transition,
    is_terminal,
)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (RunStatus.QUEUED, RunStatus.PLANNING),
        (RunStatus.PLANNING, RunStatus.RESEARCHING),
        (RunStatus.RESEARCHING, RunStatus.WRITING),
        (RunStatus.WRITING, RunStatus.COMPLETED),
        (RunStatus.WRITING, RunStatus.COMPLETED_WITH_FINDINGS),
        (RunStatus.FACT_CHECKING, RunStatus.WRITING),
        (RunStatus.REVIEWING, RunStatus.WRITING),
        # Failure must be reachable from every state a run can be stuck in, otherwise
        # a crashed run has nowhere to go and shows "running" forever.
        (RunStatus.QUEUED, RunStatus.FAILED),
        (RunStatus.PLANNING, RunStatus.FAILED),
        (RunStatus.RESEARCHING, RunStatus.FAILED),
        (RunStatus.WRITING, RunStatus.FAILED),
        (RunStatus.AWAITING_APPROVAL, RunStatus.CANCELLED),
    ],
)
def test_declared_transitions_are_allowed(current, target):
    assert can_transition(current, target)
    assert_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (RunStatus.QUEUED, RunStatus.COMPLETED),
        (RunStatus.QUEUED, RunStatus.RESEARCHING),
        (RunStatus.PLANNING, RunStatus.COMPLETED),
        (RunStatus.RESEARCHING, RunStatus.REVIEWING),
        (RunStatus.WRITING, RunStatus.PLANNING),
    ],
)
def test_undeclared_transitions_are_rejected(current, target):
    assert not can_transition(current, target)
    with pytest.raises(TransitionError):
        assert_transition(current, target)


@pytest.mark.parametrize("terminal", sorted(TERMINAL_STATUSES, key=str))
def test_terminal_states_are_frozen(terminal):
    for target in RunStatus:
        assert not can_transition(terminal, target)
        with pytest.raises(TransitionError):
            assert_transition(terminal, target)


def test_terminal_error_message_says_why():
    with pytest.raises(TransitionError, match="already terminal"):
        assert_transition(RunStatus.COMPLETED, RunStatus.WRITING)


def test_is_terminal_accepts_strings_and_enums():
    assert is_terminal(RunStatus.FAILED)
    assert is_terminal("cancelled")
    assert not is_terminal("writing")


def test_every_non_terminal_state_can_fail():
    for state in RunStatus:
        if state in TERMINAL_STATUSES:
            continue
        assert can_transition(state, RunStatus.FAILED), state


def test_workflow_statuses_extend_the_run_enum_with_draft():
    # A workflow exists before its first run, so its mirror column needs one value the
    # run enum does not have. Anything else would be an untracked status.
    assert WORKFLOW_STATUSES[0] == "draft"
    assert set(WORKFLOW_STATUSES[1:]) == set(RUN_STATUSES)
