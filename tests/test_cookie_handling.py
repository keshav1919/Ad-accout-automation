"""Unit tests for automatic cookie decline on Instagram and Meta Business Suite."""
import re
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from automation.selectors import (
    COOKIE_DECLINE_PATTERNS,
    COOKIE_DECLINE_SELECTORS,
    INSTAGRAM_POST_LOGIN_DISMISS_PATTERNS,
)
from browser.helpers import decline_cookie_prompt, dismiss_overlays


@pytest.mark.parametrize(
    "button_text",
    [
        "Decline optional cookies",
        "decline optional cookies",
        "Only allow essential cookies",
        "ONLY ALLOW ESSENTIAL COOKIES",
        "Decline cookies",
        "Decline optional",
        "Decline",
        "Reject all",
        "Reject optional cookies",
        "Reject cookies",
        "Reject",
        "Block cookies",
        "Essential cookies only",
        "Only essential cookies",
        "Essential only",
        "Refuse optional cookies",
        "Don't allow optional cookies",
        "Use essential cookies only",
        "Allow the use of essential cookies only",
        "Opt out of optional cookies",
    ],
)
def test_cookie_decline_patterns_match_expected_variants(button_text):
    """Ensure all standard variations of decline / essential buttons match regex patterns."""
    matched = any(
        re.match(pattern, button_text, re.IGNORECASE) for pattern in COOKIE_DECLINE_PATTERNS
    )
    assert matched, f"Pattern failed to match: '{button_text}'"


@pytest.mark.parametrize(
    "allow_text",
    [
        "Allow all cookies",
        "Accept all",
        "Allow essential and optional cookies",
        "Accept cookies",
        "Allow cookies",
    ],
)
def test_cookie_decline_patterns_do_not_match_allow_or_accept(allow_text):
    """Ensure allow/accept buttons are never mistakenly matched by decline patterns."""
    matched = any(
        re.match(pattern, allow_text, re.IGNORECASE) for pattern in COOKIE_DECLINE_PATTERNS
    )
    assert not matched, f"Decline pattern erroneously matched allow text: '{allow_text}'"


@pytest.mark.asyncio
async def test_decline_cookie_prompt_clicks_role_button():
    """Verify decline_cookie_prompt clicks visible button matching role and name."""
    mock_btn = AsyncMock()
    mock_btn.is_visible.return_value = True

    mock_locator = MagicMock()
    mock_locator.count = AsyncMock(return_value=1)
    mock_locator.nth.return_value = mock_btn

    page = MagicMock()
    page.is_closed.return_value = False
    page.get_by_role.side_effect = lambda role, name, **kwargs: (
        mock_locator if "decline" in getattr(name, "pattern", "") else MagicMock(count=AsyncMock(return_value=0))
    )
    page.locator.return_value = MagicMock(count=AsyncMock(return_value=0))
    page.frames = [MagicMock()]
    page.main_frame = page.frames[0]

    result = await decline_cookie_prompt(page, step_name="TEST")

    assert result is True
    mock_btn.click.assert_awaited_once()


@pytest.mark.asyncio
async def test_decline_cookie_prompt_clicks_css_selector_fallback():
    """Verify decline_cookie_prompt falls back to CSS/testid selectors."""
    mock_item = AsyncMock()
    mock_item.is_visible.return_value = True

    mock_css_locator = MagicMock()
    mock_css_locator.count = AsyncMock(return_value=1)
    mock_css_locator.nth.return_value = mock_item

    page = MagicMock()
    page.is_closed.return_value = False
    page.get_by_role.return_value = MagicMock(count=AsyncMock(return_value=0))

    def mock_locator_fn(selector):
        if "data-cookiebanner='decline_button'" in selector:
            return mock_css_locator
        return MagicMock(count=AsyncMock(return_value=0))

    page.locator.side_effect = mock_locator_fn
    page.frames = [MagicMock()]
    page.main_frame = page.frames[0]

    result = await decline_cookie_prompt(page, step_name="TEST")

    assert result is True
    mock_item.click.assert_awaited_once()


@pytest.mark.asyncio
async def test_decline_cookie_prompt_returns_false_when_no_prompt():
    """Verify decline_cookie_prompt returns False cleanly if no cookie prompt exists."""
    page = MagicMock()
    page.is_closed.return_value = False
    page.get_by_role.return_value = MagicMock(count=AsyncMock(return_value=0))
    page.locator.return_value = MagicMock(count=AsyncMock(return_value=0))
    page.frames = [MagicMock()]
    page.main_frame = page.frames[0]

    result = await decline_cookie_prompt(page, step_name="TEST")
    assert result is False


@pytest.mark.asyncio
async def test_decline_cookie_prompt_handles_closed_page_gracefully():
    """Verify decline_cookie_prompt handles closed page without throwing exceptions."""
    page = MagicMock()
    page.is_closed.return_value = True

    result = await decline_cookie_prompt(page, step_name="TEST")
    assert result is False


@pytest.mark.asyncio
async def test_dismiss_overlays_calls_decline_cookie_prompt(monkeypatch):
    """Verify dismiss_overlays invokes decline_cookie_prompt."""
    mock_decline = AsyncMock(return_value=True)
    monkeypatch.setattr("browser.helpers.decline_cookie_prompt", mock_decline)

    page = MagicMock()
    page.is_closed.return_value = False
    page.get_by_role.return_value = MagicMock(count=AsyncMock(return_value=0))
    page.locator.return_value = MagicMock(count=AsyncMock(return_value=0))

    dismissed = await dismiss_overlays(page)

    assert dismissed is True
    mock_decline.assert_awaited_once_with(page)


@pytest.mark.asyncio
async def test_dismiss_overlays_preserves_ad_account_dialog_close_button(monkeypatch):
    """The generic Close cleanup must never close Meta's active creation wizard."""
    monkeypatch.setattr(
        "browser.helpers.decline_cookie_prompt",
        AsyncMock(return_value=False),
    )

    close_button = AsyncMock()
    close_button.is_visible.return_value = True
    close_button.evaluate.return_value = True

    close_locator = MagicMock()
    close_locator.count = AsyncMock(return_value=1)
    close_locator.nth.return_value = close_button
    empty_locator = MagicMock(count=AsyncMock(return_value=0))

    page = MagicMock()
    page.is_closed.return_value = False
    page.get_by_role.side_effect = lambda role, name, **kwargs: (
        close_locator
        if getattr(name, "pattern", "").lower() == "^close$"
        else empty_locator
    )
    page.locator.return_value = empty_locator

    dismissed = await dismiss_overlays(page)

    assert dismissed is False
    close_button.click.assert_not_awaited()
