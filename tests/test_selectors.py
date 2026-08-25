"""Unit tests for selectors and pattern definitions."""
import re
import pytest
from browser.helpers import is_selector_string
from automation.selectors import (
    AD_ACCOUNT_CONFIRM_BUTTON,
    AD_ACCOUNT_DETAILS_NEXT_BUTTON,
    AD_ACCOUNT_TERMS_CHECKBOX,
    AD_ACCOUNT_USAGE_NEXT_BUTTON,
    INSTAGRAM_LOGGED_IN_INDICATORS,
    META_CONTINUE_BUTTONS,
    TIMEZONE_TARGET_OPTIONS,
    CURRENCY_TARGET_OPTIONS,
    AD_ACCOUNT_ID_PATTERNS,
)


def test_selectors_structure():
    """Ensure selector candidate lists are populated and formatted properly."""
    assert len(INSTAGRAM_LOGGED_IN_INDICATORS) > 5
    assert len(META_CONTINUE_BUTTONS) > 5
    assert len(TIMEZONE_TARGET_OPTIONS) >= 3
    assert len(CURRENCY_TARGET_OPTIONS) >= 3
    assert len(AD_ACCOUNT_ID_PATTERNS) >= 3


def test_id_extraction_regex():
    """Verify regex patterns successfully capture Ad Account IDs in various Meta text formats."""
    sample_texts = [
        "Your new Ad Account was created. ID: 1234567890123456",
        "Account ID: 987654321012345 has been created.",
        "Created act_112233445566778",
        "Ad account 887766554433221 ready to use.",
    ]

    matched_ids = []
    for sample in sample_texts:
        for pattern in AD_ACCOUNT_ID_PATTERNS:
            m = re.search(pattern, sample)
            if m:
                matched_ids.append(m.group(1))
                break

    assert len(matched_ids) == len(sample_texts)
    assert "1234567890123456" in matched_ids
    assert "987654321012345" in matched_ids
    assert "112233445566778" in matched_ids


def test_css_selectors_are_not_treated_as_button_text():
    """Regression test for the invalid selectors seen in the failed dashboard run."""
    assert is_selector_string("a[href*='/ad_accounts']")
    assert is_selector_string("div[role='dialog'] button:has-text('Next')")
    assert is_selector_string("button[type='submit']")
    assert not is_selector_string("Create a new ad account")
    assert not is_selector_string("Continue with Instagram")
    assert "settings-create-adaccount-usage-next-button" in AD_ACCOUNT_USAGE_NEXT_BUTTON
    assert is_selector_string(AD_ACCOUNT_USAGE_NEXT_BUTTON)
    assert "settings-create-adaccount-info-next-button" in AD_ACCOUNT_DETAILS_NEXT_BUTTON
    assert "add-asset-confirm-button" in AD_ACCOUNT_CONFIRM_BUTTON
    assert is_selector_string(AD_ACCOUNT_TERMS_CHECKBOX)
