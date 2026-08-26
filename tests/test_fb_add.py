"""Unit and Integration Tests for FB Add Automation Feature."""
import asyncio
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from automation.fb_add import (
    FBAddBrowserSession,
    FBAddResult,
    cleanup_instagram_session,
    ensure_facebook_session,
    execute_fb_add,
    fb_add_browser_session,
    find_and_click_boost_post,
    find_instagram_post_url,
    handle_facebook_authorization,
    has_facebook_session,
    is_instagram_cookie_domain,
    wait_for_and_handle_fb_dialog,
    wait_for_process_completion,
    INSTAGRAM_COOKIE_DOMAIN_REGEX,
)
from bot.config import config
from bot.fb_add_manager import FBAddJob, FBAddJobManager, fb_add_manager
from bot.messages import (
    kb_start_sections,
    msg_ad_account_prompt,
    msg_fb_add_failed,
    msg_fb_add_missing_popup,
    msg_fb_add_prompt,
    msg_fb_add_queued,
    msg_fb_add_started,
    msg_fb_add_success,
    msg_fb_add_ultimate_required,
    msg_welcome,
)
from bot.permissions import is_ultimate_user
from bot.lock import SingleInstanceLock


# ==============================================================================
# 1. Telegram Message & Keyboard Tests
# ==============================================================================
def test_start_keyboard_contains_both_sections():
    """Requirement 1: /start contains both section callbacks."""
    kb = kb_start_sections()
    buttons = [btn for row in kb.inline_keyboard for btn in row]
    callbacks = [btn.callback_data for btn in buttons]
    labels = [btn.text for btn in buttons]

    assert "select_ad_account" in callbacks
    assert "select_fb_add" in callbacks
    assert any("Ad Account" in label for label in labels)
    assert any("FB Add" in label for label in labels)


def test_fb_add_prompt_format():
    """Requirement 2: FB Add prompt contains the three-line format."""
    prompt = msg_fb_add_prompt()
    assert "username" in prompt
    assert "password" in prompt
    assert "2fa_key" in prompt


def test_fb_add_result_messages():
    """Test FB Add success and failure message formatters."""
    success_msg = msg_fb_add_success("testuser", "F82A1B")
    assert "✅ FB ADD COMPLETED" in success_msg
    assert "Instagram: @testuser" in success_msg
    assert "Job: #F82A1B" in success_msg
    assert "Facebook ad account was added successfully." in success_msg

    popup_missing_msg = msg_fb_add_missing_popup("testuser", "F82A1B")
    assert "❌ FAILED TO ADD FB" in popup_missing_msg
    assert "Reason: Boost Post did not open the required popup." in popup_missing_msg

    failed_msg = msg_fb_add_failed("testuser", "F82A1B", "Post not found")
    assert "❌ FB ADD FAILED" in failed_msg
    assert "Reason: Post not found" in failed_msg


# ==============================================================================
# 2. Permission and Role Gate Tests
# ==============================================================================
def test_non_ultimate_cannot_select_fb_add(monkeypatch):
    """Requirement 3: Non-Ultimate users (Free, Pro) cannot select FB Add."""
    monkeypatch.setattr("bot.permissions.has_pro_access", lambda uid: True)
    monkeypatch.setattr("bot.permissions.has_ultimate_access", lambda uid: False)
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)

    pro_user_id = 111111111
    free_user_id = 222222222

    assert is_ultimate_user(pro_user_id) is False
    assert is_ultimate_user(free_user_id) is False


def test_ultimate_and_owner_can_select_fb_add(monkeypatch):
    """Requirement 4: Ultimate/admin users can select FB Add."""
    monkeypatch.setattr("bot.permissions.has_pro_access", lambda uid: False)
    monkeypatch.setattr("bot.permissions.has_ultimate_access", lambda uid: uid == 333333333)
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)

    owner_id = 5232576810
    ultimate_id = 333333333

    assert is_ultimate_user(owner_id) is True
    assert is_ultimate_user(ultimate_id) is True


