import asyncio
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


@pytest.mark.asyncio
async def test_engine_stuck_at_meta_login_times_out_and_cleans_up(monkeypatch):
    from automation.engine import AutomationEngine
    from automation.states import AutomationState
    from unittest.mock import AsyncMock

    monkeypatch.setenv("META_LOGIN_TIMEOUT_SECONDS", "1")

    mock_session = MagicMock()
    mock_page = MagicMock()
    mock_page.url = "https://business.facebook.com/login"
    mock_session.get_or_create_page = AsyncMock(return_value=mock_page)
    mock_session.clear_automation_session = AsyncMock(return_value=mock_page)
    mock_session.close = AsyncMock()

    engine = AutomationEngine(
        browser_session_instance=mock_session,
        persist_state=False,
    )

    # Mock verify_instagram_login to succeed
    monkeypatch.setattr(
        "automation.engine.verify_instagram_login",
        AsyncMock(return_value=(True, "test_user")),
    )

    # Mock open_meta_business_suite to hang/sleep
    async def hanging_meta(*args, **kwargs):
        await asyncio.sleep(5)
        return True

    monkeypatch.setattr("automation.engine.open_meta_business_suite", hanging_meta)

    await engine.start()
    await engine.wait()

    assert engine.state == AutomationState.FAILED
    assert "Stuck at Meta login: timed out" in str(engine.last_error)
    mock_session.close.assert_awaited_once()

