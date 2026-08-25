"""Unit tests for State Machine states and progression."""
import pytest
from automation.states import AutomationState, STATE_ORDER, STATE_DESCRIPTIONS, get_state_progress_pct


def test_state_enum_members():
    """Verify all 16 required state machine states exist."""
    expected_states = [
        "IDLE",
        "CHECK_INSTAGRAM",
        "OPEN_META",
        "META_AUTH",
        "ACCOUNT_SELECTION",
        "BUSINESS_SETUP",
        "OPEN_SETTINGS",
        "OPEN_AD_ACCOUNTS",
        "START_CREATE",
        "FILL_ACCOUNT",
        "VERIFY_FORM",
        "SUBMIT",
        "VERIFY_SUCCESS",
        "DONE",
        "FAILED",
        "MANUAL_ACTION_REQUIRED",
    ]
    for state in expected_states:
        assert hasattr(AutomationState, state)


def test_state_descriptions():
    """Ensure every state has an associated description for UI presentation."""
    for state in AutomationState:
        assert state in STATE_DESCRIPTIONS
        assert len(STATE_DESCRIPTIONS[state]) > 0


def test_progress_calculation():
    """Verify state progress percentage computation."""
    assert get_state_progress_pct(AutomationState.IDLE) == 0
    assert get_state_progress_pct(AutomationState.DONE) == 100
    assert get_state_progress_pct(AutomationState.CHECK_INSTAGRAM) > 0
    assert get_state_progress_pct(AutomationState.VERIFY_SUCCESS) > get_state_progress_pct(AutomationState.CHECK_INSTAGRAM)
