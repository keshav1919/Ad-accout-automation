"""Tests for persistent Pro and Ultimate plan management, auto-expiry, and queue policies."""
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot import handlers
from bot.config import config
from bot.job_manager import JobManager
from bot.permissions import (
    get_user_max_parallel_jobs,
    is_pro_user,
    is_ultimate_user,
    can_user_queue,
    get_user_plan_type,
)
from database.db import SessionLocal, init_db
from database.models import ProUser
from database.user_service import (
    grant_user_plan,
    grant_pro_access,
    grant_ultimate_access,
    has_pro_access,
    has_ultimate_access,
    get_user_plan,
    revoke_user_plan,
    revoke_pro_access,
    revoke_ultimate_access,
    cleanup_expired_plans,
)


TARGET_USER_ID = 9876543210123
TARGET_USER_ID_2 = 9876543210124


@pytest.fixture(autouse=True)
def clean_test_grant():
    init_db()
    db = SessionLocal()
    try:
        db.query(ProUser).filter(ProUser.user_id.in_([TARGET_USER_ID, TARGET_USER_ID_2])).delete()
        db.commit()
    finally:
        db.close()
    yield
    db = SessionLocal()
    try:
        db.query(ProUser).filter(ProUser.user_id.in_([TARGET_USER_ID, TARGET_USER_ID_2])).delete()
        db.commit()
    finally:
        db.close()


