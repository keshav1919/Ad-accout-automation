"""Regression tests for Meta Ad Accounts page actions."""

import automation.ad_accounts as ad_accounts
from browser.helpers import dismiss_overlays


def test_overlay_helper_is_available_to_start_create_step():
    """START_CREATE must not fail with an undefined dismiss_overlays name."""
    assert ad_accounts.dismiss_overlays is dismiss_overlays
