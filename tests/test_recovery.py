"""Regression tests for retry security-check ordering."""
from unittest.mock import AsyncMock

import pytest

from automation import recovery


@pytest.mark.asyncio
async def test_open_navigation_can_skip_stale_page_security_check(monkeypatch):
    page = AsyncMock()
    step = AsyncMock(return_value=True)
    security_check = AsyncMock(return_value=(True, "stale Instagram 2FA page"))
    monkeypatch.setattr(recovery, "check_security_challenge", security_check)
    monkeypatch.setattr(recovery, "dismiss_overlays", AsyncMock(return_value=False))

    result = await recovery.execute_step_with_retry(
        "OPEN_META",
        page,
        step,
        max_retries=1,
        check_security_before=False,
    )

    assert result is True
    step.assert_awaited_once()
    security_check.assert_not_awaited()


@pytest.mark.asyncio
async def test_other_steps_still_stop_for_real_security_challenge(monkeypatch):
    page = AsyncMock()
    step = AsyncMock(return_value=True)
    monkeypatch.setattr(
        recovery,
        "check_security_challenge",
        AsyncMock(return_value=(True, "Meta checkpoint")),
    )

    with pytest.raises(PermissionError, match="Meta checkpoint"):
        await recovery.execute_step_with_retry("OPEN_SETTINGS", page, step, max_retries=1)

    step.assert_not_awaited()