def test_grant_and_revoke_pro_and_ultimate_access(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr(config, "ULTIMATE_MAX_PARALLEL_JOBS", 2)
    monkeypatch.setattr(config, "PRO_MAX_PARALLEL_JOBS", 1)
    monkeypatch.setattr(config, "NORMAL_MAX_PARALLEL_JOBS", 1)

    # 1. Pro Grant
    assert grant_pro_access(TARGET_USER_ID, config.OWNER_TELEGRAM_ID, duration_hours=12) is True
    assert has_pro_access(TARGET_USER_ID) is True
    assert has_ultimate_access(TARGET_USER_ID) is False
    assert is_pro_user(TARGET_USER_ID) is True
    assert is_ultimate_user(TARGET_USER_ID) is False
    assert get_user_plan_type(TARGET_USER_ID) == "PRO"
    assert get_user_max_parallel_jobs(TARGET_USER_ID) == 1
    assert can_user_queue(TARGET_USER_ID) is False

    # 2. Upgrade to Ultimate Grant
    assert grant_ultimate_access(TARGET_USER_ID, config.OWNER_TELEGRAM_ID, duration_hours=24) is True
    assert has_pro_access(TARGET_USER_ID) is True
    assert has_ultimate_access(TARGET_USER_ID) is True
    assert is_pro_user(TARGET_USER_ID) is True
    assert is_ultimate_user(TARGET_USER_ID) is True
    assert get_user_plan_type(TARGET_USER_ID) == "ULTIMATE"
    assert get_user_max_parallel_jobs(TARGET_USER_ID) == 2
    assert can_user_queue(TARGET_USER_ID) is True

    # 3. Revoke Grant
    assert revoke_user_plan(TARGET_USER_ID) is True
    assert revoke_user_plan(TARGET_USER_ID) is False
    assert has_pro_access(TARGET_USER_ID) is False
    assert has_ultimate_access(TARGET_USER_ID) is False
    assert is_pro_user(TARGET_USER_ID) is False
    assert is_ultimate_user(TARGET_USER_ID) is False
    assert get_user_plan_type(TARGET_USER_ID) == "FREE"
    assert get_user_max_parallel_jobs(TARGET_USER_ID) == 1
    assert can_user_queue(TARGET_USER_ID) is False


def test_auto_expiry_system():
    # Clean previous state for test isolation
    cleanup_expired_plans()

    # Grant plan with negative duration (already expired)
    db = SessionLocal()
    past_time = datetime.now(timezone.utc) - timedelta(hours=2)
    expired_user = ProUser(
        user_id=TARGET_USER_ID,
        plan_type="PRO",
        granted_by=5232576810,
        granted_at=past_time - timedelta(hours=10),
        expires_at=past_time,
    )
    db.add(expired_user)
    db.commit()
    db.close()

    # get_user_plan and has_pro_access should detect expiration and return None / False
    assert get_user_plan(TARGET_USER_ID) is None
    assert has_pro_access(TARGET_USER_ID) is False

    # Check cleanup_expired_plans
    db = SessionLocal()
    db.add(ProUser(
        user_id=TARGET_USER_ID_2,
        plan_type="ULTIMATE",
        granted_by=5232576810,
        granted_at=past_time,
        expires_at=past_time,
    ))
    db.commit()
    db.close()

    cleaned = cleanup_expired_plans()
    assert cleaned == 1


def _command_update(user_id: int):
    message = MagicMock()
    message.reply_text = AsyncMock()
    user = MagicMock(id=user_id, username="tester", first_name="Test", last_name=None)
    return MagicMock(effective_user=user, effective_message=message), message


@pytest.mark.asyncio
async def test_addpro_command_is_owner_only_and_validates_id(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr(handlers, "_track_user", lambda update: None)

    update, message = _command_update(111)
    await handlers.addpro_command(update, MagicMock(args=[str(TARGET_USER_ID), "12"]))
    message.reply_text.assert_not_called()
    assert has_pro_access(TARGET_USER_ID) is False

    update, message = _command_update(config.OWNER_TELEGRAM_ID)
    await handlers.addpro_command(update, MagicMock(args=["not-an-id"]))
    assert "Usage: /addpro <user_id>" in message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_addpro_and_addultimate_with_dm(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr(handlers, "_track_user", lambda update: None)
    context = MagicMock()
    context.bot.send_message = AsyncMock()

    update, message = _command_update(config.OWNER_TELEGRAM_ID)

    # 1. Add Pro for 12 hours
    context.args = [str(TARGET_USER_ID), "12"]
    await handlers.addpro_command(update, context)
    assert has_pro_access(TARGET_USER_ID) is True
    assert has_ultimate_access(TARGET_USER_ID) is False
    assert "enabled" in message.reply_text.await_args.args[0]
    # Check DM delivery call
    assert context.bot.send_message.await_count == 1
    dm_text = context.bot.send_message.await_args.kwargs["text"]
    assert "PRO PLAN" in dm_text
    assert "12 hours" in dm_text

    # 2. Add Ultimate for 24 hours
    context.args = [str(TARGET_USER_ID), "24"]
    await handlers.addultimate_command(update, context)
    assert has_ultimate_access(TARGET_USER_ID) is True
    assert context.bot.send_message.await_count == 2
    dm_text_ult = context.bot.send_message.await_args.kwargs["text"]
    assert "ULTIMATE PLAN" in dm_text_ult
    assert "24 hours" in dm_text_ult

    # 3. Check /plan command
    user_update, user_msg = _command_update(TARGET_USER_ID)
    await handlers.plan_command(user_update, context)
    assert "ULTIMATE" in user_msg.reply_text.await_args.args[0]

    # 4. Remove plan
    context.args = [str(TARGET_USER_ID)]
    await handlers.removeultimate_command(update, context)
    assert has_pro_access(TARGET_USER_ID) is False
    assert "removed" in message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_pro_vs_ultimate_queueing(monkeypatch):
    """Verify Pro plan cannot queue additional jobs (1-by-1 only) while Ultimate plan can queue unlimited jobs."""
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr(config, "GLOBAL_MAX_PARALLEL_JOBS", 2)
    monkeypatch.setattr(config, "ULTIMATE_MAX_PARALLEL_JOBS", 2)
    monkeypatch.setattr(config, "PRO_MAX_PARALLEL_JOBS", 1)

    grant_pro_access(TARGET_USER_ID, config.OWNER_TELEGRAM_ID, duration_hours=12)
    grant_ultimate_access(TARGET_USER_ID_2, config.OWNER_TELEGRAM_ID, duration_hours=12)

    jm = JobManager()
    jm.initialize()

    # --- PRO USER TEST ---
    # 1st job submits fine
    j1, c1 = await jm.submit_job(TARGET_USER_ID, TARGET_USER_ID, "ig_user_pro_1", "p1")
    assert j1 is not None
    assert c1 in ("STARTED", "QUEUED")

    # 2nd job from Pro user while 1st is active -> rejected with PRO_NO_QUEUE
    j2, c2 = await jm.submit_job(TARGET_USER_ID, TARGET_USER_ID, "ig_user_pro_2", "p2")
    assert j2 is None
    assert c2 == "PRO_NO_QUEUE"

    # --- ULTIMATE USER TEST ---
    # Ultimate user submits 1st, 2nd, 3rd, 4th jobs
    uj1, uc1 = await jm.submit_job(TARGET_USER_ID_2, TARGET_USER_ID_2, "ig_user_ult_1", "p1")
    uj2, uc2 = await jm.submit_job(TARGET_USER_ID_2, TARGET_USER_ID_2, "ig_user_ult_2", "p2")
    uj3, uc3 = await jm.submit_job(TARGET_USER_ID_2, TARGET_USER_ID_2, "ig_user_ult_3", "p3")
    uj4, uc4 = await jm.submit_job(TARGET_USER_ID_2, TARGET_USER_ID_2, "ig_user_ult_4", "p4")

    assert uj1 is not None
    assert uj2 is not None
    assert uj3 is not None
    assert uj4 is not None
    assert uc3 == "QUEUED"
    assert uc4 == "QUEUED"

    await jm.shutdown()


def test_register_handlers_includes_plan_commands():
    app = MagicMock()
    handlers.register_handlers(app)
    command_names = {
        command
        for call in app.add_handler.call_args_list
        for command in getattr(call.args[0], "commands", set())
    }
    assert "addpro" in command_names
    assert "addultimate" in command_names
    assert "removepro" in command_names
    assert "removeultimate" in command_names
    assert "plan" in command_names
    assert "myplan" in command_names
