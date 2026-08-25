"""Browser lifecycle regression tests."""
from unittest.mock import AsyncMock, MagicMock

import pytest

import browser.session as session_module
from browser.session import BrowserSession


@pytest.mark.asyncio
async def test_closed_cached_context_is_relaunched_when_new_page_fails(monkeypatch):
    session = BrowserSession()
    old_playwright = MagicMock()
    closed_context = MagicMock()
    closed_context.pages = []
    closed_context.new_page = AsyncMock(
        side_effect=RuntimeError("BrowserContext.new_page: Target page, context or browser has been closed")
    )
    session._pw = old_playwright
    session._context = closed_context

    fresh_page = MagicMock()
    fresh_context = MagicMock()
    fresh_context.pages = []
    fresh_context.new_page = AsyncMock(return_value=fresh_page)
    fresh_playwright = MagicMock()

    close_mock = AsyncMock()
    launch_mock = AsyncMock(return_value=(fresh_playwright, fresh_context))
    monkeypatch.setattr(session_module, "close_chrome_context", close_mock)
    monkeypatch.setattr(session_module, "launch_chrome_context", launch_mock)

    result = await session.get_or_create_page()

    assert result is fresh_page
    close_mock.assert_awaited_once_with(old_playwright, closed_context)
    launch_mock.assert_awaited_once()
    fresh_context.new_page.assert_awaited_once()
