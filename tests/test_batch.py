"""Tests for two-worker batch scheduling."""
import asyncio

import pytest

import automation.batch as batch_module
from automation.batch import BatchAutomationManager
from automation.instagram import InstagramCredentials
from automation.states import AutomationState


@pytest.mark.asyncio
async def test_batch_runs_at_most_two_accounts_and_drains_queue(monkeypatch):
    active = 0
    maximum_active = 0
    events = []

    class FakeSession:
        def __init__(self, user_data_dir=None):
            self.user_data_dir = user_data_dir

        async def close(self):
            return None

    class FakeEngine:
        def __init__(self, browser_session_instance=None, persist_state=True):
            self.state = AutomationState.IDLE
            self.last_error = None
            self.step_detail = "Queued"
            self.is_running = False
            self.listeners = []

        def add_state_listener(self, listener):
            self.listeners.append(listener)

        def remove_state_listener(self, listener):
            if listener in self.listeners:
                self.listeners.remove(listener)

        def get_status(self):
            return {
                "state": self.state.value,
                "step_detail": self.step_detail,
                "ad_account_name": None,
                "created_account": None,
                "last_error": None,
            }

        async def start(self, dry_run=False, credentials=None):
            self.username = credentials.username
            self.is_running = True
            self.state = AutomationState.CHECK_INSTAGRAM

        async def wait(self):
            nonlocal active, maximum_active
            active += 1
            events.append(("start", self.username))
            maximum_active = max(maximum_active, active)
            await asyncio.sleep(0.02)
            active -= 1
            events.append(("end", self.username))
            self.is_running = False
            self.state = AutomationState.DONE
            self.step_detail = "Complete"

        async def stop(self):
            self.is_running = False

    monkeypatch.setattr(batch_module, "BrowserSession", FakeSession)
    monkeypatch.setattr(batch_module, "AutomationEngine", FakeEngine)

    manager = BatchAutomationManager()
    credentials = [
        InstagramCredentials(f"user{index}", "password")
        for index in range(1, 6)
    ]
    await manager.start(credentials)
    await manager._task

    assert maximum_active == 2
    assert events.index(("start", "user3")) > events.index(("end", "user1"))
    assert events.index(("start", "user3")) > events.index(("end", "user2"))
    assert [job.status for job in manager.jobs] == ["SUCCESS"] * 5
    assert manager.get_status()["finished"] == 5
    assert not manager.is_running


@pytest.mark.asyncio
async def test_batch_rejects_more_than_five_or_duplicate_accounts():
    manager = BatchAutomationManager()
    with pytest.raises(ValueError, match="between 1 and 5"):
        await manager.start([InstagramCredentials(f"user{i}", "password") for i in range(6)])

    with pytest.raises(ValueError, match="only once"):
        await manager.start(
            [
                InstagramCredentials("same_user", "password"),
                InstagramCredentials("SAME_USER", "password"),
            ]
        )
