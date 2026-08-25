"""Regression tests for Ultimate billing screenshot delivery lifecycle."""
from unittest.mock import AsyncMock, MagicMock

import pytest

import bot.job_manager as job_manager_module
from automation.instagram import InstagramCredentials
from automation.states import AutomationState
from bot.job_manager import Job, JobManager
from utils.screenshots import BILLING_DETAILS_URL, capture_billing_details_screenshot


@pytest.mark.asyncio
async def test_billing_screenshot_is_compressed_viewport_jpeg():
    page = MagicMock()
    page.is_closed.return_value = False
    page.url = BILLING_DETAILS_URL
    page.goto = AsyncMock()
    page.wait_for_load_state = AsyncMock()
    page.locator.return_value.inner_text = AsyncMock(return_value="Billing details")
    page.screenshot = AsyncMock(return_value=b"small-jpeg")

    result = await capture_billing_details_screenshot(page)

    assert result == b"small-jpeg"
    page.goto.assert_awaited_once_with(
        BILLING_DETAILS_URL,
        wait_until="domcontentloaded",
        timeout=45000,
    )
    page.screenshot.assert_awaited_once_with(
        type="jpeg",
        quality=55,
        full_page=False,
        animations="disabled",
        caret="hide",
        timeout=15000,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("engine_state", "expected_job_status"),
    [
        (AutomationState.DONE, "SUCCESS"),
        (AutomationState.FAILED, "FAILED"),
    ],
)
async def test_ultimate_creation_result_sends_evidence_before_browser_close(
    monkeypatch,
    tmp_path,
    engine_state,
    expected_job_status,
):
    events = []

    class FakeEngine:
        def __init__(self, *args, **kwargs):
            assert kwargs["defer_browser_cleanup"] is True
            self.state = engine_state
            self.created_account_data = {
                "ad_account_id": "123",
                "ad_account_name": "Test account",
            }
            self.last_error = "Ad Account creation failed" if engine_state == AutomationState.FAILED else None
            self.step_detail = "finished"
            self.is_running = False
            self.ad_account_creation_attempted = True
            self.instagram_logged_in = True
            self.dry_run = False

        def add_state_listener(self, listener):
            return None

        def remove_state_listener(self, listener):
            return None

        async def start(self, dry_run=False, credentials=None):
            return None

        async def wait(self):
            return None

    class FakeSession:
        def __init__(self, *args, **kwargs):
            self.page = object()

        async def get_or_create_page(self):
            events.append("get-page")
            return self.page

        async def clear_automation_session(self, page, show_login=True):
            assert page is self.page
            assert show_login is False
            events.append("clear")

        async def close(self):
            events.append("close")

    async def fake_capture(page):
        events.append("capture")
        return b"billing-jpeg"

    async def callback(job):
        assert job.billing_screenshot == b"billing-jpeg"
        events.append("callback")

    monkeypatch.setattr(job_manager_module, "AutomationEngine", FakeEngine)
    monkeypatch.setattr(job_manager_module, "BrowserSession", FakeSession)
    monkeypatch.setattr(job_manager_module, "capture_billing_details_screenshot", fake_capture)
    monkeypatch.setattr(job_manager_module.config, "PROFILES_DIR", tmp_path)

    job = Job(
        job_id="ABC123",
        user_id=1,
        chat_id=1,
        username="ultimate_user",
        credentials=InstagramCredentials("ultimate_user", "password", None),
        callback=callback,
        ultimate_evidence=True,
    )

    manager = JobManager()
    await manager._execute_job(job)

    assert job.status == expected_job_status
    assert job.billing_screenshot_attempted is True
    assert events == ["get-page", "capture", "callback", "get-page", "clear", "close"]
    assert job.billing_screenshot is None
    assert job.job_id not in manager._inspection_sessions


