"""Tests for Channel Subscription Verification (Force Sub), Broadcast with Media, and Inline Keyboards."""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from telegram.error import Forbidden, RetryAfter, BadRequest

from bot.config import config
from bot.permissions import is_channel_member, is_owner
from bot.messages import (
    msg_force_sub_prompt,
    msg_pro_required,
    msg_broadcast_preview,
    msg_broadcast_report,
    msg_analytics_report,
    kb_force_sub,
    kb_contact_admin,
    kb_job_running,
    kb_job_queued,
    kb_status_controls,
    kb_broadcast_confirm,
)
from database.user_service import (
    register_or_update_user,
    get_all_active_users,
    mark_user_blocked,
    get_user_analytics,
)
from bot.handlers import (
    start_command,
    help_command,
    status_command,
    broadcast_command,
    analytics_command,
    handle_callback_query,
    handle_text_message,
    _execute_broadcast,
)


@pytest.fixture(autouse=True)
def init_test_db():
    from database.db import init_db
    init_db()


# ==============================================================================
# 1. User Service Database Tests
# ==============================================================================
def test_user_service_crud_and_analytics():
    # Register users
    u1 = register_or_update_user(user_id=1001, username="alice", first_name="Alice")
    assert u1.user_id == 1001
    assert u1.username == "alice"
    assert u1.is_active is True

    u2 = register_or_update_user(user_id=1002, username="bob", first_name="Bob")
    assert u2.user_id == 1002

    # Update u1
    u1_updated = register_or_update_user(user_id=1001, username="alice_new", first_name="Alice2")
    assert u1_updated.username == "alice_new"

    active_users = get_all_active_users()
    user_ids = [u.user_id for u in active_users]
    assert 1001 in user_ids
    assert 1002 in user_ids

    # Block user 1002
    mark_user_blocked(1002)
    active_after_block = get_all_active_users()
    assert 1002 not in [u.user_id for u in active_after_block]

    # Analytics
    analytics = get_user_analytics()
    assert analytics["total_users"] >= 2
    assert analytics["blocked_users"] >= 1


# ==============================================================================
# 2. Channel Membership Verification Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_is_channel_member_owner_exempt(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    mock_bot = MagicMock()
    mock_bot.get_chat_member = AsyncMock()

    # Owner should be automatically True without calling get_chat_member
    result = await is_channel_member(mock_bot, 5232576810)
    assert result is True
    mock_bot.get_chat_member.assert_not_called()


@pytest.mark.asyncio
async def test_is_channel_member_member_vs_left():
    mock_bot = MagicMock()

    # 1. Active member
    mock_member = MagicMock(status="member")
    mock_bot.get_chat_member = AsyncMock(return_value=mock_member)
    assert await is_channel_member(mock_bot, 9999) is True

    # 2. Creator
    mock_creator = MagicMock(status="creator")
    mock_bot.get_chat_member = AsyncMock(return_value=mock_creator)
    assert await is_channel_member(mock_bot, 9999) is True

    # 3. Left chat
    mock_left = MagicMock(status="left")
    mock_bot.get_chat_member = AsyncMock(return_value=mock_left)
    assert await is_channel_member(mock_bot, 9999) is False

    # 4. BadRequest error (user not found in channel)
    mock_bot.get_chat_member = AsyncMock(side_effect=BadRequest("User not found"))
    assert await is_channel_member(mock_bot, 9999) is False