# ==============================================================================
# 3. Cookie Filter and Domain Matcher Tests
# ==============================================================================
def test_instagram_cookie_filter_matches_instagram_domains():
    """Requirement 8 & 9: Instagram cookie filter matches .instagram.com and www.instagram.com."""
    assert is_instagram_cookie_domain(".instagram.com") is True
    assert is_instagram_cookie_domain("www.instagram.com") is True
    assert is_instagram_cookie_domain("instagram.com") is True
    assert bool(INSTAGRAM_COOKIE_DOMAIN_REGEX.search(".instagram.com")) is True
    assert bool(INSTAGRAM_COOKIE_DOMAIN_REGEX.search("www.instagram.com")) is True
    assert bool(INSTAGRAM_COOKIE_DOMAIN_REGEX.search("instagram.com")) is True


def test_instagram_cookie_filter_does_not_match_facebook_domains():
    """Requirement 10: Instagram cookie filter does not match .facebook.com."""
    assert is_instagram_cookie_domain(".facebook.com") is False
    assert is_instagram_cookie_domain("www.facebook.com") is False
    assert is_instagram_cookie_domain("facebook.com") is False
    assert is_instagram_cookie_domain("business.facebook.com") is False
    assert bool(INSTAGRAM_COOKIE_DOMAIN_REGEX.search(".facebook.com")) is False
    assert bool(INSTAGRAM_COOKIE_DOMAIN_REGEX.search("www.facebook.com")) is False


# ==============================================================================
# 4. Session & Cleanup Isolation Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_facebook_cookies_are_never_cleared_during_instagram_cleanup():
    """Requirement 11 & 12: Facebook cookies are never cleared, Instagram storage origins cleared."""
    mock_context = MagicMock()
    mock_context.clear_cookies = AsyncMock()
    mock_context.pages = []

    mock_cdp = MagicMock()
    mock_cdp.send = AsyncMock()
    mock_cdp.detach = AsyncMock()
    mock_context.new_cdp_session = AsyncMock(return_value=mock_cdp)

    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.url = "https://www.instagram.com/accounts/login/"
    mock_page.goto = AsyncMock()
    mock_page.get_by_role.return_value = MagicMock(count=AsyncMock(return_value=0))

    await cleanup_instagram_session(mock_context, mock_page)

    # Verify clear_cookies was called ONLY with domain filter (domain regex)
    mock_context.clear_cookies.assert_awaited_once_with(domain=INSTAGRAM_COOKIE_DOMAIN_REGEX)

    # Verify CDP cleared only instagram origins
    cleared_origins = [call[0][1]["origin"] for call in mock_cdp.send.call_args_list if call[0][0] == "Storage.clearDataForOrigin"]
    assert "https://www.instagram.com" in cleared_origins
    assert "https://instagram.com" in cleared_origins
    assert "https://www.facebook.com" not in cleared_origins
    assert "https://business.facebook.com" not in cleared_origins


@pytest.mark.asyncio
async def test_cleanup_ends_on_instagram_login_page():
    """Requirement 13: Cleanup ends on the Instagram login page."""
    mock_context = MagicMock()
    mock_context.clear_cookies = AsyncMock()
    mock_context.pages = []
    mock_context.new_cdp_session = AsyncMock(return_value=MagicMock(send=AsyncMock(), detach=AsyncMock()))

    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.url = "https://www.instagram.com/p/C_abc123/"
    mock_page.goto = AsyncMock()
    mock_page.get_by_role.return_value = MagicMock(count=AsyncMock(return_value=0))

    await cleanup_instagram_session(mock_context, mock_page)

    mock_page.goto.assert_awaited_once_with(
        "https://www.instagram.com/accounts/login/",
        wait_until="domcontentloaded",
        timeout=30000,
    )


