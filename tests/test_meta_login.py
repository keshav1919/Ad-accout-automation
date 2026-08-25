"""Regression tests for Instagram OAuth popup handling."""
from unittest.mock import MagicMock

import pytest

from automation.meta_login import _visible_login_as_control


@pytest.mark.asyncio
async def test_closed_oauth_popup_is_ignored_without_crashing():
    popup = MagicMock()
    popup.is_closed.return_value = True

    assert await _visible_login_as_control(popup, "demo_user") is None


@pytest.mark.asyncio
async def test_popup_that_closes_during_locator_scan_is_ignored():
    popup = MagicMock()
    popup.is_closed.return_value = False
    popup.get_by_role.side_effect = RuntimeError("Target page has been closed")

    assert await _visible_login_as_control(popup, "demo_user") is None


@pytest.mark.asyncio
async def test_open_meta_business_suite_succeeds_without_body_wait_timeout():
    from automation.meta_login import open_meta_business_suite
    from unittest.mock import AsyncMock

    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.url = "https://business.facebook.com/latest/home"
    mock_page.goto = AsyncMock()
    mock_page.get_by_role.return_value = MagicMock(count=AsyncMock(return_value=0))
    mock_page.locator.return_value = MagicMock(count=AsyncMock(return_value=0))
    mock_page.frames = [MagicMock()]
    mock_page.main_frame = mock_page.frames[0]

    result = await open_meta_business_suite(mock_page)
    assert result is True
    mock_page.goto.assert_awaited_once_with(
        "https://business.facebook.com/latest/home",
        wait_until="domcontentloaded",
        timeout=30000,
    )