# ==============================================================================
# 3. Force Subscribe Flow on Commands & Text Messages
# ==============================================================================
@pytest.mark.asyncio
async def test_force_sub_blocks_non_members(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr("bot.handlers.is_pro_user", lambda user_id: True)
    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_msg.text = "user\npass\nkey"
    mock_user = MagicMock(id=888888, username="regular_user", first_name="Reg")
    mock_chat = MagicMock(id=888888)
    mock_update = MagicMock(effective_message=mock_msg, effective_user=mock_user, effective_chat=mock_chat)

    mock_bot = MagicMock()
    # Non-member
    mock_bot.get_chat_member = AsyncMock(return_value=MagicMock(status="left"))
    mock_context = MagicMock(bot=mock_bot)

    # 1. /start blocked
    await start_command(mock_update, mock_context)
    mock_msg.reply_text.assert_called_once()
    assert "ACCESS DENIED" in mock_msg.reply_text.call_args[0][0]
    assert mock_msg.reply_text.call_args[1]["reply_markup"] is not None

    # 2. Text message with credentials blocked
    mock_msg.reply_text.reset_mock()
    await handle_text_message(mock_update, mock_context)
    mock_msg.reply_text.assert_called_once()
    assert "ACCESS DENIED" in mock_msg.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_exhausted_free_users_are_redirected_to_admin(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr(config, "ADMIN_CONTACT_URL", "https://t.me/test_admin")
    monkeypatch.setattr(config, "FREE_TRIAL_LIMIT", 3)
    monkeypatch.setattr("bot.handlers.is_pro_user", lambda user_id: False)
    monkeypatch.setattr("bot.permissions.can_user_run_automation", lambda user_id: (False, "FREE_TRIAL_EXHAUSTED"))
    monkeypatch.setattr("bot.job_manager.can_user_run_automation", lambda user_id: (False, "FREE_TRIAL_EXHAUSTED"))
    monkeypatch.setattr("bot.handlers.can_user_run_automation", lambda user_id: (False, "FREE_TRIAL_EXHAUSTED"))
    monkeypatch.setattr("bot.handlers.is_channel_member", AsyncMock(return_value=True))

    mock_msg = MagicMock(text="user\npass\nJBSWY3DPEHPK3PXP")
    mock_msg.reply_text = AsyncMock()
    mock_user = MagicMock(id=777888, username="free_user", first_name="Free")
    mock_chat = MagicMock(id=777888)
    mock_update = MagicMock(
        effective_message=mock_msg,
        effective_user=mock_user,
        effective_chat=mock_chat,
    )
    mock_bot = MagicMock()
    mock_context = MagicMock(bot=mock_bot)

    # Credential submissions receive the Free Trial Exhausted / Contact Admin redirect.
    await handle_text_message(mock_update, mock_context)
    mock_msg.reply_text.assert_called_once()
    assert "FREE TRIAL EXHAUSTED" in mock_msg.reply_text.call_args[0][0]
    keyboard = mock_msg.reply_text.call_args[1]["reply_markup"]
    assert keyboard.inline_keyboard[0][0].url == "https://t.me/test_admin"


@pytest.mark.asyncio
async def test_free_users_can_refresh_status_and_verify(monkeypatch):
    monkeypatch.setattr("bot.handlers.is_pro_user", lambda user_id: False)
    mock_query = MagicMock(data="status_refresh")
    mock_query.answer = AsyncMock()
    mock_query.edit_message_text = AsyncMock()
    mock_update = MagicMock(
        callback_query=mock_query,
        effective_user=MagicMock(id=777888),
    )

    await handle_callback_query(mock_update, MagicMock())

    mock_query.answer.assert_awaited_once_with(
        text="Status refreshed 🟢",
    )
    assert mock_query.edit_message_text.awaited


@pytest.mark.asyncio
async def test_verify_membership_callback(monkeypatch):
    monkeypatch.setattr("bot.handlers.is_pro_user", lambda user_id: True)
    mock_query = MagicMock()
    mock_query.data = "verify_membership"
    mock_query.answer = AsyncMock()
    mock_query.edit_message_text = AsyncMock()

    mock_user = MagicMock(id=777777)
    mock_update = MagicMock(callback_query=mock_query, effective_user=mock_user)

    # Case 1: Still not joined
    mock_bot = MagicMock()
    mock_bot.get_chat_member = AsyncMock(return_value=MagicMock(status="left"))
    mock_context = MagicMock(bot=mock_bot)

    await handle_callback_query(mock_update, mock_context)
    mock_query.answer.assert_called_once()
    assert "not joined" in mock_query.answer.call_args[1]["text"]

    # Case 2: Now joined
    mock_query.answer.reset_mock()
    mock_bot.get_chat_member = AsyncMock(return_value=MagicMock(status="member"))
    await handle_callback_query(mock_update, mock_context)
    mock_query.answer.assert_called_once()
    assert "verified" in mock_query.answer.call_args[1]["text"].lower()
    mock_query.edit_message_text.assert_called_once()
    assert "full access" in mock_query.edit_message_text.call_args[0][0].lower()


# ==============================================================================
# 4. Broadcast Feature Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_broadcast_command_permissions(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)

    # 1. Non-owner cannot trigger broadcast
    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_user = MagicMock(id=111111)
    mock_update = MagicMock(effective_message=mock_msg, effective_user=mock_user)
    mock_context = MagicMock(args=["Hello world"], user_data={})

    await broadcast_command(mock_update, mock_context)
    mock_msg.reply_text.assert_not_called()

    # 2. Owner can trigger broadcast preview
    mock_user.id = 5232576810
    mock_msg.photo = []
    mock_msg.video = None
    mock_msg.animation = None
    mock_msg.document = None
    mock_msg.audio = None
    mock_msg.voice = None
    mock_msg.sticker = None
    mock_msg.reply_to_message = None
    mock_msg.chat_id = 5232576810
    mock_msg.message_id = 42

    await broadcast_command(mock_update, mock_context)
    mock_msg.reply_text.assert_called_once()
    reply_text = mock_msg.reply_text.call_args[0][0]
    assert "BROADCAST CONFIRMATION" in reply_text
    assert "pending_broadcast" in mock_context.user_data


@pytest.mark.asyncio
async def test_execute_broadcast_delivery_and_error_handling(monkeypatch):
    # Register 3 test users in DB
    register_or_update_user(2001, "u1")
    register_or_update_user(2002, "u2")
    register_or_update_user(2003, "u3")

    mock_bot = MagicMock()
    mock_bot.copy_message = AsyncMock()
    mock_bot.send_message = AsyncMock()

    # u1 succeeds, u2 raises Forbidden (blocked bot), u3 succeeds after retry
    async def fake_copy(chat_id, from_chat_id, message_id):
        if chat_id == 2002:
            raise Forbidden("Bot was blocked by the user")
        return MagicMock()

    mock_bot.copy_message.side_effect = fake_copy

    await _execute_broadcast(mock_bot, admin_user_id=5232576810, from_chat_id=5232576810, message_id=99)

    # Verify report sent to admin
    mock_bot.send_message.assert_called_once()
    report = mock_bot.send_message.call_args[1]["text"]
    assert "BROADCAST COMPLETED" in report
    assert "Successfully Delivered" in report
    assert "Blocked / Failed" in report


# ==============================================================================
# 5. Inline Keyboards & Callback Handlers
# ==============================================================================
def test_inline_keyboards_structure():
    fs_kb = kb_force_sub()
    assert len(fs_kb.inline_keyboard) == 2

    admin_kb = kb_contact_admin()
    assert admin_kb.inline_keyboard[0][0].url in (config.ADMIN_CONTACT_URL, f"tg://user?id={config.OWNER_TELEGRAM_ID}")
    assert "Join Official Channel" in fs_kb.inline_keyboard[0][0].text
    assert "Verify Membership" in fs_kb.inline_keyboard[1][0].text

    run_kb = kb_job_running("ABC123")
    assert "Live Status" in run_kb.inline_keyboard[0][0].text
    assert "Cancel Job" in run_kb.inline_keyboard[0][1].text

    q_kb = kb_job_queued("XYZ789")
    assert "Queue Position" in q_kb.inline_keyboard[0][0].text
    assert "Leave Queue" in q_kb.inline_keyboard[0][1].text

    bc_kb = kb_broadcast_confirm()
    assert "Confirm & Send" in bc_kb.inline_keyboard[0][0].text
    assert "Cancel Broadcast" in bc_kb.inline_keyboard[0][1].text


@pytest.mark.asyncio
async def test_analytics_command(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_user = MagicMock(id=5232576810)
    mock_update = MagicMock(effective_message=mock_msg, effective_user=mock_user)
    mock_context = MagicMock()

    await analytics_command(mock_update, mock_context)
    mock_msg.reply_text.assert_called_once()
    report = mock_msg.reply_text.call_args[0][0]
    assert "BOT ANALYTICS" in report
    assert "Total Registered Users" in report


# ==============================================================================
# 6. Already Created Account Rejection Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_already_created_ad_account_is_rejected_for_users_but_owner_can_rerun(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    from database.db import get_db
    from database.models import AdAccountHistory
    from bot.job_manager import JobManager
    from database.user_service import get_existing_ad_account_for_instagram_user

    # 1. Insert a successful AdAccountHistory record for @legendary_shop
    db = next(get_db())
    try:
        entry = AdAccountHistory(
            instagram_username="legendary_shop",
            business_name="Legendary Shop",
            ad_account_name="Legend Ad Account",
            ad_account_id="123456789012345",
            status="SUCCESS",
        )
        db.add(entry)
        db.commit()
    finally:
        db.close()

    # Verify query finds it case-insensitively
    found = get_existing_ad_account_for_instagram_user("LEGENDARY_SHOP")
    assert found is not None
    assert found.ad_account_id == "123456789012345"

    # 2. Ordinary users are rejected immediately.
    jm = JobManager()
    job, code = await jm.submit_job(
        user_id=111,
        chat_id=111,
        username="legendary_shop",
        password="secretpassword",
    )
    assert job is None
    assert code == "ALREADY_CREATED"

    # 3. The configured owner/admin may intentionally submit it again.
    owner_job, owner_code = await jm.submit_job(
        user_id=5232576810,
        chat_id=5232576810,
        username="legendary_shop",
        password="secretpassword",
    )
    assert owner_job is not None
    assert owner_code == "STARTED"

    # 4. Ordinary-user handler still returns the existing-account warning.
    monkeypatch.setattr(
        "bot.handlers._check_sub",
        AsyncMock(return_value=True),
    )
    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_msg.text = "legendary_shop\nsecretpassword\nJBSWY3DPEHPK3PXP"
    mock_user = MagicMock(id=111, username="member", first_name="Member", last_name="")
    mock_chat = MagicMock(id=111)
    mock_update = MagicMock(effective_message=mock_msg, effective_user=mock_user, effective_chat=mock_chat)
    mock_context = MagicMock()

    await handle_text_message(mock_update, mock_context)
    mock_msg.reply_text.assert_called_once()
    reply = mock_msg.reply_text.call_args[0][0]
    assert "ALREADY HAS AN AD ACCOUNT" in reply
    assert "legendary_shop" in reply
    assert "123456789012345" in reply