@pytest.mark.asyncio
async def test_saved_facebook_c_user_session_reused_without_login():
    """Requirement 7: Saved Facebook c_user session is reused without navigating to Facebook login."""
    mock_context = MagicMock()
    mock_context.cookies = AsyncMock(
        return_value=[
            {"name": "c_user", "value": "1000888999", "domain": ".facebook.com", "path": "/"},
            {"name": "xs", "value": "2:token:2:123", "domain": ".facebook.com", "path": "/"},
        ]
    )
    mock_page = MagicMock()
    mock_page.goto = AsyncMock()

    has_session = await has_facebook_session(mock_context)
    assert has_session is True

    ok, err = await ensure_facebook_session(mock_context, mock_page)
    assert ok is True
    assert err is None
    # Verify Facebook login page was NOT visited
    mock_page.goto.assert_not_called()


# ==============================================================================
# 5. Post Discovery & Direct Navigation Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_post_link_discovered_and_navigated_directly():
    """Requirement 14: Discovered post link is opened before searching for Boost Post."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.goto = AsyncMock()

    mock_no_posts = MagicMock(count=AsyncMock(return_value=0))

    mock_candidate = MagicMock()
    mock_candidate.is_visible = AsyncMock(return_value=True)
    mock_candidate.get_attribute = AsyncMock(return_value="/p/DA12345XYZ/")

    mock_posts = MagicMock()
    mock_posts.count = AsyncMock(return_value=1)
    mock_posts.nth.return_value = mock_candidate

    def mock_locator(selector):
        if "No posts" in selector:
            return mock_no_posts
        return mock_posts

    mock_page.locator.side_effect = mock_locator
    mock_page.get_by_role.return_value = MagicMock(count=AsyncMock(return_value=0))

    post_url, err = await find_instagram_post_url(mock_page, "myinstauser", max_wait_seconds=5)
    assert post_url == "https://www.instagram.com/p/DA12345XYZ/"
    assert err is None


# ==============================================================================
# 6. Serial Queue & Single Browser Concurrency Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_fb_add_manager_serial_queue(monkeypatch):
    """Requirement 5: FB Add jobs run serially."""
    monkeypatch.setattr("bot.fb_add_manager.is_ultimate_user", lambda uid: True)

    manager = FBAddJobManager()
    manager.initialize()

    executed_jobs = []

    async def mock_execute(job_id, username, password, totp_secret):
        executed_jobs.append(f"start-{username}")
        await asyncio.sleep(0.01)
        executed_jobs.append(f"end-{username}")
        return FBAddResult(success=True, status="SUCCESS", username=username, job_id=job_id)

    monkeypatch.setattr("bot.fb_add_manager.execute_fb_add", mock_execute)

    job1, status1 = await manager.submit_job(
        user_id=101, chat_id=101, username="account1", password="pass1"
    )
    job2, status2 = await manager.submit_job(
        user_id=102, chat_id=102, username="account2", password="pass2"
    )

    assert status1 in ("STARTED", "QUEUED")
    assert status2 == "QUEUED"
    assert job2.position >= 1

    # Wait for queue processing
    await asyncio.sleep(0.4)
    await manager.shutdown()

    # Verify jobs executed strictly serially: account1 finished before account2 started
    assert executed_jobs == ["start-account1", "end-account1", "start-account2", "end-account2"]


@pytest.mark.asyncio
async def test_fb_add_browser_session_singleton():
    """Requirement 6: Only one browser session/context is created for multiple FB Add jobs."""
    session = FBAddBrowserSession(profile_dir=Path("data/test-fb-profile"))

    mock_pw = MagicMock()
    mock_context = MagicMock()
    mock_context.pages = []
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_context.new_page = AsyncMock(return_value=mock_page)

    with patch("automation.fb_add.launch_chrome_context", AsyncMock(return_value=(mock_pw, mock_context))) as mock_launch:
        ctx1 = await session.get_or_create_context()
        ctx2 = await session.get_or_create_context()
        assert ctx1 is ctx2
        assert mock_launch.call_count == 1

        p1 = await session.get_or_create_page()
        p2 = await session.get_or_create_page()
        assert p1 is p2

    await session.close()


# ==============================================================================
# 7. Single-Instance Process Lock Tests
# ==============================================================================
def test_single_instance_lock(tmp_path):
    """Verify single-instance lock prevents duplicate process execution."""
    lock_file = tmp_path / "bot.lock"
    lock1 = SingleInstanceLock(lock_file)
    lock2 = SingleInstanceLock(lock_file)

    assert lock1.acquire() is True
    assert lock2.acquire() is False

    lock1.release()
    assert lock2.acquire() is True
    lock2.release()


# ==============================================================================
# 8. Ultimate Inline Process Selection Tests
# ==============================================================================
def test_ultimate_process_select_keyboard_and_message():
    """Verify keyboard and message for Ultimate user process selection."""
    from bot.messages import kb_ultimate_process_select, msg_ultimate_process_select
    kb = kb_ultimate_process_select()
    buttons = [btn for row in kb.inline_keyboard for btn in row]
    callbacks = [btn.callback_data for btn in buttons]
    labels = [btn.text for btn in buttons]

    assert "start_proc_ad_account" in callbacks
    assert "start_proc_fb_add" in callbacks
    assert "cancel_proc_selection" in callbacks

    assert any("Create Ad Account" in l for l in labels)
    assert any("FB Add" in l for l in labels)

    msg = msg_ultimate_process_select("insta_user")
    assert "ULTIMATE AUTOMATION PANEL" in msg
    assert "@insta_user" in msg


@pytest.mark.asyncio
async def test_handle_text_message_ultimate_presents_process_select(monkeypatch):
    """Verify Ultimate user sending 3 lines receives inline process selection."""
    from bot.handlers import handle_text_message

    monkeypatch.setattr("bot.handlers.is_ultimate_user", lambda uid: True)
    monkeypatch.setattr("bot.handlers._check_sub", AsyncMock(return_value=True))

    mock_update = MagicMock()
    mock_update.effective_user.id = 5232576810
    mock_update.effective_chat.id = 5232576810
    mock_update.effective_message.text = "target_ig\npass123\n2FASECRET"
    mock_update.effective_message.reply_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}

    await handle_text_message(mock_update, mock_context)

    # Verify pending credentials saved
    assert mock_context.user_data.get("pending_credentials") == {
        "username": "target_ig",
        "password": "pass123",
        "totp_secret": "2FASECRET",
    }

    # Verify inline keyboard was sent
    mock_update.effective_message.reply_text.assert_awaited_once()
    call_args = mock_update.effective_message.reply_text.call_args
    assert "ULTIMATE AUTOMATION PANEL" in call_args[0][0]
    assert call_args[1]["reply_markup"] is not None


@pytest.mark.asyncio
async def test_handle_text_message_non_ultimate_directly_starts(monkeypatch):
    """Verify Free/Pro user sending 3 lines starts Ad Account directly without prompt."""
    from bot.handlers import handle_text_message

    monkeypatch.setattr("bot.handlers.is_ultimate_user", lambda uid: False)
    monkeypatch.setattr("bot.handlers._check_sub", AsyncMock(return_value=True))

    mock_start_ad = AsyncMock()
    monkeypatch.setattr("bot.handlers._start_ad_account_job", mock_start_ad)

    mock_update = MagicMock()
    mock_update.effective_user.id = 11111
    mock_update.effective_chat.id = 11111
    mock_update.effective_message.text = "target_ig\npass123\n2FASECRET"

    mock_context = MagicMock()
    mock_context.user_data = {}

    await handle_text_message(mock_update, mock_context)

    # Verify pending credentials were NOT stored for prompt
    assert "pending_credentials" not in mock_context.user_data
    # Verify _start_ad_account_job was called directly
    mock_start_ad.assert_awaited_once()


# ==============================================================================
# 9. Persistent 4-Dot Reply Keyboard & Bot Menu Tests
# ==============================================================================
def test_kb_main_reply_keyboard_structure():
    """Verify reply keyboard structure and open/close settings."""
    from bot.messages import kb_main_reply_keyboard
    kb = kb_main_reply_keyboard()
    assert kb.resize_keyboard is True
    assert kb.is_persistent is False

    button_texts = [btn.text for row in kb.keyboard for btn in row]
    assert "📊 Ad Account Automation" in button_texts
    assert "🔗 FB Add" in button_texts
    assert "👑 My Plan" in button_texts
    assert "📊 Job Status" in button_texts
    assert "📖 Help" in button_texts
    assert "⚡ Server Status" in button_texts
    assert "❌ Close Menu" in button_texts


@pytest.mark.asyncio
async def test_handle_text_message_reply_buttons(monkeypatch):
    """Verify pressing reply keyboard buttons triggers appropriate action."""
    from bot.handlers import handle_text_message

    monkeypatch.setattr("bot.handlers._check_sub", AsyncMock(return_value=True))
    mock_plan = AsyncMock()
    mock_status = AsyncMock()
    mock_help = AsyncMock()
    monkeypatch.setattr("bot.handlers.plan_command", mock_plan)
    monkeypatch.setattr("bot.handlers.status_command", mock_status)
    monkeypatch.setattr("bot.handlers.help_command", mock_help)

    mock_context = MagicMock()
    mock_context.user_data = {}

    # Test "👑 My Plan"
    mock_update = MagicMock()
    mock_update.effective_user.id = 123
    mock_update.effective_chat.id = 123
    mock_update.effective_message.text = "👑 My Plan"
    await handle_text_message(mock_update, mock_context)
    mock_plan.assert_awaited_once()

    # Test "📊 Job Status"
    mock_update.effective_message.text = "📊 Job Status"
    await handle_text_message(mock_update, mock_context)
    mock_status.assert_awaited_once()

    # Test "📖 Help"
    mock_update.effective_message.text = "📖 Help"
    await handle_text_message(mock_update, mock_context)
    mock_help.assert_awaited_once()


@pytest.mark.asyncio
async def test_free_user_clicking_fb_add_redirects_to_admin_dm(monkeypatch):
    """Verify Free user selecting FB Add gets upgraded message and Admin DM contact button."""
    from bot.handlers import handle_text_message, handle_callback_query

    monkeypatch.setattr("bot.handlers.is_ultimate_user", lambda uid: False)
    monkeypatch.setattr("bot.handlers._check_sub", AsyncMock(return_value=True))

    mock_context = MagicMock()
    mock_context.user_data = {}

    # Test via Reply button
    mock_update = MagicMock()
    mock_update.effective_user.id = 99999
    mock_update.effective_chat.id = 99999
    mock_update.effective_message.text = "🔗 FB Add"
    mock_update.effective_message.reply_text = AsyncMock()

    await handle_text_message(mock_update, mock_context)

    mock_update.effective_message.reply_text.assert_awaited_once()
    reply_text, kwargs = mock_update.effective_message.reply_text.call_args[0][0], mock_update.effective_message.reply_text.call_args[1]
    assert "ULTIMATE PLAN REQUIRED" in reply_text
    assert kwargs.get("reply_markup") is not None
    # Check button URL points to Admin DM
    admin_btn = kwargs["reply_markup"].inline_keyboard[0][0]
    assert "Contact Admin" in admin_btn.text
    assert "5232576810" in admin_btn.url or "t.me" in admin_btn.url

    # Test via Inline callback
    mock_query_update = MagicMock()
    mock_query_update.effective_user.id = 99999
    mock_query_update.effective_chat.id = 99999
    mock_query_update.callback_query.data = "select_fb_add"
    mock_query_update.callback_query.answer = AsyncMock()
    mock_query_update.callback_query.edit_message_text = AsyncMock()

    await handle_callback_query(mock_query_update, mock_context)
    mock_query_update.callback_query.edit_message_text.assert_awaited_once()
    edit_text, edit_kwargs = mock_query_update.callback_query.edit_message_text.call_args[0][0], mock_query_update.callback_query.edit_message_text.call_args[1]
    assert "ULTIMATE PLAN REQUIRED" in edit_text
    assert edit_kwargs.get("reply_markup") is not None


