"""State machine state definitions and progression for Meta Automation."""
from enum import Enum
from typing import Dict, Any


class AutomationState(str, Enum):
    IDLE = "IDLE"
    CHECK_INSTAGRAM = "CHECK_INSTAGRAM"
    OPEN_META = "OPEN_META"
    META_AUTH = "META_AUTH"
    ACCOUNT_SELECTION = "ACCOUNT_SELECTION"
    BUSINESS_SETUP = "BUSINESS_SETUP"
    OPEN_SETTINGS = "OPEN_SETTINGS"
    OPEN_AD_ACCOUNTS = "OPEN_AD_ACCOUNTS"
    START_CREATE = "START_CREATE"
    FILL_ACCOUNT = "FILL_ACCOUNT"
    VERIFY_FORM = "VERIFY_FORM"
    SUBMIT = "SUBMIT"
    VERIFY_SUCCESS = "VERIFY_SUCCESS"
    DONE = "DONE"
    FAILED = "FAILED"
    MANUAL_ACTION_REQUIRED = "MANUAL_ACTION_REQUIRED"


STATE_DESCRIPTIONS: Dict[AutomationState, str] = {
    AutomationState.IDLE: "Idle - Ready to start",
    AutomationState.CHECK_INSTAGRAM: "Step 1/12: Verifying Instagram session login",
    AutomationState.OPEN_META: "Step 2/12: Opening Meta Business Suite",
    AutomationState.META_AUTH: "Step 3/12: Continuing with Instagram login on Meta",
    AutomationState.ACCOUNT_SELECTION: "Step 4/12: Selecting Instagram business account",
    AutomationState.BUSINESS_SETUP: "Step 5/12: Reading the active Business Portfolio",
    AutomationState.OPEN_SETTINGS: "Step 6/12: Preparing Meta Business settings",
    AutomationState.OPEN_AD_ACCOUNTS: "Step 7/12: Opening Ad Accounts directly",
    AutomationState.START_CREATE: "Step 8/12: Triggering 'Create New Ad Account' dialog",
    AutomationState.FILL_ACCOUNT: "Step 9/12: Entering account name and choosing random timezone/currency",
    AutomationState.VERIFY_FORM: "Step 10/12: Validating form inputs before submission",
    AutomationState.SUBMIT: "Step 11/12: Usage, terms agreement, and creation",
    AutomationState.VERIFY_SUCCESS: "Step 12/12: Verifying ad account creation and extracting ID",
    AutomationState.DONE: "Ad Account successfully created and verified!",
    AutomationState.FAILED: "Automation encountered an unrecoverable error",
    AutomationState.MANUAL_ACTION_REQUIRED: "⚠️ Manual verification required in Chrome (Security Challenge / 2FA)",
}


STATE_ORDER = [
    AutomationState.CHECK_INSTAGRAM,
    AutomationState.OPEN_META,
    AutomationState.META_AUTH,
    AutomationState.ACCOUNT_SELECTION,
    AutomationState.BUSINESS_SETUP,
    AutomationState.OPEN_SETTINGS,
    AutomationState.OPEN_AD_ACCOUNTS,
    AutomationState.START_CREATE,
    AutomationState.FILL_ACCOUNT,
    AutomationState.VERIFY_FORM,
    AutomationState.SUBMIT,
    AutomationState.VERIFY_SUCCESS,
    AutomationState.DONE,
]


def get_state_progress_pct(state: AutomationState) -> int:
    """Calculate progress percentage (0 - 100) based on current state."""
    if state == AutomationState.IDLE:
        return 0
    if state == AutomationState.DONE:
        return 100
    if state in (AutomationState.FAILED, AutomationState.MANUAL_ACTION_REQUIRED):
        return 50

    try:
        idx = STATE_ORDER.index(state)
        return int(((idx + 1) / len(STATE_ORDER)) * 100)
    except ValueError:
        return 0
