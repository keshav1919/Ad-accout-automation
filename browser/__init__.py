"""Browser automation package using Playwright persistent Chrome contexts."""
from .chrome import launch_chrome_context, close_chrome_context
from .session import browser_session, BrowserSession
from .helpers import (
    find_element_with_fallbacks,
    click_first_matching_button,
    safe_fill,
    select_dropdown_option,
    dismiss_overlays,
    check_security_challenge,
)

__all__ = [
    "launch_chrome_context",
    "close_chrome_context",
    "browser_session",
    "BrowserSession",
    "find_element_with_fallbacks",
    "click_first_matching_button",
    "safe_fill",
    "select_dropdown_option",
    "dismiss_overlays",
    "check_security_challenge",
]
