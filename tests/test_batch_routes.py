"""Batch request validation tests."""
import json
from unittest.mock import AsyncMock

import pytest

import app.routes as routes
from app.routes import AccountLoginRequest, StartAutomationRequest, _credentials_list_from_payload


def test_single_account_payload_is_supported():
    payload = StartAutomationRequest(
        accounts=[
            AccountLoginRequest(
                instagram_username="single_user",
                instagram_password="password",
                instagram_2fa_secret=None,
            )
        ]
    )

    credentials = _credentials_list_from_payload(payload)

    assert len(credentials) == 1
    assert credentials[0].username == "single_user"


@pytest.mark.asyncio
async def test_single_account_start_route_launches_one_job(monkeypatch):
    start_mock = AsyncMock()
    monkeypatch.setattr(routes.automation_engine, "is_running", False)
    monkeypatch.setattr(routes.batch_manager, "is_running", False)
    monkeypatch.setattr(routes.batch_manager, "start", start_mock)
    payload = StartAutomationRequest(
        accounts=[
            AccountLoginRequest(
                instagram_username="single_user",
                instagram_password="password",
                instagram_2fa_secret="TESTKEY",
            )
        ]
    )

    response = await routes.start_automation(payload)
    response_data = json.loads(response.body)

    assert response.status_code == 200
    assert response_data["status"] == "started"
    assert response_data["accounts"] == 1
    start_mock.assert_awaited_once()
    credentials = start_mock.await_args.args[0]
    assert len(credentials) == 1
    assert credentials[0].username == "single_user"