@pytest.mark.asyncio
async def test_non_ultimate_creation_failure_keeps_existing_inspection_behavior(monkeypatch, tmp_path):
    events = []

    class FakeEngine:
        def __init__(self, *args, **kwargs):
            assert kwargs["defer_browser_cleanup"] is False
            self.state = AutomationState.FAILED
            self.created_account_data = None
            self.last_error = "Ad Account creation failed"
            self.step_detail = "failed"
            self.is_running = False
            self.ad_account_creation_attempted = True
            self.instagram_logged_in = True
            self.dry_run = False

        def add_state_listener(self, listener):
            return None

        def remove_state_listener(self, listener):
            return None

        async def start(self, dry_run=False, credentials=None):
            return None

        async def wait(self):
            return None

    class FakeSession:
        def __init__(self, *args, **kwargs):
            return None

        async def close(self):
            events.append("close")

    capture = AsyncMock(return_value=b"must-not-run")
    monkeypatch.setattr(job_manager_module, "AutomationEngine", FakeEngine)
    monkeypatch.setattr(job_manager_module, "BrowserSession", FakeSession)
    monkeypatch.setattr(job_manager_module, "capture_billing_details_screenshot", capture)
    monkeypatch.setattr(job_manager_module.config, "PROFILES_DIR", tmp_path)

    job = Job(
        job_id="PRO123",
        user_id=2,
        chat_id=2,
        username="pro_user",
        credentials=InstagramCredentials("pro_user", "password", None),
        ultimate_evidence=False,
    )

    manager = JobManager()
    await manager._execute_job(job)

    capture.assert_not_awaited()
    assert events == []
    assert job.billing_screenshot_attempted is False
    assert job.job_id in manager._inspection_sessions


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("engine_state", "last_error", "expected_status", "expected_category"),
    [
        (AutomationState.FAILED, "Incorrect password", "FAILED", "Invalid credentials"),
        (AutomationState.FAILED, "Wrong 2FA code", "FAILED", "Invalid 2FA"),
        (
            AutomationState.FAILED,
            "Instagram login timed out before a signed-in session was detected",
            "FAILED",
            "Automation timed out",
        ),
        (
            AutomationState.MANUAL_ACTION_REQUIRED,
            "Instagram requires a CAPTCHA or identity check",
            "VERIFICATION_REQUIRED",
            "Additional verification required",
        ),
    ],
)
async def test_unsuccessful_instagram_login_closes_browser_immediately(
    monkeypatch,
    tmp_path,
    engine_state,
    last_error,
    expected_status,
    expected_category,
):
    events = []

    class FakeEngine:
        def __init__(self, *args, **kwargs):
            self.state = engine_state
            self.created_account_data = None
            self.last_error = last_error
            self.step_detail = "Instagram login failed"
            self.is_running = False
            self.ad_account_creation_attempted = False
            self.instagram_logged_in = False
            self.dry_run = False

        def add_state_listener(self, listener):
            return None

        def remove_state_listener(self, listener):
            return None

        async def start(self, dry_run=False, credentials=None):
            return None

        async def wait(self):
            return None

    class FakeSession:
        def __init__(self, *args, **kwargs):
            return None

        async def close(self):
            events.append("close")

    async def callback(job):
        assert job.error_category == expected_category
        events.append("callback")

    capture = AsyncMock(return_value=b"must-not-run")
    monkeypatch.setattr(job_manager_module, "AutomationEngine", FakeEngine)
    monkeypatch.setattr(job_manager_module, "BrowserSession", FakeSession)
    monkeypatch.setattr(job_manager_module, "capture_billing_details_screenshot", capture)
    monkeypatch.setattr(job_manager_module.config, "PROFILES_DIR", tmp_path)

    job = Job(
        job_id="BADPWD",
        user_id=3,
        chat_id=3,
        username="wrong_password_user",
        credentials=InstagramCredentials("wrong_password_user", "bad-password", None),
        callback=callback,
        ultimate_evidence=False,
    )

    manager = JobManager()
    await manager._execute_job(job)

    assert job.status == expected_status
    assert events == ["close", "callback"]
    capture.assert_not_awaited()
    assert job.billing_screenshot_attempted is False
    assert job.job_id not in manager._inspection_sessions
    assert not (tmp_path / "job-BADPWD").exists()


@pytest.mark.asyncio
async def test_telegram_completion_callback_uploads_in_memory_billing_jpeg(monkeypatch):
    import bot.handlers as handlers

    async def allow_request(update, context):
        return True

    async def fake_submit_job(**kwargs):
        job = Job(
            job_id="IMG123",
            user_id=10,
            chat_id=20,
            username="ultimate_user",
            credentials=None,
            status="SUCCESS",
            created_account={
                "ad_account_id": "123",
                "ad_account_name": "Test account",
            },
            ultimate_evidence=True,
            billing_screenshot_attempted=True,
            billing_screenshot=b"billing-jpeg",
        )
        await kwargs["callback"](job)
        return job, "STARTED"

    monkeypatch.setattr(handlers, "_check_sub", allow_request)
    monkeypatch.setattr(handlers.job_manager, "submit_job", fake_submit_job)

    message = MagicMock()
    message.text = "ultimate_user\npassword\nJBSWY3DPEHPK3PXP"
    message.reply_text = AsyncMock()
    update = MagicMock()
    update.effective_message = message
    update.effective_user = MagicMock(id=10)
    update.effective_chat = MagicMock(id=20)
    context = MagicMock()
    context.bot.send_message = AsyncMock()
    context.bot.send_photo = AsyncMock()

    await handlers.handle_text_message(update, context)

    context.bot.send_photo.assert_awaited_once()
    sent_photo = context.bot.send_photo.await_args.kwargs["photo"]
    assert sent_photo.filename == "billing-IMG123.jpg"
    assert sent_photo.input_file_content == b"billing-jpeg"
